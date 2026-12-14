"""Disposable UE project test of real viewport actors, tree edits and a saved profile."""
from math import dist
from pathlib import Path
from uuid import uuid4

import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig import editor, guide_editor, editing
from mesh_to_rig.menus import install_menu
from mesh_to_rig.samples import create_samples


def rejected(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Invalid edit accepted")


def test():
    source = create_samples()["Hexapod"]
    tree = rig.fit(source, "Hexapod")
    view = editor.Preview(source, tree, "Rigid", "/Game/TestGuides", "+X")
    try:
        view.show()
        assert len(view.markers) == 21
        assert len(view.links) == 20
        guide_editor.run(view, "parts")
        parts = list(view.parts.values())
        assert len(parts) > 6
        assert sum(a.dynamic_mesh_component.get_dynamic_mesh().get_triangle_count()
                   for a in parts) == len(view.faces)
        guide_editor.run(view, "parts")
        assert all(not ue.SystemLibrary.is_valid(a) for a in parts)
        view.actors.set_selected_level_actors([view.markers["hip_01_l"]])
        guide_editor.run(view, "branch")
        assert set(view.actors.get_selected_level_actors()) == {
            view.markers[n] for n in ("hip_01_l", "knee_01_l", "foot_01_l")}
        guide_editor.run(view, "toggle")
        assert not view.model.static_mesh_component.is_visible()
        assert view.links["knee_01_l"].static_mesh_component.is_visible()
        guide_editor.run(view, "toggle")
        assert ue.AppMsgType.YES_NO and ue.AppReturnType.YES
        actor = view.markers["hip_01_l"]
        view.actors.set_selected_level_actors([actor])
        actor.set_actor_location(actor.get_actor_location() + ue.Vector(0, -2, 1), False, True)
        assert guide_editor.selected_guide(view) == "hip_01_l"
        guide_editor.run(view, "mirror")
        link_center = view.links["knee_01_l"].get_actor_location()
        expected = (actor.get_actor_location() + view.markers["knee_01_l"].get_actor_location()) * 0.5
        assert (link_center - expected).length() < 0.01
        assert dist(view.read().positions["hip_01_r"], (32, 18, 41)) < 0.01
        guide_editor.run(view, "duplicate")
        assert len(view.read().limbs) == 7 and len(view.markers) == 24
        guide_editor.run(view, "undo")
        assert len(view.read().limbs) == 6 and len(view.markers) == 21
        guide_editor.run(view, "redo")
        assert len(view.read().limbs) == 7
        guide_editor.run(view, "undo")
        view.apply(editing.insert_parent(view.read(), "head", "neck"))
        assert view.read().parents["head"] == "neck"
        assert view.read().parents["neck"] == "thorax"
        guide_editor.run(view, "undo")
        # Edit via the same settings UObject used by the modal, without opening a blocking dialog.
        options = guide_editor.MeshRigGuideSettings()
        options.joint, options.parent_joint = "antenna_l", "head"
        options.position = ue.Vector(52, -8, 74)
        view.apply(editing.set_joint(view.read(), None, options.joint, options.parent_joint,
                                     options.position.to_tuple()), options.joint)
        guide_editor.run(view, "mirror")
        assert view.read().positions["antenna_r"] == (52, 8, 74)
        view.apply(editing.set_joint(view.read(), "antenna_l", "probe_l", "abdomen", (40, -8, 70)))
        view.apply(editing.remove_branch(view.read(), "antenna_r"))
        assert "antenna_r" not in view.markers and view.read().parents["probe_l"] == "abdomen"
        rejected(editing.set_joint, view.read(), "thorax", "thorax", "head", (0, 0, 50))
        rejected(editing.set_joint, view.read(), "head", "abdomen", "root", (1, 2, 3))
        rejected(editing.set_joint, view.read(), "foot_01_l", "foot_01_l", "head", (1, 2, 3))
        assert len(view.markers) == 22
        data = editing.profile_data(view.read(), "+X", view.low, view.high)
        profile = "BeetleTest_" + uuid4().hex[:8]
        directory = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_config_dir())) / "MeshToRig"
        editing.save_profile(directory, profile, data)
        rejected(editing.save_profile, directory, profile, data)
        rejected(editing.save_profile, directory, "../Other", data)
        install_menu()
        guides = rig.fit(source, profile)
        assert guides.parents == view.guides.parents and len(guides.limbs) == 6
        assert max(dist(p, guides.positions[n]) for n, p in view.guides.positions.items()) < 0.001
        view.draw(0.016)
        mesh, cr = rig.generate(source, guides=guides, skin="Rigid", output="/Game/TestGuides")
        assert cr.get_preview_mesh() == mesh
        ue.log(f"MTRTEST Guides saved and rebuilt {profile} joints={len(guides.positions)}")
    finally:
        view.clear()
    assert view.tick is None and not ue.SystemLibrary.is_valid(view.model)
    assert not any(ue.SystemLibrary.is_valid(a) for a in view.markers.values())
    assert not any(ue.SystemLibrary.is_valid(a) for a in view.links.values())
    ue.log("MTRTEST EDITOR PASS")


test()
