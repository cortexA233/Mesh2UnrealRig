"""Check native rig behavior, then persisted keys on a real Control Rig track."""
from pathlib import Path
import runpy
import unreal as ue
import mesh_to_rig as mtr
from mesh_to_rig.controls import bone
from mesh_to_rig.deformation import control
from mesh_to_rig.motion import seek, sequencer

take = runpy.run_path(str(Path(__file__).with_name("sequence_case.py")))["take"]


def roll(mesh):
    rig = mesh.get_editor_property("default_animating_rig").create_control_rig()
    h = rig.get_hierarchy()
    assert rig.execute("Forwards Solve")
    foot = bone("foot_l")
    key = control("foot_l_roll")
    assert h.contains(key)
    rest = h.get_global_transform(foot)
    right = h.get_global_transform(bone("foot_r"))
    for angle in (20., -15.):
        h.set_control_value(key, h.make_control_value_from_float(angle))
        assert rig.execute("Forwards Solve")
        pose = h.get_global_transform(foot)
        assert pose.translation.z > rest.translation.z + .1, (angle, pose, rest)
        assert abs(pose.rotation.angular_distance(rest.rotation) * 57.29578 - abs(angle)) < .1
        assert (h.get_global_transform(bone("foot_r")).translation - right.translation).length() < .001
    assert rig.execute("Backwards Solve") and rig.execute("Forwards Solve")
    assert (pose.translation - h.get_global_transform(foot).translation).length() < .01


def run(results):
    mesh = ue.load_asset(results["Woman"]["mesh"])
    roll(mesh)
    roll(ue.load_asset(results["Man"]["mesh"]))
    with take(mesh, {"hand_l_ik_ctrl.Location.Z": {0: 0, 2: 8, 4: 0}}) as (seq, proxy, actor):
        rig = proxy.control_rig
        seek(2, rig)
        h = rig.get_hierarchy()
        before = {name: h.get_global_transform(bone(name)) for name in ("upperarm_l", "lowerarm_l", "hand_l")}
        error = 0
        for ik in (False, True):
            mtr.match_limb("hand_l", ik, mesh)
            seek(0, rig)
            seek(2, rig)
            assert abs(h.get_float_from_control_value(h.get_control_value(control("hand_l_ik"))) - int(ik)) < .001
            for n, old in before.items():
                now = h.get_global_transform(bone(n))
                error = max(error, (now.translation - old.translation).length())
                assert now.rotation.angular_distance(old.rotation) < .002, (ik, n, now, old)
            assert error < .01, error
        assert mtr.switch_space("hand_l_ik_ctrl", "world", mesh)
        seek(3, rig)
        assert mtr.switch_space("hand_l_ik_ctrl", "parent", mesh)
    with take(mesh, {"hand_l_ik": {0: 0}, "lowerarm_l_ctrl.Location.Z": {0: 12}}) as (seq, proxy, actor):
        try:
            mtr.match_limb("hand_l", True, mesh)
        except ValueError:
            assert sequencer.get_local_control_rig_float(seq, proxy.control_rig, "hand_l_ik", ue.FrameNumber(0)) == 0
        else:
            raise AssertionError("A changed bone length cannot match two-bone IK")
    with take(mesh, {"root_ctrl.Location.X": {0: 0, 2: 5, 4: 0}}) as (seq, proxy, actor):
        mtr.lock_goal("foot_l", 0, 5, mesh)
        world = [sequencer.get_control_rig_world_transform(seq, proxy.control_rig, "foot_l_ik_ctrl",
                                                          ue.FrameNumber(i)) for i in range(5)]
        drift = max((p.translation - world[0].translation).length() for p in world)
        assert drift < .01, drift
    source = ue.load_asset(results["DeskLamp"]["source"])
    guides = mtr.fit(source, "Custom", "+Y")
    guides.label("tip", "FK", rotation_limits=[[-25, -12, -15], [25, 12, 15]])
    lamp, bp = mtr.generate(source, guides=guides, skin="Rigid")
    instance = bp.create_control_rig()
    assert instance.execute("Forwards Solve")
    h = instance.get_hierarchy()
    key = control("tip_ctrl")
    h.set_control_value(key, h.make_control_value_from_euler_transform(ue.EulerTransform(rotation=ue.Rotator(roll=60))))
    assert instance.execute("Forwards Solve")
    angle = h.get_global_transform(bone("tip")).rotation.rotator().roll
    assert abs(angle - 25.) < .001, angle
    return dict(roll_bipeds=2, switch_max_cm=error, locked_goal_max_cm=drift, limited_roll_deg=angle)
