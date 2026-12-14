"""Static mesh -> root-only skeletal copy -> fitted skeleton and vertex weights."""

import unreal as ue

from .skinning import SkinPlan
from .topology import Topology


def read_mesh(asset):
    if not isinstance(asset, ue.StaticMesh):
        raise ValueError("Choose one Static Mesh in the Content Browser.")
    mesh, status = ue.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(
        asset, ue.DynamicMesh(), ue.GeometryScriptCopyMeshFromAssetOptions(),
        ue.GeometryScriptMeshReadLOD(), False)
    if status != ue.GeometryScriptOutcomePins.SUCCESS:
        raise ValueError("Could not read LOD 0. The asset needs editable source geometry.")
    query = ue.GeometryScript_MeshQueries
    vertices = [query.get_vertex_position(mesh, i)[0] for i in range(query.get_vertex_count(mesh))]
    triangles = [query.get_triangle_indices(mesh, i)[0] for i in range(mesh.get_triangle_count())]
    points = [(v.x, v.y, v.z) for v in vertices]
    indices = [(t.x, t.y, t.z) for t in triangles]
    return mesh, points, indices


def seed_skeleton(dynamic, source, skeleton, mesh_path):
    # Copy only the stock identity root. Filter BEFORE attaching any weights:
    # UE 5.8's OnlyBoundAndParents traversal cannot walk the parent of a weighted root.
    weights = ue.GeometryScript_BoneWeights
    template = ue.load_asset("/ControlRig/Modules/Meshes/SK_Root_Template")
    if not template:
        raise RuntimeError("Enable the engine Control Rig plugin and its content.")
    if weights.mesh_has_bone_weights(dynamic)[1]:
        raise ValueError("The input must be a Static Mesh without existing skin weights.")
    weights.copy_bones_from_skeleton(template, dynamic)
    subset = ue.GeometryScriptCopyBonesFromMeshOptions(False, ue.BonesToCopyFromSource.ONLY_BOUND_AND_PARENTS)
    weights.copy_bones_from_skeleton(template, dynamic, subset)
    names = [str(info.name) for info in weights.get_all_bones_info(dynamic)[1]]
    if names != ["root"]:
        raise RuntimeError(f"Unexpected base skeleton: {names}")
    weights.mesh_create_bone_weights(dynamic)
    weights.set_all_vertex_bone_weights(dynamic, [ue.GeometryScriptBoneWeight(0, 1.0)])
    options = ue.GeometryScriptCreateNewSkeletalMeshAssetOptions()
    options.use_mesh_bone_proportions = True
    options.enable_recompute_tangents = True
    slots = {}
    used = set()
    for index, slot in enumerate(source.get_editor_property("static_materials")):
        name = str(slot.material_slot_name)
        if name == "None" or name.lower() in used:
            name = f"Slot_{index}"
        while name.lower() in used:
            name += "_"
        used.add(name.lower())
        slots[name] = slot.material_interface
    options.materials = slots
    result, status = ue.GeometryScript_NewAssetUtils.create_new_skeletal_mesh_asset_from_mesh(
        dynamic, skeleton, mesh_path, options)
    if status != ue.GeometryScriptOutcomePins.SUCCESS or not result:
        raise RuntimeError("Could not create a skeletal mesh from LOD 0.")
    return result


