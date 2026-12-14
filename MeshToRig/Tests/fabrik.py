"""Drive a native multi-link Control Rig from a bent FK chain."""
from math import dist

import unreal as ue
import mesh_to_rig as rig
from mesh_to_rig import guide_editor, editing
from mesh_to_rig.controls import bone


def test():
    g = rig.Guides()
    joints = ["base", "upper", "lower", "tip"]
    parent = "root"
    for n, point in zip(joints, [(-40, 0, 0), (-15, 0, 18), (10, 0, 18), (38, 0, 0)]):
        parent = g.joint(n, parent, point)
    options = guide_editor.MeshRigGuideSettings()
    guide_editor.show_attributes(options, dict(label="FABRIK", links=3))
    g = editing.set_joint(g, "tip", "tip", "lower", g.positions["tip"], guide_editor.attributes(options))
    assert g.limbs[0].joints == tuple(joints)
    try:
        g.label("lower", "TwoBoneIK")
    except ValueError:
        pass
    else:
        raise AssertionError("Overlapping solver accepted")
    source = ue.load_asset("/Engine/BasicShapes/Cube")
    mesh, asset = rig.generate(source, guides=g, skin="Smooth", output="/Game/TestModules")
    assert mesh.get_editor_property("default_animating_rig") == asset
    goal = ue.RigElementKey(type=ue.RigElementType.CONTROL, name="tip_ik_ctrl")
    for target in (ue.Vector(21, 17, 14), ue.Vector(130, 45, 30)):
        instance = asset.create_control_rig()
        h = instance.get_hierarchy()
        assert instance.execute("Forwards Solve")
        h.set_global_transform(goal, ue.Transform(location=target))
        assert instance.execute("Forwards Solve")
        loc = [h.get_global_transform(bone(n)).translation for n in joints]
        if target.x < 100:
            assert (loc[-1] - target).length() < 0.05, loc
        for i, (a, b) in enumerate(zip(loc, loc[1:])):
            length = dist(g.positions[joints[i]], g.positions[joints[i + 1]])
            assert abs((a - b).length() - length) < 0.02
        assert instance.execute("Backwards Solve") and instance.execute("Forwards Solve")
        assert (h.get_global_transform(bone("tip")).translation - loc[-1]).length() < 0.05
    ue.log("MTRTEST FABRIK PASS")


test()
