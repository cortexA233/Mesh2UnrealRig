"""Check both sides of a real wheel/trim regression, without using an existing user rig."""
import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig import binding, editing, editor, guide_editor
from mesh_to_rig.samples import create_samples
from mesh_to_rig.topology import Topology


def test():
    source = create_samples()["Vehicle"]
    _, points, faces = binding.read_mesh(source)
    g = rig.fit(source, "Vehicle")
    # The rover's highest component is the roof. It must not turn with a front wheel.
    topology = Topology(points, faces)
    roof = max(topology.parts, key=lambda p: max(points[i][2] for i in p.vertices))
    bad = editing.assign_parts(g, [roof.key], "wheel_front_l")
    for tree, status in [(bad, "review"), (g, "pass")]:
        mesh, asset = rig.generate(source, guides=tree, skin="Rigid", output="/Game/TestDrift")
        report = rig.audit_deformation(mesh, asset, tree)
        assert report["status"] == status, report
        assert (report["probes"]["travel_cm"]["max_drift_cm"] > 1) == (status == "review")
        stress = rig.stress_test(mesh, asset, tree, save=False)
        assert set(stress["poses"]) == {"roll_90", "steer_-30", "steer_30"}
        assert ("drift" in stress["poses"]["roll_90"]["findings"]) == (status == "review")
        if status == "review":
            try:
                loaded, path = editor.inspect_mesh(mesh)
                assert loaded["status"] == "review" and path.is_file()
                view = editor.preview
                assert "drift" in view.overlay.surface.get_actor_label()
                first = view.overlay.pose
                guide_editor.run(view, "next_pose")
                assert view.overlay.pose != first
                guide_editor.run(view, "previous_pose")
                assert view.overlay.pose == first
                guide_editor.run(view, "rest")
                marker = view.markers["wheel_front_l"]
                view.actors.set_selected_level_actors([marker])
                guide_editor.run(view, "weights")
                assert "Bound weights" in view.overlay.surface.get_actor_label()
                marker.set_actor_location(marker.get_actor_location() + ue.Vector(0, 1, 0), False, True)
                view.draw(.5)
                assert view.overlay.surface is None and view.overlay.result is None
            finally:
                editor.clear_preview()
    ue.log("MTRTEST DEFORMATION PASS")


test()
