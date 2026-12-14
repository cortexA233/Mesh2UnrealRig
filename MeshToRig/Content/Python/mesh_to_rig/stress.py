"""Pose-based inspection using final skeletal weights. Does not change the saved rig."""
from dataclasses import asdict
import json
from math import dist, pi

import unreal as ue

from .controls import bone
from .deformation import control, estimate, ik_metrics, protected_vertices, read_binding, save_report
from .guides import FRAMES, Guides, bounds
from .shape import ShapeCheck
from .skinning import detached_limbs, segmented_legs
from .topology import Topology


TAG = "MeshToRig.Setup"
ADVICE = {
    "drift": "Check the listed influences. Assign detached parts to the intended joint or exclude the wrong bones.",
    "stretch": "Move the pivot inside the bend or widen the blend distance.",
    "compression": "Check joint orientation, pole direction and local falloff.",
    "collapse": "Inspect the bend for pinching. Adjust the pivot or spread weights across neighboring joints.",
    "intersection": "Compare with the rest pose. Check pivot clearance and motion limits.",
}


def store_setup(mesh, source, guides, skin, output):
    data = dict(version=2, source=source.get_path_name(), guides=asdict(guides), skin=skin, output=output)
    ue.EditorAssetLibrary.set_metadata_tag(mesh, TAG, json.dumps(data, allow_nan=False))


def read_setup(mesh):
    raw = ue.EditorAssetLibrary.get_metadata_tag(mesh, TAG)
    if not raw:
        raise ValueError("Select a Skeletal Mesh built with Mesh to Rig 1.3 or later.")
    data = json.loads(str(raw))
    if data.get("version", 1) not in (1, 2):
        raise ValueError("This setup requires a newer version of Mesh to Rig.")
    guides = Guides(**data["guides"])
    guides.axes = tuple(guides.axes)
    guides.validate()
    facing = next(axis for axis, frame in FRAMES.items() if frame == guides.axes)
    source = ue.load_asset(data["source"])
    if not isinstance(source, ue.StaticMesh):
        raise ValueError("Original Static Mesh missing. Check the source path or rebuild.")
    return source, guides, data["skin"], data["output"], facing


def turn(axis, degrees):
    return ue.Rotator(roll=degrees if axis == 0 else 0, pitch=degrees if axis == 1 else 0,
                      yaw=degrees if axis == 2 else 0).quaternion()


