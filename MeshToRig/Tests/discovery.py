"""Fit unlabelled meshes, keeping the original named profiles as a regression baseline."""
from math import dist
import unreal as ue
import mesh_to_rig as mtr
from mesh_to_rig.deformation import read_binding


def run(results):
    recommendations = {}
    created = {}
    poses = 0
    for name, data in results.items():
        source = ue.load_asset(data["source"])
        guess = mtr.recommend(source)
        recommendations[name] = [guess["profile"], guess["facing"]]
        assert guess["profile"] == data["profile"], (name, guess)
        from mesh_to_rig.stress import read_setup
        assert guess["facing"] == read_setup(ue.load_asset(data["mesh"]))[-1], (name, guess)
        from mesh_to_rig.binding import read_mesh
        from mesh_to_rig.discovery import classify
        _, points, faces = read_mesh(source)
        rotated = classify([(-y*2+23, x*2-99, z*2+17) for x, y, z in points], faces)
        expected = {"+X": "+Y", "+Y": "-X", "-X": "-Y", "-Y": "+X", "+Z": "+Z", "-Z": "-Z"}
        assert rotated["profile"] == guess["profile"] and rotated["facing"] == expected[guess["facing"]], name
        guide = mtr.fit_smart(source)
        guide.validate()
        if name in ("Woman", "ShibaInu", "Snake", "DeskFan", "DeskLamp"):
            mesh, bp = mtr.generate(source, guides=guide, skin=guess["skin"])
            assert bp.create_control_rig().execute("Forwards Solve")
            report = mtr.stress_test(mesh, bp, guide, save=False)
            assert not report["warnings"], (name, report["warnings"])
            poses += len(report["poses"])
            points, _, weights = read_binding(mesh)
            used = {n for r in weights for n in r}
            created[name] = len(guide.positions)
            if name == "Woman":
                extra = mtr.fit_extensions(source, mtr.fit(source), "hand_l", "-Y", -68., prefix="finger")
                assert any(n.startswith("finger_") for n in extra.positions)
                assert any(n.startswith("digit_") and n.endswith("_l") for n in used)
                assert any(n.startswith("digit_") and n.endswith("_r") for n in used)
            if name == "ShibaInu":
                tail = [p for n, p in guide.positions.items() if n.startswith("tail_")]
                assert len(tail) >= 4 and tail[-1][1] > tail[0][1]+6 and tail[-1][2] > 50, tail
                assert "tail_03" in used
            if name == "Snake":
                assert min(p[1] for p in guide.positions.values()) < -25
            if name == "DeskLamp":
                assert dist(guide.positions["tip"], (0, 9.5, 49)) < 2, guide.positions
            if name == "DeskFan":
                assert dist(guide.positions["tip"], (0, 1.6, 16.5)) < .1, guide.positions
            if name in ("DeskLamp", "DeskFan"):
                from mesh_to_rig.topology import Topology
                parts = Topology(points, faces).parts
                moving = [part for part in parts if weights[part.vertices[0]] == {"tip": 1.0}]
                assert len(moving) == (4 if name == "DeskFan" else 1)
    return dict(recommendations=recommendations, rotated_inputs=len(results), rebuilt_joints=created, stress_poses=poses)
