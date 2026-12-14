"""Run with UnrealEditor-Cmd -ExecutePythonScript in a disposable project."""
from math import dist

import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig.samples import create_samples


def key(name, control=False):
    kind = ue.RigElementType.CONTROL if control else ue.RigElementType.BONE
    return ue.RigElementKey(type=kind, name=name)


def check(source, profile):
    guides = rig.fit(source, profile)
    legs = {"Quadruped": 4, "Hexapod": 6, "Spider": 8, "Vehicle": 0}
    assert len(guides.limbs) == legs[profile]
    if profile == "Vehicle":
        assert len(guides.positions) == 5
        assert dist(guides.positions["wheel_front_l"], (60, -48, 26)) < 0.01
    elif profile == "Quadruped":
        assert dist(guides.positions["front_thigh_r"], (36, 18, 62)) < 0.1
        assert dist(guides.positions["hind_foot_l"], (-36, -18, 3)) < 0.1
        assert not any(k.startswith("tail") for k in guides.positions)
    else:
        assert dist(guides.positions["foot_01_r"], (85, 62, 3)) < 0.1
        assert dist(guides.positions["knee_01_r"], (62, 46, 63)) < 0.1
    mesh, asset = rig.generate(source, guides=guides, skin="Rigid", output="/Game/TestTemplates")
    assert mesh.get_editor_property("default_animating_rig") == asset
    assert mesh.skeleton and asset.get_preview_mesh() == mesh
    skin = ue.SkinWeightModifier()
    assert skin.set_skeletal_mesh(mesh)
    owners = set()
    for i in range(skin.get_num_vertices()):
        weights = skin.get_vertex_weights(i)
        assert len(weights) == 1 and abs(sum(weights.values()) - 1) < 0.0002
        owners.update(map(str, weights.keys()))
    assert "root" not in owners
    if profile == "Vehicle":
        assert owners == set(guides.positions), owners
    worst = 0
    for limb in guides.limbs:
        assert {limb.start, limb.bend, limb.end} <= owners, (limb, owners)
        instance = asset.create_control_rig()
        hierarchy = instance.get_hierarchy()
        assert instance.execute("Forwards Solve")
        def location(name):
            return hierarchy.get_global_transform(key(name)).translation
        target = location(limb.end) * 0.85 + location(limb.start) * 0.15
        hierarchy.set_global_transform(key(limb.end + "_ik_ctrl", True), ue.Transform(location=target))
        assert instance.execute("Forwards Solve")
        worst = max(worst, (location(limb.end) - target).length())
        assert instance.execute("Backwards Solve") and instance.execute("Forwards Solve")
        worst = max(worst, (location(limb.end) - target).length())
        assert worst < 0.05, (limb, worst)
    ue.log(f"MTRTEST PASS {profile} bones={len(guides.positions)+1} vertices={skin.get_num_vertices()} "
           f"legs={len(guides.limbs)} maxErrorCm={worst:.6f}")


samples = create_samples()
assert samples == create_samples()
for name, source in samples.items():
    check(source, name)
for wrong, source in (("Spider", samples["Hexapod"]), ("Vehicle", samples["Spider"])):
    try:
        rig.fit(source, wrong)
    except ValueError:
        continue
    raise AssertionError(f"Should reject {wrong} for {source}")
ue.log("MTRTEST TEMPLATES PASS")
