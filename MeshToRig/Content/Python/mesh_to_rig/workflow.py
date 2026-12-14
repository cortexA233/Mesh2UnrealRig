"""Versioned rebuilds, generated LODs and incremental per-asset batch reports."""
from copy import deepcopy
import json
from pathlib import Path
from uuid import uuid4

import unreal as ue

from .discovery import fit_smart, recommend
from .stress import read_setup, stress_test
from .weight_edit import SkinEdits


def build_lods(mesh, count):
    if type(count) is not int or not 1 <= count <= 8:
        raise ValueError("Choose 1 to 8 LODs, including LOD 0.")
    if count == 1:
        return
    editor = ue.get_editor_subsystem(ue.SkeletalMeshEditorSubsystem)
    if (not editor.regenerate_lod(mesh, count, False, False) or editor.get_lod_count(mesh) != count
            or any(editor.get_num_verts(mesh, i) <= 0 for i in range(count))):
        raise RuntimeError("Failed to generate skeletal LODs. Check mesh reduction support.")


def compatibility(mesh, guides):
    """List structure changes before attempting to reuse saved vertex weights."""
    previous = read_setup(mesh)[1]
    before, after = set(previous.positions), set(guides.positions)
    changed = sorted(n for n in before & after if previous.parents[n] != guides.parents[n])
    old_twist = {n for n, s in previous.modules.items() if s.get("twist")}
    new_twist = {n for n, s in guides.modules.items() if s.get("twist")}
    return dict(added=sorted(after-before), removed=sorted(before-after), reparented=changed,
                removed_helpers=sorted(old_twist-new_twist), changed_facing=tuple(previous.axes) != tuple(guides.axes))


def rebuild(mesh, guides=None, *, preserve="all", lod_count=None, output=None):
    """Build a new rig. Reuse all final rows, locked rows only or no old rows."""
    from . import generate
    source, saved, mode, folder, _ = read_setup(mesh)
    tree = deepcopy(guides if guides is not None else saved)
    tree.validate()
    if preserve not in ("all", "locked", "none"):
        raise ValueError("Use all, locked or none for preserve.")
    diff = compatibility(mesh, tree)
    edits = None
    if preserve != "none":
        if any(diff[k] for k in ("removed", "reparented", "removed_helpers", "changed_facing")):
            raise ValueError(f"Incompatible skeleton. Review changes or refit weights. {diff}")
        edits = SkinEdits(mesh)
        edits.guides = tree
        edits.locked_only = preserve == "locked"
    if lod_count is None:
        lod_count = ue.get_editor_subsystem(ue.SkeletalMeshEditorSubsystem).get_lod_count(mesh)
    new, rig = generate(source, guides=tree, skin=mode, output=output or folder, edits=edits, lod_count=lod_count)
    return dict(mesh=new, rig=rig, changes=diff, stress=stress_test(new, rig, tree))


def batch_generate(sources, *, output="/Game/AutoRigs", lod_count=1, allow_ambiguous=False):
    """Continue after each asset error. Store diagnostics and the paths of successful builds."""
    from . import generate
    sources = list(sources)
    if not sources:
        raise ValueError("Select one or more Static Meshes.")
    directory = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_saved_dir())) / "MeshToRig"
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / ("batch_" + uuid4().hex + ".json")
    items = []
    with ue.ScopedSlowTask(len(sources), "Mesh to Rig") as progress:
        progress.make_dialog(True)
        for source in sources:
            if progress.should_cancel():
                break
            label = source.get_path_name() if isinstance(source, ue.Object) else str(source)
            progress.enter_progress_frame(1, label)
            item = dict(source=label)
            try:
                if not isinstance(source, ue.StaticMesh):
                    raise ValueError("Expected a Static Mesh.")
                guess = recommend(source)
                item.update(profile=guess["profile"], facing=guess["facing"], skin=guess["skin"])
                if guess["ambiguous"] and not allow_ambiguous:
                    item.update(status="review", reason="Review the suggested profile, pivots and facing first.")
                else:
                    tree = fit_smart(source)
                    mesh, rig = generate(source, guides=tree, skin=guess["skin"], output=output, lod_count=lod_count)
                    item.update(mesh=mesh.get_path_name(), rig=rig.get_path_name())
                    report = stress_test(mesh, rig, tree)
                    item.update(status=report["status"], warnings=report["warnings"], adjustments=report["adjustments"])
            except Exception as exc:
                item.update(status="error", reason=str(exc))
                ue.log_warning(f"Mesh to Rig: {label}: {exc}")
            items.append(item)
            path.write_text(json.dumps(dict(items=items, requested=len(sources)), indent=2, allow_nan=False),
                            encoding="utf8")
    return dict(items=items, cancelled=len(items) != len(sources), path=str(path))
