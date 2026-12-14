"""Non-destructive isolated poses on transient native rigs with linear skin estimates."""
import json
from math import dist, pi
from pathlib import Path

import unreal as ue

from .binding import skin_geometry
from .clearance import target_key
from .controls import bone
from .guides import bounds
from .skinning import detached_limbs, shoulder_spans, standing_legs
from .topology import Topology


def control(name):
    return ue.RigElementKey(type=ue.RigElementType.CONTROL, name=name)


def ik_metrics(hierarchy, end, requested):
    """Keep the raw control discrepancy separate from a solver miss."""
    actual = hierarchy.get_global_transform(bone(end)).translation
    target = target_key(end)
    resolved = requested
    if hierarchy.contains(target) and hierarchy.contains(control("foot_clearance")):
        resolved = hierarchy.get_global_transform(target).translation
    return dict(target_error_cm=(actual - requested).length(),
                solver_error_cm=(actual - resolved).length(),
                clearance_cm=(resolved - requested).length(),
                requested_cm=requested.to_tuple(), resolved_cm=resolved.to_tuple(),
                actual_cm=actual.to_tuple())


def estimate(points, weights, initial, hierarchy):
    """Apply the vertex weights read back from UE, independently of the skin solver."""
    changes = {}
    extra = {n for row in weights for n in row if n not in initial and n.startswith("twist_")}
    if extra:
        initial = {**initial, **{n: hierarchy.get_global_transform(bone(n), True) for n in extra}}
    for name, rest in initial.items():
        pose = hierarchy.get_global_transform(bone(name))
        if any(abs(x - 1.) > 1e-6 for x in (*rest.scale3d.to_tuple(), *pose.scale3d.to_tuple())):
            changes[name] = (rest, pose)
            continue
        before, after = rest.rotation, pose.rotation
        rot = after * ue.Quat(-before.x, -before.y, -before.z, before.w)
        shift = pose.translation - rot.rotate_vector(rest.translation)
        if shift.length() < 1e-7 and max(abs(rot.x), abs(rot.y), abs(rot.z)) < 1e-8:
            continue
        changes[name] = (rot, shift)
    result = []
    for point, row in zip(points, weights):
        original = ue.Vector(*point)
        value = original
        for name, weight in row.items():
            if name in changes:
                rotation, shift = changes[name]
                if isinstance(rotation, ue.Transform):
                    target = shift.transform_location(rotation.inverse_transform_location(original))
                else:
                    target = rotation.rotate_vector(original) + shift
                value = value + (target - original) * weight
        result.append(value.to_tuple())
    return result


def protected_vertices(topology, guides, chains, detached, active, span):
    """Use geometry to choose reference vertices. Never infer protection from current weights."""
    points = topology.points
    if active in detached:
        return [i for i in range(len(points)) if topology.part_at[i] != detached[active]]
    targets = {l.end: guides.positions[l.end] for l in chains}
    low = min(p[2] for p in points)
    arm = shoulder_spans(guides, chains).get(active)
    leg = standing_legs(guides, chains).get(active)
    lateral = abs(guides.axes[1]) - 1
    if arm:
        pelvis = guides.positions["pelvis"]
        neck = guides.positions["neck_01"]
        chest = guides.positions["spine_02"]
        width = arm[1]
    fixed = []
    for i, point in enumerate(points):
        if leg:
            top, height, center, side = leg
            if point[2] > top + .2 * height or (
                    point[2] < top - .55 * height and (point[lateral] - center) * side < 0):
                fixed.append(i)
                continue
        if arm:
            across = (point[lateral] - chest[lateral]) / width
            # Sample the central trunk and opposite arm independently of skin
            # regions. Leave both shoulder sockets free to blend.
            if across < -1.5 or (abs(across) < .75 and pelvis[2] <= point[2] <= neck[2]):
                fixed.append(i)
                continue
        distance, closest = min((dist(point, tip), key) for key, tip in targets.items())
        if closest != active and distance <= span * (.085 if point[2] < low + .015 * span else .015):
            fixed.append(i)
    return fixed


def read_binding(mesh):
    skin = ue.SkinWeightModifier()
    if not skin.set_skeletal_mesh(mesh):
        raise RuntimeError("Could not inspect skin weights.")
    points, faces = skin_geometry(mesh, skin.get_num_vertices())
    weights = [{str(k): v for k, v in skin.get_vertex_weights(i).items()} for i in range(len(points))]
    return points, faces, weights


