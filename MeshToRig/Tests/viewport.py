"""Exercise the live guide overlay without editing source assets."""
import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig import editor, guide_editor
from mesh_to_rig.samples import create_samples


def test():
    source = create_samples()["Spider"]
    g = rig.fit(source, "Spider")
    preview = editor.Preview(source, g, "Rigid", "/Game/TestOverlay", "+X")
    actors = preview.actors
    try:
        preview.show()
        first = preview.markers["knee_01_l"]
        actors.set_selected_level_actors([first])
        guide_editor.run(preview, "weights")
        layer = preview.overlay.surface
        assert layer and not preview.model.static_mesh_component.is_visible()
        mesh = layer.dynamic_mesh_component.get_dynamic_mesh()
        assert mesh.get_triangle_count() == len(preview.faces)
        assert ue.GeometryScript_MeshQueries.get_has_vertex_colors(mesh)
        assert "knee_01_l" in layer.get_actor_label()
        actors.set_selected_level_actors([preview.markers["knee_02_l"]])
        preview.draw(.4)
        assert "knee_02_l" in preview.overlay.surface.get_actor_label()
        guide_editor.run(preview, "axes")
        axes = list(preview.overlay.axes)
        assert len(axes) >= 4
        guide_editor.run(preview, "parts")
        assert not preview.overlay.surface
        assert preview.parts
    finally:
        preview.clear()
    assert all(not ue.SystemLibrary.is_valid(a) for a in axes)
    assert not ue.SystemLibrary.is_valid(layer)
    ue.log("MTRTEST VIEWPORT PASS")


test()
