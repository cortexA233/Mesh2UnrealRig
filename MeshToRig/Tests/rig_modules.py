"""Exercise built Control Rigs in Unreal, including channel changes and backwards solve."""
from math import dist, pi, sqrt
from pathlib import Path
from uuid import uuid4

import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig import editing, guide_editor
from mesh_to_rig.binding import read_mesh
from mesh_to_rig.guides import bounds
from mesh_to_rig.samples import create_samples


def key(name, control=False):
    return ue.RigElementKey(type=ue.RigElementType.CONTROL if control else ue.RigElementType.BONE, name=name)


def wheel_test(source):
    g = rig.fit(source, "Vehicle")
    settings = guide_editor.MeshRigGuideSettings()
    guide_editor.show_attributes(settings, g.modules["wheel_front_l"])
    assert abs(settings.radius - 26) < 0.01 and settings.steer
    settings.control_scale = 1.5
    name = "wheel_front_l"
    g = editing.set_joint(g, name, "drive_l", "chassis", g.positions[name], guide_editor.attributes(settings))
    low, high = bounds(read_mesh(source)[1])
    data = editing.profile_data(g, "+X", low, high)
    profile = "VehicleTest_" + uuid4().hex[:8]
    directory = Path(ue.Paths.convert_relative_path_to_full(ue.Paths.project_config_dir())) / "MeshToRig"
    editing.save_profile(directory, profile, data)
    loaded = rig.fit(source, profile)
    assert loaded.modules["drive_l"]["scale"] == 1.5 and loaded.modules["drive_l"]["steer"]
    assert abs(loaded.modules["drive_l"]["radius_cm"] - 26) < 0.01
    mesh, cr = rig.generate(source, guides=loaded, skin="Rigid", output="/Game/TestModules")
    assert mesh.get_editor_property("default_animating_rig") == cr
    instance = cr.create_control_rig()
    h = instance.get_hierarchy()

    def channel(name, value):
        h.set_control_value(key(name, True), h.make_control_value_from_float(value))

    def check(name, desired):
        t = h.get_global_transform(key(name))
        assert dist(t.translation.to_tuple(), loaded.positions[name]) < 0.01
        assert dist(t.rotation.vector_up().to_tuple(), desired) < 0.001, (name, t.rotation)

    channel("travel_cm", 26 * pi / 2)
    channel("steer_deg", 45)
    for _ in range(2):
        assert instance.execute("Forwards Solve")
        check("drive_l", (sqrt(0.5), sqrt(0.5), 0))
        check("wheel_front_r", (sqrt(0.5), sqrt(0.5), 0))
        check("wheel_rear_r", (1, 0, 0))
        check("wheel_rear_l", (1, 0, 0))
    assert instance.execute("Backwards Solve")
    for name in ("travel_cm", "steer_deg"):
        assert h.get_float_from_control_value(h.get_control_value(key(name, True))) == 0
    assert instance.execute("Forwards Solve")
    check("drive_l", (sqrt(0.5), sqrt(0.5), 0))
    check("wheel_rear_l", (1, 0, 0))
    ue.log("MTRTEST WHEELS PASS quarter turn, front steer 45 deg, rear straight, FK bake, repeat solve")


def limb_test(source):
    g = rig.fit(source, "Spider")
    end = "foot_01_l"
    g.label(end, "FK")
    assert len(g.limbs) == 7
    settings = guide_editor.MeshRigGuideSettings()
    guide_editor.show_attributes(settings, {"label": "TwoBoneIK", "default_ik": False, "scale": 0.75})
    g = editing.set_joint(g, end, "claw_l", g.parents[end], g.positions[end], guide_editor.attributes(settings))
    assert len(g.limbs) == 8 and g.modules["claw_l"]["default_ik"] is False
    for name, label, attrs in [("hip_01_l", "Wheel", {"radius_cm": 12}),
                               ("abdomen", "Wheel", {"radius_cm": -1}),
                               ("head", "TwoBoneIK", {}), ("head", "Other", {})]:
        try:
            g.label(name, label, **attrs)
        except ValueError:
            continue
        raise AssertionError(f"Invalid module {name} / {label} accepted.")
    _, cr = rig.generate(source, guides=g, skin="Rigid", output="/Game/TestModules")
    instance = cr.create_control_rig()
    assert instance.execute("Forwards Solve")
    h = instance.get_hierarchy()
    weight = key("claw_l_ik", True)
    assert h.get_float_from_control_value(h.get_control_value(weight)) == 0
    target = ue.Vector(*g.positions["claw_l"]) + ue.Vector(0, 0, 6)
    h.set_global_transform(key("claw_l_ik_ctrl", True), ue.Transform(location=target))
    h.set_control_value(weight, h.make_control_value_from_float(1))
    assert instance.execute("Forwards Solve")
    error = (h.get_global_transform(key("claw_l")).translation - target).length()
    assert error < 0.05, error
    ue.log(f"MTRTEST LABELS PASS renamed IK end, FK default, IK switch errorCm={error:.6f}")


samples = create_samples()
wheel_test(samples["Vehicle"])
limb_test(samples["Spider"])
for profile, source in [("Custom", samples["Vehicle"]), ("Chain", ue.load_asset("/Engine/BasicShapes/Cube"))]:
    guides = rig.fit(source, profile, facing="+Z")
    assert not guides.limbs
    _, bp = rig.generate(source, guides=guides, skin="Smooth", output="/Game/TestModules")
    assert bp.create_control_rig().execute("Forwards Solve")
    ue.log(f"MTRTEST PASS {profile} FK")
ue.log("MTRTEST MODULES PASS")
