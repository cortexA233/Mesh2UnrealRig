"""Integration assertions for final skin weights. Supply the three static test inputs in a disposable project."""
from math import dist

import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig import binding
from mesh_to_rig.topology import Topology


CASES = [("Fox", "/Game/StaticOnly/Fox/SM_Fox", "Quadruped", "Smooth"),
         ("Spider", "/Game/StaticOnly/Spider/SM_Spider", "Spider", "Smooth"),
         ("Sedan", "/Game/Inputs/Sedan/SM_Sedan", "Vehicle", "Rigid")]


def check(name, mesh, g):
    skin = ue.SkinWeightModifier()
    assert skin.set_skeletal_mesh(mesh)
    weights = [{str(k): v for k, v in skin.get_vertex_weights(i).items()}
               for i in range(skin.get_num_vertices())]
    assert all(0 < len(w) <= 4 and abs(sum(w.values()) - 1) < 0.0002 for w in weights)
    points, faces = binding.skin_geometry(mesh, len(weights))
    if name == "Fox":
        # The four independent ground-contact patches must each follow just their own paw.
        soles = set()
        for (x, y, z), w in zip(points, weights):
            if z < 16:
                opposite = "_l" if x < 0 else "_r"
                assert all(not k.endswith(opposite) for k in w), (x, y, z, w)
            if z < 2:
                foot = ("front" if y > 0 else "hind") + "_foot_" + ("l" if x > 0 else "r")
                assert w == {foot: 1.0}, (foot, w)
                soles.add(foot)
        assert len(soles) == 4
    if name == "Spider":
        # Identify physical legs independently by their low tips. Test every vertex, including eyes.
        limbs = {joint for limb in g.limbs for joint in limb.joints}
        targets = set()
        topology = Topology(points, faces)
        assert len(topology.parts) == 15
        for part in topology.parts:
            tip = min((points[i] for i in part.vertices), key=lambda p: p[2])
            assigned = set().union(*(weights[i] for i in part.vertices))
            if tip[2] < 3:
                limb = min(g.limbs, key=lambda chain: dist(g.positions[chain.end], tip))
                assert assigned == set(limb.joints), (limb, assigned)
                targets.add(limb.end)
            else:
                assert assigned.isdisjoint(limbs), assigned
        assert len(targets) == 8
    if name == "Sedan":
        trim = [w for (_, y, _), w in zip(points, weights) if abs(y) > 115]
        # Includes all 40 plate/light vertices and 28 adjacent body vertices.
        assert len(trim) == 68
        assert all(not any(k.startswith("wheel_") for k in w) for w in trim)
        for joint, module in g.modules.items():
            if module["label"] == "Wheel":
                assert weights.count({joint: 1.0}) == 216, joint


def run(paths=None):
    for name, path, profile, mode in CASES:
        source = ue.load_asset(paths[name] if paths else path)
        assert isinstance(source, ue.StaticMesh), path
        for choice in (profile, name + "Reviewed"):
            g = rig.fit(source, choice, "+Y")
            if name == "Fox" and choice == profile:
                reference = rig.fit(source, "FoxReviewed", "+Y")
                for joint in ("pelvis", "hind_thigh_l", "hind_calf_r", "front_calf_l"):
                    assert dist(g.positions[joint], reference.positions[joint]) < 6, joint
            if name == "Spider" and choice == profile:
                reference = rig.fit(source, "SpiderReviewed", "+Y")
                assert len(g.limbs) == 8
                for limb in g.limbs:
                    assert dist(g.positions[limb.bend], reference.positions[limb.bend]) < 12
            mesh, bp = rig.generate(source, guides=g, skin=mode, output="/Game/TestIsolation")
            assert bp.create_control_rig().execute("Forwards Solve")
            check(name, mesh, g)
            offsets = {"Fox": {"front_foot_l": (0, 10, 12)}, "Spider": {"foot_01_l": (0, -23, 49)}}
            report = rig.audit_deformation(mesh, bp, g, offsets.get(name))
            assert report["status"] == "pass", report["warnings"]
            for probe in report["probes"].values():
                assert probe["max_drift_cm"] < .001 and probe["max_motion_cm"] > 1
            from mesh_to_rig.deformation import save_report
            save_report(report)
            ue.log(f"MTRTEST ISOLATION PASS {choice} {mesh.get_path_name()}")


if __name__ == "__main__":
    run()
