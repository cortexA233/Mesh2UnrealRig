"""Native IK Rig assets, shared named chains and non-overwriting animation copies."""
from uuid import uuid4

import unreal as ue

from .stress import read_setup
from .guides import orient
from .controls import bone


def chains(guides):
    pelvis = next((n for n in ("pelvis", "thorax", "chassis") if n in guides.parents), "root")
    taken = {n for limb in guides.limbs for n in limb.joints}
    paths = {limb.end: (limb.start, limb.end) for limb in guides.limbs}
    for name in guides.parents:
        if name != pelvis and name not in taken:
            paths[name] = (name, name)
    return pelvis, paths


def transfer_plan(source, target):
    if source == target:
        raise ValueError("Choose two different Skeletal Mesh assets.")
    src = read_setup(source)[1]
    dst = read_setup(target)[1]
    root_a, a = chains(src)
    root_b, b = chains(dst)
    common = sorted(set(a) & set(b))
    if root_a != root_b or not common:
        raise ValueError("No compatible retarget root and named chains.")
    return dict(mapped=common, source_only=sorted(a.keys()-b.keys()), target_only=sorted(b.keys()-a.keys()),
                changed_parent=sorted(n for n in src.parents.keys() & dst.parents.keys()
                                      if src.parents[n] != dst.parents[n]), different_axes=src.axes != dst.axes)


def create_ik(mesh, folder, name):
    root, spec = chains(read_setup(mesh)[1])
    rig = ue.AssetToolsHelpers.get_asset_tools().create_asset(
        name, folder, ue.IKRigDefinition, ue.IKRigDefinitionFactory())
    if not rig:
        raise RuntimeError("Unable to create IK Rig")
    ctl = ue.IKRigController.get_controller(rig)
    if not ctl.set_skeletal_mesh(mesh) or not ctl.set_retarget_root(root):
        raise RuntimeError(f"Cannot initialize IK Rig for {mesh.get_name()}")
    for label, (first, last) in spec.items():
        added = ctl.add_retarget_chain(label, first, last, "None")
        if str(added) != label or str(ctl.get_retarget_chain_end_bone(added)) != last:
            raise RuntimeError(f"Invalid IK chain {label}")
    return rig


def align_motion(clip, target, offset):
    """Conjugate each local animation delta by the facing change in its parent rest frame."""
    hierarchy = target.get_editor_property("default_animating_rig").get_hierarchy()
    controller = clip.controller
    api = ue.AnimationLibrary
    count = clip.data_model_interface.get_number_of_keys()
    tracks = set(map(str, api.get_animation_track_names(clip)))

    def inverse(q):
        return ue.Quat(-q.x, -q.y, -q.z, q.w)

    controller.open_bracket(ue.Text("Align copied motion to target facing"), False)
    try:
        for key in hierarchy.get_bones():
            name = str(key.name)
            if name not in tracks:
                continue
            rest = hierarchy.get_local_transform(key, True)
            parent = hierarchy.get_global_transform(key, True).rotation * inverse(rest.rotation)
            # A global yaw is not the same local rotation on a bent knee or an arm.
            basis = inverse(parent) * offset * parent
            post = inverse(rest.rotation) * inverse(basis) * rest.rotation
            poses = [api.get_bone_pose_for_frame(clip, name, i, False) for i in range(count)]
            positions = [rest.translation + basis.rotate_vector(p.translation - rest.translation) for p in poses]
            rotations = [basis * p.rotation * post for p in poses]
            if not controller.set_bone_track_keys(name, positions, rotations, [p.scale3d for p in poses], False):
                raise RuntimeError(f"Could not reorient {name} in {clip.get_name()}")
    finally:
        controller.close_bracket(False)


