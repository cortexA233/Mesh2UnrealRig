"""Production workflow, including failed items and topology protection."""
from copy import deepcopy
import json
from pathlib import Path
import unreal as ue
import mesh_to_rig as mtr
from mesh_to_rig.stress import read_setup


def run(results):
    original = ue.load_asset(results["Woman"]["mesh"])
    previous = original.get_editor_property("default_animating_rig")
    start = mtr.SkinEdits(original)
    vertex = min(range(len(start.points)), key=lambda i: start.points[i][1])
    start.paint([vertex], "hand_l", .8)
    start.lock([vertex])
    painted, _ = start.build()
    guides = deepcopy(start.guides)
    p = guides.positions["head"]
    guides.positions["head"] = (p[0], p[1], p[2]+.3)
    result = mtr.rebuild(painted, guides, lod_count=2)
    assert original.get_editor_property("default_animating_rig") == previous
    assert result["mesh"] != painted and result["mesh"].skeleton != painted.skeleton
    assert read_setup(painted)[1].positions["head"][2] != read_setup(result["mesh"])[1].positions["head"][2]
    restored = mtr.SkinEdits(result["mesh"])
    assert restored.locked == {vertex} and abs(restored.rows[vertex]["hand_l"] - .8) < .0002
    api = ue.get_editor_subsystem(ue.SkeletalMeshEditorSubsystem)
    counts = [api.get_num_verts(result["mesh"], i) for i in range(api.get_lod_count(result["mesh"]))]
    assert len(counts) == 2 and 0 < counts[1] < counts[0]
    broken = deepcopy(guides)
    broken.parents["head"] = "spine_02"
    try:
        mtr.rebuild(painted, broken)
    except ValueError:
        pass
    else:
        raise AssertionError("A changed hierarchy was not rejected")
    source = lambda n: ue.load_asset(results[n]["source"])
    batch = mtr.batch_generate([source("DeskFan"), original, source("DeskLamp"), source("sedan")])
    assert [r["status"] for r in batch["items"]] == ["pass", "error", "pass", "review"], batch
    assert json.loads(Path(batch["path"]).read_text())["items"] == batch["items"]
    return dict(batch=[r["status"] for r in batch["items"]], lod_vertices=counts, locked_id=vertex,
                rebuilt=result["mesh"].get_path_name())
