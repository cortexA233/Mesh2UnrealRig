"""Build native FK, two-bone IK and wheel modules with a reverse solve."""

from math import radians
import unreal as ue

from .guides import orient
from .clearance import Clearance, fit_feet, fit_head, target_key


CENTER = ue.LinearColor(1, 0.62, 0.045, 1)
LEFT = ue.LinearColor(0.03, 0.52, 1, 1)
RIGHT = ue.LinearColor(1, 0.075, 0.035, 1)
WORLD = ue.LinearColor(0.19, 1, 0.49, 1)


def bone(name):
    return ue.RigElementKey(type=ue.RigElementType.BONE, name=name)


class Solve:
    """Place a continuous execution chain, with read nodes above each operation."""

    def __init__(self, graph, event, row):
        self.graph = graph
        self.x = 0
        self.row = row
        self.previous = self.node(event, 0)
        self.x += 340

    def node(self, unit, offset):
        node = self.graph.add_unit_node_with_defaults(
            unit.static_struct(), unit.export_text(), "Execute",
            ue.Vector2D(self.x, self.row + offset), "", False)
        if not node:
            raise RuntimeError(f"Could not create {unit.static_struct().get_name()}")
        return node

    def link(self, source, output, target, pin):
        if not source.find_pin(output) or not target.find_pin(pin):
            raise RuntimeError(f"Cannot connect {source.get_name()}.{output} to {target.get_name()}.{pin}")
        a = source.find_pin(output).get_pin_path()
        b = target.find_pin(pin).get_pin_path()
        if not self.graph.add_link(a, b, False):
            raise RuntimeError(f"Could not link {a} to {b}")

    def append(self, unit):
        node = self.node(unit, 0)
        self.link(self.previous, "ExecuteContext", node, "ExecuteContext")
        self.previous = node
        self.x += 420
        return node

    def read(self, key):
        getter = ue.RigUnit_GetTransform()
        getter.item = key
        return self.node(getter, -310)

    def copy(self, source, target):
        getter = self.read(source)
        setter = ue.RigUnit_SetTransform()
        setter.item = target
        self.link(getter, "Transform", self.append(setter), "Value")

    def visibility(self, controls, weight, comparison):
        predicate = self.node(comparison, -320)
        self.link(weight, "FloatValue", predicate, "A")
        for key in controls:
            visibility = ue.RigUnit_SetControlVisibility()
            visibility.item = key
            self.link(predicate, "Result", self.append(visibility), "bVisible")


