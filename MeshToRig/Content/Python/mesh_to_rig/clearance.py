"""Fit conservative clearance distances once. Only native RigVM units run during animation."""
from math import dist, radians

import unreal as ue

from .guides import bounds, orient
from .skinning import standing_legs


def fit_feet(plan):
    """Measure two separate shins perpendicular to the selected forward axis."""
    guides = plan.guides
    if not plan.shoulders or plan.mode == "Rigid":
        return {}
    legs = standing_legs(guides, plan.chains)
    pair = [c for c in plan.chains if c.end in legs and len(c.joints) == 3
            and guides.parents[c.start] == "pelvis"]
    if len(pair) != 2:
        return {}
    left, right = pair
    if legs[left.end][3] * legs[right.end][3] >= 0:
        return {}
    front, side = (abs(i) - 1 for i in guides.axes[:2])
    width = depth = 0.
    for leg in pair:
        foot, knee = (plan.pivots[n] for n in (leg.end, leg.bend))
        _, _, center, sign = legs[leg.end]
        length = dist(foot, knee)
        band = [p for p in plan.topology.points if foot[2] <= p[2] <= knee[2]
                and (p[side] - center) * sign > 0 and dist(p, foot) < 1.1 * length]
        if not band:
            return {}
        lo, hi = bounds(band)
        width += (hi[side] - lo[side]) * .5
        depth += min(hi[front] - lo[front], .55 * length) * .5
    stance = abs(plan.pivots[left.end][side] - plan.pivots[right.end][side])
    width = min(.88 * stance, 1.1 * width)
    if min(width, depth) < .001:
        return {}
    return {left.end: (right, width, depth), right.end: (left, width, depth)}


def fit_head(plan):
    """Use the broad rigid head shell, excluding the mandibles and antennae."""
    parents = plan.guides.parents
    if not plan.segments or parents.get("head") != "thorax" or "head" in parents.values():
        return 0.
    side = abs(plan.guides.axes[1]) - 1
    widths = []
    for part in plan.topology.parts:
        if all(plan.weights[i].get("head", 0) == 1 for i in part.vertices):
            lo, hi = bounds([plan.topology.points[i] for i in part.vertices])
            widths.append(hi[side] - lo[side])
    return max(widths, default=0.)


def target_key(end):
    return ue.RigElementKey(type=ue.RigElementType.NULL, name=end + "_clearance_target")


