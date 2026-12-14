"""Round-trip artist rules through UE objects, a branch edit and a project JSON profile."""
from pathlib import Path
from uuid import uuid4

import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig import editor, guide_editor, editing
from mesh_to_rig.samples import create_samples
from mesh_to_rig import binding
from mesh_to_rig.topology import Topology


def test():
    source = create_samples()["Hexapod"]
    tree = rig.fit(source, "Hexapod")
    view = editor.Preview(source, tree, "Auto", "/Game/TestRules", "+X")
    try:
        view.show()
        guide_editor.run(view, "parts")
        part_id = next(iter(view.parts))
        view.actors.set_selected_level_actors([view.parts[part_id], view.markers["head"]])
        guide_editor.run(view, "assign")
        assert view.read().part_owners[part_id] == "head"
        options = guide_editor.MeshRigSkinSettings()
        spec = dict(role="Eye", mode="Rigid", owner="head", region="face", exclude=["abdomen"],
                    max_influences=2, falloff=2.5, blend_distance=2.0)
        guide_editor.show_skin(options, spec)
        view.apply(editing.set_skin(view.read(), "head", guide_editor.skin_attributes(options)))
        view.apply(editing.set_joint(view.read(), "head", "skull", "thorax", (35, 0, 46)))
        assert view.read().part_owners[part_id] == "skull"
        assert view.read().skin_rules["skull"]["owner"] == "skull"
        data = editing.profile_data(view.read(), "+X", view.low, view.high)
        directory = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_config_dir())) / "MeshToRig"
        name = "SkinTest_" + uuid4().hex[:8]
        editing.save_profile(directory, name, data)
        restored = rig.fit(source, name)
        assert restored.part_owners == {part_id: "skull"}
        spec["owner"] = "skull"
        assert restored.skin_rules["skull"] == spec
        mesh, _ = rig.generate(source, guides=restored, skin="Rigid", output="/Game/TestRules")
        weights = ue.SkinWeightModifier()
        assert weights.set_skeletal_mesh(mesh)
        final = Topology(*binding.skin_geometry(mesh, weights.get_num_vertices()))
        piece = next(p for p in final.parts if p.key == part_id)
        assert all(list(map(str, weights.get_vertex_weights(v).keys())) == ["skull"] for v in piece.vertices)
        for invalid in ({"exclude": ["missing"]}, {"max_influences": 0}, {"owner": "abdomen"},
                        {"falloff": float("nan")}, {"mode": "Unknown"}):
            try:
                editing.set_skin(restored, "skull", dict(spec, **invalid))
            except ValueError:
                continue
            raise AssertionError(f"Accepted invalid rule {invalid}")
        view.actors.set_selected_level_actors([view.parts[part_id]])
        guide_editor.run(view, "unassign")
        assert not view.read().part_owners
        view.undo()
        assert view.read().part_owners == restored.part_owners
    finally:
        view.clear()
    ue.log("MTRTEST SKIN RULES PASS")


test()