def audit_deformation(mesh, rig, guides, offsets=None):
    """Drive one target at a time. Optional offsets map IK end names to mesh-space cm."""
    guides.validate()
    if rig.get_preview_mesh() != mesh:
        raise ValueError("Choose the generated rig and its matching preview mesh.")
    points, faces, weights = read_binding(mesh)
    topology = Topology(points, faces)
    chains = guides.limbs
    detached = {limb.end: i for i, limb in detached_limbs(topology, guides).items()}
    lo, hi = bounds(points)
    span = max(b - a for a, b in zip(lo, hi))
    tolerance = max(.01, span * .001)
    max_sum_error = max(abs(sum(row.values()) - 1) for row in weights)
    report = dict(mesh=mesh.get_path_name(), rig=rig.get_path_name(), vertices=len(points),
                  method="Isolated native solves / linear skin estimate in cm", tolerance_cm=tolerance,
                  max_weight_sum_error=max_sum_error, probes={}, warnings=[])
    bones = set(guides.positions) | {"twist_" + n for n, s in guides.modules.items() if s.get("twist")}
    if max_sum_error > .0002 or any(not row or len(row) > 4 or set(row) - bones for row in weights):
        report["warnings"].append("Check the weight sums, bone names and influence counts.")
    offsets = offsets or {}
    if set(offsets) - {limb.end for limb in chains}:
        raise ValueError("Probe offsets must refer to IK end guides.")
    wheels = {k: v["radius_cm"] for k, v in guides.modules.items() if v["label"] == "Wheel"}
    probes = [(limb.end, limb) for limb in chains]
    if wheels:
        probes.append(("travel_cm", None))
    for name, limb in probes:
        instance = rig.create_control_rig()
        if not instance.execute("Forwards Solve"):
            raise RuntimeError("Could not execute the rig.")
        h = instance.get_hierarchy()
        initial = {n: h.get_global_transform(bone(n)) for n in guides.positions}
        if any(dist(t.translation.to_tuple(), guides.positions[n]) > tolerance for n, t in initial.items()):
            raise ValueError("Guide positions do not match the generated skeleton.")
        if limb:
            target = control(name + "_ik_ctrl")
            t = h.get_global_transform(target)
            base, end = initial[limb.start].translation, initial[name].translation
            delta = ue.Vector(*offsets[name]) if name in offsets else (base - end) * .12
            if len(limb.joints) > 3 and name not in offsets:
                direction = (end - base).normal()
                up = ue.Vector(0, 0, 1) if abs(direction.z) < .9 else ue.Vector(1, 0, 0)
                delta = delta + (up - direction * up.dot(direction)) * ((end - base).length() * .1)
            t.translation = end + delta
            h.set_control_value(control(name + "_ik"), h.make_control_value_from_float(1.0))
            h.set_global_transform(target, t)
            fixed = protected_vertices(topology, guides, chains, detached, name, span)
        else:
            # Anything outside the wheel envelopes must stay with the body.
            h.set_control_value(control("travel_cm"), h.make_control_value_from_float(min(wheels.values()) * pi / 2))
            fixed = [i for i, p in enumerate(points) if all(
                dist(p, guides.positions[n]) > 1.5 * r for n, r in wheels.items())]
        if not instance.execute("Forwards Solve"):
            raise RuntimeError(f"Could not evaluate {name}.")
        posed = estimate(points, weights, initial, h)
        movement = [dist(a, b) for a, b in zip(points, posed)]
        worst = max(fixed, key=movement.__getitem__, default=None)
        drift = movement[worst] if worst is not None else None
        metrics = ik_metrics(h, name, t.translation) if limb else {}
        probe = dict(protected_vertices=len(fixed), max_drift_cm=drift, worst_vertex=worst,
                     max_motion_cm=max(movement), ik_error_cm=metrics.get("target_error_cm"), **metrics)
        if limb:
            probe["target_offset_cm"] = delta.to_tuple()
        report["probes"][name] = probe
        if not fixed and (len(chains) > 1 or not limb):
            report["warnings"].append(f"{name}: no protected reference vertices.")
        if drift is not None and drift > tolerance:
            report["warnings"].append(f"{name}: protected vertex {worst} moved {drift:.3f} cm.")
        if max(movement) < tolerance or metrics.get("solver_error_cm", 0) > tolerance:
            report["warnings"].append(f"{name}: verify target reach and driven geometry.")
    report["status"] = "review" if report["warnings"] else "pass" if probes else "no_ik_or_wheels"
    return report


def save_report(report, suffix=""):
    directory = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_saved_dir())) / "MeshToRig"
    directory.mkdir(parents=True, exist_ok=True)
    name = report["mesh"].split(".")[0].removeprefix("/Game/").replace("/", "_")
    path = directory / (name + suffix + ".json")
    path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    log = ue.log_warning if report["warnings"] else ue.log
    log(f"Mesh to Rig: deformation check {report['status']} · {path}")
    for line in report["warnings"]:
        log("Mesh to Rig: " + line)
    return path