def retarget(source, target, animations=()):
    """Return editable IK assets and optional AnimSequence copies. Never replace source files."""
    plan = transfer_plan(source, target)
    animations = list(animations)
    if animations and plan["changed_parent"]:
        raise ValueError("Review reparented joints in an IK Retargeter before baking clips.")
    if (len(set(animations)) != len(animations)
            or any(not isinstance(a, ue.AnimSequence) or a.get_editor_property("skeleton") != source.skeleton
                   for a in animations)):
        raise ValueError("Select unique AnimSequence assets that use the source skeleton.")
    offset = None
    if plan["different_axes"]:
        def direction(asset):
            return ue.Vector(*orient((1, 0, 0), read_setup(asset)[1].axes))
        a, b = direction(source), direction(target)
        if a.z or b.z:
            raise ValueError("Align chain axes before retargeting across horizontal and vertical frames.")
        offset = ue.Rotator(yaw=b.rotator().yaw - a.rotator().yaw).quaternion()
    folder = "/Game/MeshToRigTransfers/RT_" + uuid4().hex[:12]
    lib = ue.EditorAssetLibrary
    if lib.does_directory_exist(folder):
        raise RuntimeError("Retarget output already exists")
    try:
        return _build(source, target, animations, plan, offset, folder)
    except Exception:
        # Only remove assets created under this run's unique folder.
        if lib.does_directory_exist(folder):
            created = [lib.load_asset(p) for p in lib.list_assets(folder, recursive=True)
                       if str(p).startswith(folder + "/")]
            if created:
                lib.delete_loaded_assets([a for a in created if a])
        raise


def _build(source, target, animations, plan, offset, folder):
    lib = ue.EditorAssetLibrary
    src = create_ik(source, folder, "IK_Source")
    dst = create_ik(target, folder, "IK_Target")
    rt = ue.AssetToolsHelpers.get_asset_tools().create_asset(
        "RTG_" + target.get_name(), folder, ue.IKRetargeter, ue.IKRetargetFactory())
    if not rt:
        raise RuntimeError("Unable to create IK Retargeter")
    ctl = ue.IKRetargeterController.get_controller(rt)
    side = ue.RetargetSourceOrTarget
    ctl.set_ik_rig(side.SOURCE, src)
    ctl.set_ik_rig(side.TARGET, dst)
    ctl.add_default_ops()
    ctl.auto_map_chains(ue.AutoMapChainType.EXACT, True)
    for name in plan["mapped"]:
        if str(ctl.get_source_chain(name)) != name:
            raise RuntimeError(f"Missing IK mapping for {name}")
    for index in range(ctl.get_num_retarget_ops()):
        op = ctl.get_op_controller(index)
        if isinstance(op, ue.IKRetargetPelvisMotionController):
            settings = op.get_settings()
            settings.blend_to_absolute_offset = ue.Vector(1, 1, 0)
            op.set_settings(settings)
    for asset in (src, dst, rt):
        if not lib.save_loaded_asset(asset, False):
            raise RuntimeError(f"Could not save {asset.get_path_name()}")
    copies = []
    if animations:
        inputs = ue.IKRetargetBatchOperationInputs(
            assets_to_retarget=[ue.AssetRegistryHelpers.create_asset_data(a) for a in animations],
            source_mesh=source, target_mesh=target, ik_retarget_asset=rt,
            target_path=folder + "/Animations", include_referenced_assets=False, overwrite_existing_files=False)
        copies = [entry.get_asset() for entry in ue.IKRetargetBatchOperation.run_batch_retarget(inputs)]
        if len(copies) != len(animations) or any(not isinstance(a, ue.AnimSequence)
                or a.get_editor_property("skeleton") != target.skeleton for a in copies):
            raise RuntimeError(f"Retarget incomplete. Inspect {folder}")
        for clip in copies:
            if offset:
                align_motion(clip, target, offset)
            if not lib.save_loaded_asset(clip, False):
                raise RuntimeError(f"Could not save {clip.get_path_name()}")
    return dict(**plan, source_ik=src, target_ik=dst, retargeter=rt, animations=copies)