class StressSession:
    """Keep geometry once. Recreate a single pose on demand for viewport review."""

    def __init__(self, mesh, rig, guides):
        guides.validate()
        if not rig or rig.get_preview_mesh() != mesh:
            raise ValueError("Select a matching mesh and Control Rig.")
        self.mesh, self.rig, self.guides = mesh, rig, guides
        self.points, self.faces, self.weights = read_binding(mesh)
        self.topology = Topology(self.points, self.faces)
        self.low, high = bounds(self.points)
        self.span = max(b - a for a, b in zip(self.low, high))
        self.tolerance = max(.01, self.span * .001)
        self.chains = guides.limbs
        self.detached = {limb.end: i for i, limb in detached_limbs(self.topology, guides).items()}
        self.segments = segmented_legs(self.topology, guides)
        self.branches = self.topology.trace_legs({l.end: guides.positions[l.end] for l in self.chains},
                                                 abs(guides.axes[1]) - 1)
        self.wheels = {n: s["radius_cm"] for n, s in guides.modules.items() if s["label"] == "Wheel"}
        self.check = ShapeCheck(self.points, self.faces, self.topology.part_at)
        self.tests = self.cases()
        self.report = None

    def cases(self):
        cases = {"lift_" + limb.end: ("lift", limb) for limb in self.chains}
        if self.wheels:
            cases["roll_90"] = ("roll", 0)
            if any(self.guides.modules[n].get("steer") for n in self.wheels):
                for angle in (-30, 30):
                    cases[f"steer_{angle}"] = ("roll", angle)
        trunk = next((n for n in ("pelvis", "thorax") if n in self.guides.parents), None)
        if trunk and self.chains:
            cases["crouch"] = ("crouch", trunk)
        if not self.chains and not self.wheels:
            joints = list(self.guides.positions)
            joint = joints[max(1, (len(joints) - 1) // 2)]
            for axis in range(3):
                cases["rotate_" + "xyz"[axis]] = ("turn", (joint, axis))
        elif "head" in self.guides.parents:
            cases["head_turn"] = ("turn", ("head", 2))
        return cases

    def protected(self, limb):
        if self.segments:
            return [i for i, part in enumerate(self.topology.part_at)
                    if self.segments.get(part) not in limb.joints]
        if limb.end in self.branches:
            # Keep a narrow shoulder transition around the trunk.
            active, roots = self.branches[limb.end]
            moving = set(active + roots)
            return [i for i in range(len(self.points)) if i not in moving]
        return protected_vertices(self.topology, self.guides, self.chains, self.detached, limb.end, self.span)

    def solve(self, test):
        points, fixed, metrics = self._evaluate(test)
        return points, fixed, metrics["target_error_cm"]

    def _evaluate(self, test):
        action, arg = self.tests[test]
        instance = self.rig.create_control_rig()
        if not instance.execute("Forwards Solve"):
            raise RuntimeError("Initial pose failed.")
        h = instance.get_hierarchy()
        initial = {n: h.get_global_transform(bone(n)) for n in self.guides.positions}
        if any(dist(t.translation.to_tuple(), self.guides.positions[n]) > self.tolerance for n, t in initial.items()):
            raise ValueError("The saved guides differ from the current rest pose. Rebuild first.")
        if action == "lift":
            limb = arg
            goal = control(limb.end + "_ik_ctrl")
            t = h.get_global_transform(goal)
            start = initial[limb.start].translation
            end = initial[limb.end].translation
            axis = (end - start).normal()
            up = ue.Vector(0, 0, 1) if abs(axis.z) < .94 else ue.Vector(0, 1, 0)
            t.translation = end + (start - end) * .23 + (up - axis * up.dot(axis)) * ((end - start).length() * .16)
            h.set_control_value(control(limb.end + "_ik"), h.make_control_value_from_float(1.0))
            h.set_global_transform(goal, t)
            fixed = self.protected(limb)
        elif action == "roll":
            h.set_control_value(control("travel_cm"), h.make_control_value_from_float(min(self.wheels.values()) * pi / 2))
            if arg:
                h.set_control_value(control("steer_deg"), h.make_control_value_from_float(arg))
            fixed = [i for i, p in enumerate(self.points) if all(
                dist(p, self.guides.positions[n]) > 1.5 * r for n, r in self.wheels.items())]
        elif action == "crouch":
            goal = control(arg + "_ctrl")
            t = h.get_global_transform(goal)
            t.translation = t.translation - ue.Vector(0, 0, (t.translation.z - self.low[2]) * .2)
            h.set_global_transform(goal, t)
            fixed = [i for i, p in enumerate(self.points) if p[2] < self.low[2] + self.span * .01]
        else:
            name, axis = arg
            goal = control(name + "_ctrl")
            t = h.get_global_transform(goal)
            t.rotation = turn(axis, 25) * t.rotation
            h.set_global_transform(goal, t)
            if self.chains:
                fixed = [i for i, p in enumerate(self.points) if p[2] < self.low[2] + .01 * self.span]
            else:
                base = self.guides.positions[next(iter(self.guides.positions))]
                fixed = [i for i, p in enumerate(self.points) if dist(p, base) < .10 * self.span or
                         (len(self.guides.positions) == 2 and p[2] < self.low[2] + .06 * self.span)]
        if not instance.execute("Forwards Solve"):
            raise RuntimeError(f"Stress pose failed: {test}")
        result = estimate(self.points, self.weights, initial, h)
        metrics = dict(target_error_cm=None, solver_error_cm=None, clearance_cm=0.)
        if action == "lift":
            metrics = ik_metrics(h, arg.end, t.translation)
        elif action == "turn" and arg[0] == "head" and h.contains(control("head_clearance")):
            actual = h.get_global_transform(bone("head")).translation
            metrics.update(clearance_cm=(actual - t.translation).length(),
                           requested_cm=t.translation.to_tuple(), actual_cm=actual.to_tuple())
        return result, fixed, metrics

    def inspect(self, name):
        points, fixed, metrics = self._evaluate(name)
        stats, marks = self.check.measure(points)
        motion = [dist(a, b) for a, b in zip(self.points, points)]
        drift = {i for i in fixed if motion[i] > self.tolerance}
        if drift:
            marks["drift"] = drift
        stats.update(protected_vertices=len(fixed), max_drift_cm=max((motion[i] for i in fixed), default=None),
                     max_motion_cm=max(motion), findings={}, **metrics)
        for category, ids in marks.items():
            worst = max(ids, key=lambda i: (motion[i], -i))
            part = self.topology.parts[self.topology.part_at[worst]]
            stats["findings"][category] = dict(vertex_count=len(ids), sample_vertex=worst,
                position_cm=self.points[worst], part=part.key, influences=self.weights[worst],
                suggestion=ADVICE[category])
        return stats, marks, points

    def run(self):
        result = dict(mesh=self.mesh.get_path_name(), rig=self.rig.get_path_name(), poses={}, warnings=[], adjustments={},
                      method="Linear skin estimates. Changes at existing inter-part contacts are counted separately. "
                             "Touches and coplanar faces are excluded.",
                      drift_tolerance_cm=self.tolerance, vertices=len(self.points))
        for name in self.tests:
            stats, _, _ = self.inspect(name)
            result["poses"][name] = stats
            reasons = list(stats["findings"])
            if stats["intersection_check_limited"]:
                reasons.append("intersection checks incomplete")
            if stats["clearance_cm"] > self.tolerance:
                result["adjustments"][name] = stats["clearance_cm"]
            if (stats["solver_error_cm"] or 0) > self.tolerance:
                reasons.append("IK target missed")
            if stats["max_motion_cm"] < self.tolerance:
                reasons.append("no visible response")
            if reasons:
                result["warnings"].append(name + ": " + ", ".join(reasons))
        result["status"] = "review" if result["warnings"] else "adjusted" if result["adjustments"] else "pass"
        self.report = result
        return result


def stress_test(mesh, rig, guides, save=True):
    report = StressSession(mesh, rig, guides).run()
    if save:
        save_report(report, "_stress")
    return report
