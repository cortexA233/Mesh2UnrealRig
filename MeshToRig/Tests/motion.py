"""Acceptance of true, interpolated Sequencer poses on reloaded assets."""
from pathlib import Path
import runpy
import unreal as ue
import mesh_to_rig as mtr

take = runpy.run_path(str(Path(__file__).with_name("sequence_case.py")))["take"]


def run(results):
    clips = {}
    editor = ue.LevelSequenceEditorBlueprintLibrary
    for name, data in results.items():
        mesh = ue.load_asset(data["mesh"])
        profile = data["profile"]
        if profile == "Vehicle":
            channel = "travel_cm"
        elif profile in ("Chain", "Custom"):
            from mesh_to_rig.stress import read_setup
            channel = list(read_setup(mesh)[1].positions)[-2 if profile == "Chain" else -1] + "_ctrl.Rotation.X"
        else:
            channel = "head_ctrl.Rotation.Z"
        with take(mesh, {channel: {0: 0, 2: 6, 4: 0}}):
            editor.set_current_time(3)
            report = mtr.audit_sequence(mesh, save=False)
            assert editor.get_current_time() == 3
            assert report["samples"] == 5 and report["peak_motion_cm"] > .01, name
            assert not report["warnings"], (name, report["warnings"])
            clips[name] = round(report["peak_motion_cm"], 5)

    mesh = ue.load_asset(results["Woman"]["mesh"])
    with take(mesh, {"root_ctrl.Location.X": {0: 0, 2: 10, 4: 0},
                     "head_ctrl.Rotation.Z": {0: 0, 1: 0, 2: 141, 3: 0, 4: 0}}):
        report = mtr.audit_sequence(mesh)
        events = {(e["frame"], e["kind"], e["bone"]) for e in report["findings"]}
        assert (2, "slide", "foot_l") in events and (2, "flip", "head") in events, events
        assert mtr.jump_to_issue(report) == editor.get_current_time() != 0
    with take(mesh, {"head_ctrl.Location.Z": {0: 0, 1: 35, 2: 0}}, end=3):
        report = mtr.audit_sequence(mesh, save=False)
        assert any(e["kind"] == "stretch" and e["vertices"] and e["frame"] == 1
                   for e in report["findings"]), report
    ue.log("MTRTEST MOTION PASS")
    return dict(peak_motion_cm=clips, samples_per_clip=5, injected_slide_flip_stretch=True)
