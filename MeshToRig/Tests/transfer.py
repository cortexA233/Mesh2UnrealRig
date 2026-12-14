"""Verify native IK assets, real animation copies and axis alignment."""
from uuid import uuid4

import unreal as ue
import mesh_to_rig as mtr
from mesh_to_rig.controls import bone


def animation(source):
    factory = ue.AnimSequenceFactory()
    factory.target_skeleton = source.skeleton
    factory.preview_skeletal_mesh = source
    asset = ue.AssetToolsHelpers.get_asset_tools().create_asset(
        "A_Turn_" + uuid4().hex[:6], "/Game/MTRTests", ue.AnimSequence, factory)
    controller = asset.controller
    controller.open_bracket(ue.Text("Key test pose"), False)
    try:
        controller.set_frame_rate(ue.FrameRate(30, 1), False)
        controller.set_number_of_frames(ue.FrameNumber(8), False)
        h = source.get_editor_property("default_animating_rig").get_hierarchy()
        rest = h.get_local_transform(bone("head"), True)
        assert controller.add_bone_curve("root", False)
        assert controller.set_bone_track_keys("root", [ue.Vector(i, 0, 0) for i in range(9)],
                                              [ue.Quat(0, 0, 0, 1)]*9, [ue.Vector(1, 1, 1)]*9, False)
        assert controller.add_bone_curve("head", False)
        rotations = [rest.rotation * ue.Rotator(yaw=5 * min(i, 8-i)).quaternion() for i in range(9)]
        assert controller.set_bone_track_keys("head", [rest.translation]*9, rotations,
                                             [ue.Vector(1, 1, 1)]*9, False)
    finally:
        controller.close_bracket(False)
    assert ue.EditorAssetLibrary.save_loaded_asset(asset, False)
    return asset


def crouch(source):
    """Bake both planted legs from actual IK including every link's local rotation."""
    from math import sin, pi
    from mesh_to_rig.deformation import control
    factory = ue.AnimSequenceFactory()
    factory.target_skeleton = source.skeleton
    factory.preview_skeletal_mesh = source
    clip = ue.AssetToolsHelpers.get_asset_tools().create_asset(
        "A_Crouch_" + uuid4().hex[:6], "/Game/MTRTests", ue.AnimSequence, factory)
    instance = source.get_editor_property("default_animating_rig").create_control_rig()
    assert instance.execute("Forwards Solve")
    h = instance.get_hierarchy()
    tracks = {str(k.name): [] for k in h.get_bones()}
    for i in range(17):
        pelvis = h.get_global_transform(control("pelvis_ctrl"), True)
        pelvis.translation += ue.Vector(-4, 0, -11) * sin(pi*i/16)
        h.set_global_transform(control("pelvis_ctrl"), pelvis)
        assert instance.execute("Forwards Solve")
        for name in tracks:
            tracks[name].append(h.get_local_transform(bone(name)))
    ctl = clip.controller
    ctl.open_bracket(ue.Text("Plant both feet"), False)
    try:
        ctl.set_frame_rate(ue.FrameRate(30, 1), False)
        ctl.set_number_of_frames(ue.FrameNumber(16), False)
        for name, poses in tracks.items():
            assert ctl.add_bone_curve(name, False)
            assert ctl.set_bone_track_keys(name, [p.translation for p in poses], [p.rotation for p in poses],
                                           [p.scale3d for p in poses], False)
    finally:
        ctl.close_bracket(False)
    assert ue.EditorAssetLibrary.save_loaded_asset(clip, False)
    return clip


def check_crouch(dst, asset):
    instance = dst.get_editor_property("default_animating_rig").create_control_rig()
    assert instance.execute("Forwards Solve")
    h = instance.get_hierarchy()
    error = 0.
    for i in range(17):
        for key in h.get_bones():
            h.set_local_transform(key, ue.AnimationLibrary.get_bone_pose_for_frame(asset, key.name, i, False))
        for name in ("foot_l", "foot_r"):
            foot = bone(name)
            error = max(error, (h.get_global_transform(foot).translation -
                                h.get_global_transform(foot, True).translation).length())
        if i == 8:
            knee = h.get_global_transform(bone("calf_l")).translation
            assert knee.y > 15 and abs(knee.x - 11) < 2, knee
    assert error < .05, error
    return error


def run(results):
    src = ue.load_asset(results["Woman"]["mesh"])
    dst = ue.load_asset(results["Man"]["mesh"])
    clip = animation(src)
    squat = crouch(src)
    result = mtr.retarget(src, dst, [clip, squat])
    baked = {a.get_name(): a for a in result["animations"]}
    asset = baked[clip.get_name()]
    foot_error = check_crouch(dst, baked[squat.get_name()])
    assert asset != clip and asset.get_editor_property("skeleton") == dst.skeleton
    assert clip.get_editor_property("skeleton") == src.skeleton
    ctl = ue.IKRetargeterController.get_controller(result["retargeter"])
    assert str(ctl.get_source_chain("hand_l")) == "hand_l"
    assert str(ctl.get_source_chain("foot_r")) == "foot_r"
    assert ctl.get_num_retarget_ops() >= 2
    angles = [ue.AnimationLibrary.get_bone_pose_for_frame(asset, "head", i, False).rotation.rotator().yaw
              for i in (0, 4, 8)]
    assert max(abs(a-b) for a, b in zip(angles, [0, 20, 0])) < .1, angles
    get = ue.AnimationLibrary.get_bone_pose_for_frame
    root = get(asset, "root", 8, False)
    assert abs(root.rotation.rotator().yaw) < .1 and root.translation.y > 7 and abs(root.translation.x) < .01, root
    base = dst.get_editor_property("default_animating_rig").get_hierarchy().get_local_transform(bone("pelvis"), True)
    assert (get(asset, "pelvis", 0, False).translation - base.translation).length() < .01
    try:
        mtr.retarget(dst, src, [clip])
    except ValueError:
        pass
    else:
        raise AssertionError("Mismatched animation skeleton accepted")
    return dict(planted_error_cm=foot_error, squat=baked[squat.get_name()].get_path_name(),
                chains=result["mapped"], yaw_degrees=angles, root_cm=root.translation.to_tuple(),
                animation=asset.get_path_name(),
                retargeter=result["retargeter"].get_path_name())
