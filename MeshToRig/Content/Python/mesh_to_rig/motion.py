"""Read an active Sequencer take without writing keys. Frames are display frames."""
from math import degrees, dist, isfinite

import unreal as ue

from .controls import bone
from .deformation import estimate, save_report
from .stress import StressSession, read_setup


editor = ue.LevelSequenceEditorBlueprintLibrary
sequencer = ue.ControlRigSequencerLibrary


def active_track(mesh=None):
    seq = editor.get_current_level_sequence()
    if not seq or seq != editor.get_focused_level_sequence() or editor.is_playing():
        raise ValueError("Pause and open the top-level Level Sequence first.")
    found = []
    for binding in sequencer.get_control_rigs(seq):
        for obj in editor.get_bound_objects(seq.get_binding_id(binding.proxy)):
            components = ([obj] if isinstance(obj, ue.SkeletalMeshComponent) else
                          obj.get_components_by_class(ue.SkeletalMeshComponent) if isinstance(obj, ue.Actor) else [])
            for component in components:
                asset = component.get_skeletal_mesh_asset()
                if not asset or (mesh and asset != mesh):
                    continue
                bp = asset.get_editor_property("default_animating_rig")
                rig = binding.control_rig
                if bp and rig and rig.get_class() == bp.generated_class():
                    found.append((seq, rig, component, asset))
    if len(found) != 1:
        raise ValueError("Select one generated Skeletal Mesh with a unique, bound default Control Rig track.")
    return found[0]


def seek(frame, rig):
    pos = ue.MovieSceneSequencePlaybackParams(frame=ue.FrameTime(ue.FrameNumber(frame)),
        position_type=ue.MovieScenePositionType.FRAME, update_method=ue.UpdatePositionMethod.JUMP)
    editor.set_global_position(pos)
    editor.force_update()
    if not rig.execute("Forwards Solve"):
        raise RuntimeError(f"Control Rig evaluation failed at {frame}")


def audit_sequence(mesh=None, start=None, end=None, *, save=True, planted=None, slide_cm=None, flip_deg=100):
    """Scan [start, end). Optional planted={bone: [(start, end), ...]} overrides contact inference."""
    seq, rig, component, mesh = active_track(mesh)
    guides = read_setup(mesh)[1]
    check = StressSession(mesh, mesh.get_editor_property("default_animating_rig"), guides)
    start = seq.get_playback_start() if start is None else start
    end = seq.get_playback_end() if end is None else end
    threshold = slide_cm if slide_cm is not None else max(.1, check.span * .003)
    if (not seq.get_playback_start() <= start < end <= seq.get_playback_end()
            or not isfinite(threshold) or threshold <= 0 or not 0 < flip_deg <= 180):
        raise ValueError("Invalid scan interval or motion threshold")
    feet = [s.end for s in guides.limbs if "foot" in s.end]
    if planted is not None and set(planted) - set(feet):
        raise ValueError("Unknown planted foot")
    h = rig.get_hierarchy()
    rest = {name: h.get_global_transform(bone(name), True) for name in ("root", *guides.positions)}
    report = dict(mesh=mesh.get_path_name(), sequence=seq.get_path_name(), start=start, end=end,
                  samples=0, slide_cm=threshold, flip_deg=flip_deg, peak_motion_cm=0.,
                  findings=[], warnings=[], status="pass")
    anchors, previous, ground = {}, {}, {}

    def flag(kind, name, ids, value, severity="warning"):
        ids = sorted(ids)
        pos = points[ids[0]] if ids else h.get_global_transform(bone(name)).translation.to_tuple()
        report["findings"].append(dict(frame=frame, kind=kind, bone=name, vertices=ids[:32],
            vertex_count=len(ids), value=value, severity=severity,
            world_cm=world.transform_location(ue.Vector(*pos)).to_tuple()))
        report["warnings"].append(f"frame {frame}: {kind} ({name})")

    position = editor.get_global_position()
    try:
        with ue.ScopedSlowTask(end-start, "Mesh to Rig · Sequencer") as progress:
            progress.make_dialog(True)
            for frame in range(start, end):
                if progress.should_cancel():
                    raise RuntimeError("Scan cancelled. No partial report saved.")
                progress.enter_progress_frame(1, f"Frame {frame}")
                seek(frame, rig)
                world = component.get_world_transform()
                points = estimate(check.points, check.weights, rest, h)
                if not all(all(map(isfinite, p)) for p in points):
                    raise RuntimeError(f"Non-finite skinned position at frame {frame}")
                report["peak_motion_cm"] = max(report["peak_motion_cm"], max(map(dist, points, check.points)))
                root = h.get_global_transform(bone("root"))
                local = [root.inverse_transform_location(ue.Vector(*p)).to_tuple() for p in points]
                stats, marks = check.check.measure(local)
                for kind, ids in marks.items():
                    weights = check.weights[min(ids)]
                    flag(kind, max(weights, key=weights.get), ids, len(ids), "error")
                if stats["intersection_check_limited"]:
                    flag("incomplete", "root", (), None, "error")
                for name in guides.positions:
                    rot = h.get_local_transform(bone(name)).rotation
                    if name in previous:
                        angle = degrees(rot.angular_distance(previous[name]))
                        if angle > flip_deg:
                            flag("flip", name, (), angle)
                    previous[name] = rot
                for name in feet:
                    p = world.transform_location(h.get_global_transform(bone(name)).translation)
                    height = ground.setdefault(name, world.transform_location(rest[name].translation).z)
                    on_floor = (abs(p.z - height) <= threshold if planted is None else
                                any(a <= frame < b for a, b in planted.get(name, ())))
                    if not on_floor:
                        anchors.pop(name, None)
                        continue
                    ref = anchors.setdefault(name, p)
                    slide = dist((ref.x, ref.y), (p.x, p.y))
                    if slide > threshold:
                        flag("slide", name, (), slide)
                    if planted is not None and abs(p.z - ref.z) > threshold:
                        flag("lift", name, (), abs(p.z - ref.z))
                report["samples"] += 1
    finally:
        position.update_method = ue.UpdatePositionMethod.JUMP
        editor.set_global_position(position)
        editor.force_update()
        rig.execute("Forwards Solve")
    if report["warnings"]:
        report["status"] = "review"
    if save:
        save_report(report, "_motion")
    return report


def jump_to_issue(report, index=0):
    """Jump to a flagged display frame and highlight the suspect points in the level."""
    mesh = ue.load_asset(report["mesh"])
    seq, rig, component, _ = active_track(mesh)
    if seq.get_path_name() != report["sequence"] or not report["findings"]:
        raise ValueError("No matching issues for the open sequence.")
    frames = sorted({e["frame"] for e in report["findings"]})
    frame = frames[index % len(frames)]
    seek(frame, rig)
    for issue in report["findings"]:
        if issue["frame"] == frame:
            ue.SystemLibrary.draw_debug_point(component, ue.Vector(*issue["world_cm"]), 18,
                                               ue.LinearColor(1., .03, .15, 1.), 5.)
    return frame