class Clearance:
    """Lay out a pure math expression above the current execution chain."""

    def __init__(self, builder, axes):
        self.graph = builder.forward
        self.root = builder.root
        self.forward = ue.Vector(*orient((1, 0, 0), axes))
        self.side = ue.Vector(*orient((0, 1, 0), axes))
        self.start = self.graph.x
        self.layers = {}
        self.rows = {}

    def op(self, unit, output="Result", **inputs):
        layer = max((self.layers[n.get_name()] for n, pin in inputs.values()), default=-1) + 1
        row = self.rows.get(layer, 0)
        self.rows[layer] = row + 1
        self.graph.x = self.start + layer * 365
        node = self.graph.node(unit, -520 - 430 * row)
        self.layers[node.get_name()] = layer
        for pin, (source, value) in inputs.items():
            self.graph.link(source, value, node, pin)
        self.graph.x = self.start + max(self.rows) * 365
        return node, output

    def local(self, item, parent):
        # A control's local value excludes its rest offset. Use the full
        # transform relative to the common parent of the two rig elements.
        value = self.op(ue.RigUnit_GetTransform(item=item), "Transform")
        return self.op(ue.RigVMFunction_MathTransformMakeRelative(), "Local", Global=value, Parent=parent)

    def channel(self, key):
        return self.op(ue.RigUnit_GetControlFloat(control=key.name), "FloatValue")

    def product(self, a, b):
        return self.op(ue.RigVMFunction_MathFloatMul(), A=a, B=b)

    def ramp(self, value, start, end):
        return self.op(ue.RigVMFunction_MathFloatRemap(source_minimum=start, source_maximum=end,
                                                       clamp=True), Value=value)

    def translate(self, current, distance, item):
        """Apply in parent space. The animator's input control stays unchanged."""
        node, pin = current
        shift = self.op(ue.RigVMFunction_MathVectorScale(value=self.forward), Factor=distance)
        pos = self.op(ue.RigVMFunction_MathVectorAdd(), A=(node, pin + ".Translation"), B=shift)
        tf, result = self.op(ue.RigVMFunction_MathTransformMake(), Translation=pos,
                             Rotation=(node, pin + ".Rotation"), Scale=(node, pin + ".Scale3D"))
        setter = ue.RigUnit_SetTransform(item=item, space=ue.RigVMTransformSpace.LOCAL_SPACE)
        self.graph.link(tf, result, self.graph.append(setter), "Value")

    def step(self, goal, opposite, width, depth, amount, other_ik, target):
        root = self.op(ue.RigUnit_GetTransform(item=self.root), "Transform")
        current = self.local(goal, root)
        other = self.local(opposite, root)
        delta = self.op(ue.RigVMFunction_MathVectorSub(), A=(current[0], "Local.Translation"),
                        B=(other[0], "Local.Translation"))

        def gap(axis):
            projection = self.op(ue.RigVMFunction_MathVectorDot(b=axis), A=delta)
            return self.op(ue.RigVMFunction_MathFloatAbs(), Value=projection)

        # Positive height difference lets the planted foot remain stationary.
        rise = self.op(ue.RigVMFunction_MathVectorDot(b=ue.Vector(0, 0, 1)), A=delta)
        lifted = self.ramp(rise, 0, .6 * width)
        crossing = self.ramp(gap(self.side), width, .36 * width)
        near = self.ramp(gap(self.forward), depth, 0)
        gain = self.product(self.channel(amount), self.channel(other_ik))
        strength = self.product(self.product(lifted, crossing), self.product(near, gain))
        offset = self.op(ue.RigVMFunction_MathFloatMul(b=depth), A=strength)
        self.translate(current, offset, target)

    def roll(self, source, target, rest, ball, floor, channel):
        """Rotate the ankle around the forefoot or heel in the current foot frame."""
        root = self.op(ue.RigUnit_GetTransform(item=self.root), "Transform")
        local, pin = self.local(source, root)
        rotation = local, pin + ".Rotation"
        position = local, pin + ".Translation"
        side = rest.rotation.unrotate_vector(self.side)
        distance = max(.01, (ball - rest.translation).dot(self.forward))
        height = rest.translation.z - floor
        degrees = self.channel(channel)
        for start, end, along in ((0., 65., distance), (-35., 0., -.6 * distance)):
            pivot = rest.rotation.unrotate_vector(self.forward * along - ue.Vector(0, 0, height))
            amount = self.op(ue.RigVMFunction_MathFloatClamp(minimum=start, maximum=end), Value=degrees)
            angle = self.op(ue.RigVMFunction_MathFloatMul(b=radians(1)), A=amount)
            delta = self.op(ue.RigVMFunction_MathQuaternionFromAxisAndAngle(axis=side), Angle=angle)
            after = self.op(ue.RigVMFunction_MathQuaternionRotateVector(vector=pivot), Transform=delta)
            shift = self.op(ue.RigVMFunction_MathVectorSub(a=pivot), B=after)
            offset = self.op(ue.RigVMFunction_MathQuaternionRotateVector(), Transform=rotation, Vector=shift)
            position = self.op(ue.RigVMFunction_MathVectorAdd(), A=position, B=offset)
            rotation = self.op(ue.RigVMFunction_MathQuaternionMul(), A=rotation, B=delta)
        value, output = self.op(ue.RigVMFunction_MathTransformMake(), Translation=position,
                                Rotation=rotation, Scale=(local, pin + ".Scale3D"))
        setter = ue.RigUnit_SetTransform(item=target, space=ue.RigVMTransformSpace.LOCAL_SPACE)
        self.graph.link(value, output, self.graph.append(setter), "Value")

    def head(self, control, head, parent, width, amount):
        current = self.local(control, self.op(ue.RigUnit_GetTransform(item=parent), "Transform"))
        direction = self.op(ue.RigVMFunction_MathQuaternionRotateVector(vector=self.forward),
                            Transform=(current[0], "Local.Rotation"))
        lateral = self.op(ue.RigVMFunction_MathVectorDot(b=self.side), A=direction)
        # A small forward slide grows smoothly with yaw on either side.
        squared = self.product(lateral, lateral)
        gain = self.product(self.channel(amount), self.ramp(squared, 0, .22))
        offset = self.op(ue.RigVMFunction_MathFloatMul(b=.085 * width), A=gain)
        self.translate(current, offset, head)