def limb_frames(guides):
    """Orient local X along each link and local Z toward the bend plane."""
    rotations = {}
    poles = {}
    for limb in guides.limbs:
        if len(limb.joints) > 3:
            for start, end in zip(limb.joints, limb.joints[1:]):
                delta = ue.Vector(*guides.positions[end]) - ue.Vector(*guides.positions[start])
                rotations[start] = ue.MathLibrary.make_rot_from_x(delta)
            continue
        a, b, c = [ue.Vector(*guides.positions[k]) for k in (limb.start, limb.bend, limb.end)]
        axis = (c - a).normal()
        projection = a + axis * (b - a).dot(axis)
        normal = b - projection
        reach = (b - a).length() + (c - b).length()
        straight = normal.length() < reach * 0.001
        if straight:
            # A straight chain has no intrinsic bend plane.
            normal = ue.Vector(*limb.pole)
            normal = normal - axis * normal.dot(axis)
            if normal.length() < 0.0001:
                raise ValueError(f"Pole parallel to {limb.start}. Adjust its direction or bend guide.")
            b = projection
            guides.positions[limb.bend] = (b.x, b.y, b.z)
        normal = normal.normal()
        poles[limb.end] = b + normal * (reach * 0.55)
        # Basic IK projects the bend relative to the midpoint onto each
        # link's normal plane. A projection behind the root reverses the
        # upper secondary axis if the pole direction is reused for both.
        secondary = normal if straight else (b - a).normal() - (c - b).normal()
        rotations[limb.start] = ue.MathLibrary.make_rot_from_xz(b - a, secondary)
        rotations[limb.bend] = ue.MathLibrary.make_rot_from_xz(c - b, secondary)
    return rotations, poles


def add_bones(mesh, guides, rotations):
    modifier = ue.SkeletonModifier()
    if not modifier.set_skeletal_mesh(mesh):
        raise RuntimeError("Could not open the new skeleton for editing.")
    transforms = {"root": ue.Transform()}
    for name, position in guides.positions.items():
        parent = guides.parents[name]
        rest = ue.Transform(location=position, rotation=rotations.get(name, ue.Rotator()))
        transforms[name] = rest
        if not modifier.add_bone(name, parent, rest.make_relative(transforms[parent])):
            raise RuntimeError(f"Could not add bone {name}.")
    for name, spec in guides.modules.items():
        if spec.get("twist"):
            parent = guides.parents[name]
            rest = transforms[name].make_relative(transforms[parent])
            if not modifier.add_bone("twist_" + name, parent, rest):
                raise RuntimeError(f"Could not add twist helper for {name}")
    if not modifier.commit_skeleton_to_skeletal_mesh():
        raise RuntimeError("Could not apply the fitted skeleton.")


def skin_geometry(mesh, count):
    # The skeletal mesh's final vertex order can differ from the source.
    dynamic, status = ue.GeometryScript_AssetUtils.copy_mesh_from_skeletal_mesh(
        mesh, ue.DynamicMesh(), ue.GeometryScriptCopyMeshFromAssetOptions(), ue.GeometryScriptMeshReadLOD())
    query = ue.GeometryScript_MeshQueries
    if status != ue.GeometryScriptOutcomePins.SUCCESS or count != query.get_vertex_count(dynamic):
        raise RuntimeError("Vertex IDs differ between the source geometry and the weight buffer.")
    points = [query.get_vertex_position(dynamic, i)[0].to_tuple() for i in range(count)]
    faces = [query.get_triangle_indices(dynamic, i)[0].to_tuple() for i in range(dynamic.get_triangle_count())]
    return points, faces


def bind_weights(mesh, guides, mode, edits=None):
    skin = ue.SkinWeightModifier()
    if not skin.set_skeletal_mesh(mesh):
        raise RuntimeError("Could not access the skeletal mesh weights.")
    count = skin.get_num_vertices()
    plan = SkinPlan(Topology(*skin_geometry(mesh, count)), guides, mode)
    from .weight_edit import twist_weights
    rows = edits.apply(plan) if edits else twist_weights(plan.solve(), guides)
    for index, influences in enumerate(rows):
        if not skin.set_vertex_weights(index, influences, True):
            raise RuntimeError(f"Could not bind vertex {index}.")
    if not skin.commit_weights_to_skeletal_mesh():
        raise RuntimeError("Failed to save normalized skin weights.")
    ue.log(f"Mesh to Rig: {count} vertices, {plan.rigid_count} rigid parts.")
    return plan