class RigBuilder:
    def __init__(self, mesh, asset_path, span):
        self.span = span
        self.channels = {}
        self.asset = ue.ControlRigBlueprintFactory.create_new_control_rig_asset(asset_path)
        self.asset.set_auto_vm_recompile(False)
        self.asset.set_preview_mesh(mesh)
        self.hierarchy = self.asset.get_hierarchy()
        self.controller = self.asset.get_hierarchy_controller()
        self.controller.import_bones_from_skeletal_mesh(mesh, "")
        graph = self.asset.get_controller()
        self.forward = Solve(graph, ue.RigUnit_BeginExecution(), 0)
        self.backward = Solve(graph, ue.RigUnit_InverseExecution(), 2050)

    def rest(self, key):
        return self.hierarchy.get_global_transform(key, True)

    def control(self, name, parent, rest, color, shape, size, offset=(0, 0, 0)):
        settings = ue.RigControlSettings()
        settings.control_type = ue.RigControlType.EULER_TRANSFORM
        settings.shape_name = shape + "_Thick"
        settings.shape_color = color
        limits = self.limits.get(name)
        if limits:
            def value(row):
                rotation = ue.Rotator(roll=row[0], pitch=row[1], yaw=row[2])
                return self.hierarchy.make_control_value_from_euler_transform(ue.EulerTransform(rotation=rotation))
            settings.limit_enabled = [ue.RigControlLimitEnabled(3 <= i <= 5, 3 <= i <= 5) for i in range(9)]
            settings.minimum_value, settings.maximum_value = map(value, limits)
        zero = self.hierarchy.make_control_value_from_euler_transform(ue.EulerTransform(scale=[1, 1, 1]))
        key = self.controller.add_control(name, parent, settings, zero, False)
        if str(key.name) != name:
            raise RuntimeError(f"Could not add control {name}")
        local = rest.make_relative(self.rest(parent)) if parent != ue.RigElementKey() else rest
        self.hierarchy.set_control_offset_transform(key, local, True)
        # Normalized shapes in UE 5.8 are 10 cm across.
        shape_transform = ue.Transform(location=offset, scale=[size / 10] * 3)
        self.hierarchy.set_control_shape_transform(key, shape_transform, True)
        return key

    def fk(self, name, parent, color, shape, size, offset=(0, 0, 0)):
        target = bone(name)
        key = self.control(name + "_ctrl", parent, self.rest(target), color, shape, size, offset)
        self.forward.copy(key, target)
        self.backward.copy(target, key)
        return key

    def channel(self, name, initial, limits=None):
        if name in self.channels:
            return self.channels[name]
        settings = ue.RigControlSettings()
        settings.control_type = ue.RigControlType.FLOAT
        settings.animation_type = ue.RigControlAnimationType.ANIMATION_CHANNEL
        settings.shape_visible = False
        if limits:
            settings.minimum_value = self.hierarchy.make_control_value_from_float(limits[0])
            settings.maximum_value = self.hierarchy.make_control_value_from_float(limits[1])
        settings.limit_enabled = [ue.RigControlLimitEnabled(bool(limits), bool(limits))]
        value = self.hierarchy.make_control_value_from_float(initial)
        key = self.controller.add_control(name, self.root, settings, value, False)
        if str(key.name) != name:
            raise RuntimeError(f"Could not add channel {name}.")
        self.channels[name] = key
        # Backwards solve captures all rotations on FK. Clear procedural offsets once.
        setter = ue.RigUnit_SetControlFloat()
        setter.control = key.name
        setter.float_value = 0
        self.backward.append(setter)
        return key

    def read_channel(self, key, row):
        getter = ue.RigUnit_GetControlFloat()
        getter.control = key.name
        return self.forward.node(getter, row)

    def two_bone_solver(self, limb, pole_position, color, scale):
        pole = self.control(limb.bend + "_pole_ctrl", self.root,
                            ue.Transform(location=pole_position), color, "Diamond", self.span * 0.043 * scale)
        ik = ue.RigUnit_TwoBoneIKSimplePerItem()
        ik.item_a = bone(limb.start)
        ik.item_b = bone(limb.bend)
        ik.effector_item = bone(limb.end)
        ik.primary_axis = ue.Vector(1, 0, 0)
        ik.secondary_axis = ue.Vector(0, 0, 1)
        ik.pole_vector_kind = ue.ControlRigVectorKind.LOCATION
        ik.pole_vector = ue.Vector(0, 0, 0)
        ik.pole_vector_space = pole
        ik.enable_stretch = False
        return ik, "Effector", [pole]

    def fabrik_solver(self, limb):
        ik = ue.RigUnit_FABRIKItemArray()
        ik.items = [bone(n) for n in limb.joints]
        ik.max_iterations = 32
        # Preserve segment lengths even when the goal lies beyond the chain's reach.
        ik.set_effector_transform = False
        return ik, "EffectorTransform", []

    def goal(self, limb, color, scale):
        if limb.end not in self.goals:
            self.goals[limb.end] = self.control(limb.end + "_ik_ctrl", self.root, self.rest(bone(limb.end)),
                                               color, "Box", self.span * .085 * scale)
        return self.goals[limb.end]

    def limb(self, limb, pole_position, controls, color, scale, guides):
        end = bone(limb.end)
        goal = self.goal(limb, color, scale)
        target = goal
        if limb.end in self.feet:
            other, width, depth = self.feet[limb.end]
            other_color = LEFT if other.end.endswith("_l") else RIGHT
            opposite = self.goal(other, other_color, guides.modules[other.end].get("scale", 1))
            target = self.controller.add_null(target_key(limb.end).name, self.root, self.rest(end))
            other_ik = self.channel(other.end + "_ik", float(other.default_ik), (0, 1))
            amount = self.channel("foot_clearance", 1., (0, 1))
            ball = "ball" + limb.end[-2:]
            rolling = guides.parents.get(ball) == limb.end
            base = (self.controller.add_null(limb.end + "_pre_roll", self.root, self.rest(end))
                    if rolling else target)
            Clearance(self, guides.axes).step(goal, opposite, width, depth, amount, other_ik, base)
            if rolling:
                roll = self.channel(limb.end + "_roll", 0., (-35., 65.))
                Clearance(self, guides.axes).roll(base, target, self.rest(end), ue.Vector(*guides.positions[ball]),
                                                 self.floor, roll)
        if len(limb.joints) > 3:
            ik, pin, extras = self.fabrik_solver(limb)
        else:
            ik, pin, extras = self.two_bone_solver(limb, pole_position, color, scale)
        channel = self.channel(limb.end + "_ik", float(limb.default_ik), (0, 1))
        weight = self.read_channel(channel, -550)
        effector = self.forward.read(target)
        solver = self.forward.append(ik)
        if len(limb.joints) > 3:
            # Precision is a constant RigVM pin and read-only on the Python struct.
            path = solver.find_pin("Precision").get_pin_path()
            if not self.forward.graph.set_pin_default_value(path, str(min(0.01, self.span * 0.00001)), True, False):
                raise RuntimeError("Could not set the FABRIK precision.")
        self.forward.link(effector, "Transform", solver, pin)
        self.forward.link(weight, "FloatValue", solver, "Weight")
        self.backward.copy(end, goal)
        fk = [controls[name] for name in limb.joints]
        self.forward.visibility(fk, weight, ue.RigVMFunction_MathFloatLess(b=1.0))
        self.forward.visibility([goal, *extras], weight, ue.RigVMFunction_MathFloatGreater(b=0.0))

    def wheel(self, name, spec, control, axes):
        graph = self.forward

        def angle(channel, factor, axis, row):
            read = self.read_channel(channel, row)
            multiply = graph.node(ue.RigVMFunction_MathFloatMul(b=factor), row + 230)
            graph.link(read, "FloatValue", multiply, "A")
            quat = ue.RigVMFunction_MathQuaternionFromAxisAndAngle()
            quat.axis = ue.Vector(*orient(axis, axes))
            rotation = graph.node(quat, row + 430)
            graph.link(multiply, "Result", rotation, "Angle")
            return rotation

        # Recompute from the FK control on every evaluation so scrubbing is deterministic.
        roll = angle(self.channel("travel_cm", 0), 1 / spec["radius_cm"], (0, 1, 0), -1350)
        if spec.get("steer"):
            graph.x += 420
            steer = angle(self.channel("steer_deg", 0, (-90, 90)), radians(1), (0, 0, 1), -1350)
            combined = graph.node(ue.RigVMFunction_MathQuaternionMul(), -660)
            graph.link(steer, "Result", combined, "A")
            graph.link(roll, "Result", combined, "B")
            roll = combined
        graph.x += 420
        composed = graph.node(ue.RigVMFunction_MathQuaternionMul(), -630)
        graph.link(graph.read(control), "Transform.Rotation", composed, "A")
        graph.link(roll, "Result", composed, "B")
        setter = ue.RigUnit_SetRotation()
        setter.item = bone(name)
        graph.link(composed, "Result", graph.append(setter), "Value")

    def build(self, guides, poles, ground, plan):
        self.limits = {name + "_ctrl": spec["rotation_limits"] for name, spec in guides.modules.items()
                       if "rotation_limits" in spec}
        self.goals = {}
        self.floor = ground[2]
        self.feet = fit_feet(plan)
        head_width = fit_head(plan)
        self.root = self.fk("root", ue.RigElementKey(), WORLD, "Octagon", self.span * 0.43, ground)
        controls = {"root": self.root}
        tips = {limb.end: limb for limb in guides.limbs}
        segments = {name for limb in tips.values() for name in limb.joints}
        wheels = {n for n, spec in guides.modules.items() if spec["label"] == "Wheel"}
        for name, parent in guides.parents.items():
            # Controls beyond a solved chain (e.g. toes) follow the result of both modes.
            space = bone(parent) if parent in tips or parent in wheels else controls[parent]
            color = LEFT if name.endswith("_l") else RIGHT if name.endswith("_r") else CENTER
            if name in segments or not segments:
                shape = "Sphere"
                size = self.span * 0.061
                if not segments:
                    size = min(size, self.span * 0.76 / len(guides.positions))
            elif name in {"pelvis", "chest", "spine_02", "head"}:
                shape = "Circle"
                size = self.span * 0.21
            else:
                shape = "Circle"
                size = self.span * 0.093
            spec = guides.modules.get(name, {})
            scale = spec.get("scale", 1)
            if name in wheels:
                shape, size = "Box", spec["radius_cm"] * 0.75
            controls[name] = self.fk(name, space, color, shape, size * scale)
            if name in tips:
                self.limb(tips[name], poles.get(name), controls, color, scale, guides)
            elif name == "head" and head_width:
                amount = self.channel("head_clearance", 1., (0, 1))
                Clearance(self, guides.axes).head(controls[name], bone(name), space, head_width, amount)
            elif name in wheels:
                self.wheel(name, spec, controls[name], guides.axes)
        # Helpers share the child's parent and pivot. Interpolate in that parent's space
        # so wrist twist and elbow flex do not depend on root rotation.
        for name, spec in guides.modules.items():
            if spec.get("twist"):
                space = ue.RigVMTransformSpace.LOCAL_SPACE
                rest = self.hierarchy.get_local_transform(bone(name), True)
                read = self.forward.node(ue.RigUnit_GetTransform(item=bone(name), space=space), -720)
                blend = self.forward.node(ue.RigVMFunction_MathQuaternionSlerp(a=rest.rotation, t=.5), -390)
                self.forward.link(read, "Transform.Rotation", blend, "B")
                setter = ue.RigUnit_SetRotation(item=bone("twist_" + name), space=space)
                self.forward.link(blend, "Result", self.forward.append(setter), "Value")
        self.asset.set_auto_vm_recompile(True)
        self.asset.recompile_vm()
        ue.BlueprintEditorLibrary.compile_blueprint(self.asset)
        instance = self.asset.create_control_rig()
        if not instance or not instance.supports_backwards_solve() or not instance.execute("Forwards Solve"):
            raise RuntimeError("Generated rig could not run both solve directions.")
        hierarchy = instance.get_hierarchy()
        for limb in tips.values():
            if len(limb.joints) == 3:
                for start, end in zip(limb.joints, limb.joints[1:]):
                    joint = hierarchy.get_global_transform(bone(start))
                    delta = hierarchy.get_global_transform(bone(end)).translation - joint.translation
                    if joint.rotation.vector_forward().dot(delta.normal()) < .999:
                        raise RuntimeError(f"Invalid IK axis at {start}. Check the bend and pole direction.")
        for name in guides.positions:
            rest = self.rest(bone(name))
            pose = hierarchy.get_global_transform(bone(name))
            if (pose.translation - rest.translation).length() > self.span * 0.001:
                raise RuntimeError(f"{name} moved in the rest pose. Check the IK guides.")
        return self.asset
