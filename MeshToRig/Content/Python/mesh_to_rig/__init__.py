"""Mesh to Rig. Public editor Python entry points: fit, generate, register_profile."""

import json
import re
import unreal as ue

from .binding import add_bones, bind_weights, limb_frames, read_mesh, seed_skeleton
from .controls import RigBuilder
from .deformation import audit_deformation
from .stress import stress_test, store_setup
from .motion import audit_sequence, jump_to_issue
from .weight_edit import SkinEdits, LOCKS
from .discovery import fit_extensions, fit_smart, recommend
from .workflow import batch_generate, build_lods, compatibility, rebuild
from .transfer import retarget, transfer_plan
from .posing import lock_goal, match_limb, switch_space
from .guides import Guides, Surface, bounds, midpoint
from .profiles import PROFILES, register_profile


def fit(source, profile="Biped", facing="+X", segments=8):
    """Fit editable joint positions, without creating or saving any assets."""
    _, points, triangles = read_mesh(source)
    return _fit(points, triangles, profile, facing, segments)


def _fit(points, triangles, profile, facing, segments):
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile {profile}. Choose from {list(PROFILES)}.")
    if profile in ("Biped", "Quadruped", "Hexapod", "Spider", "Vehicle") and facing.endswith("Z"):
        raise ValueError("Choose ±X or ±Y for a standing character. Z is up.")
    surface = Surface(points, triangles, facing)
    guides = PROFILES[profile](surface, segments)
    return surface.to_mesh(guides)


def generate(source, profile="Biped", facing="+X", segments=8, skin="Auto", guides=None,
             output="/Game/AutoRigs", *, edits=None, lod_count=1):
    """Build new assets. Optional guides use source-mesh coordinates in centimeters."""
    if skin not in {"Auto", "Smooth", "Rigid"}:
        raise ValueError("Choose Auto, Smooth or Rigid skinning.")
    if not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)*", output):
        raise ValueError("Use a /Game folder with letters, digits and underscores.")
    dynamic, points, triangles = read_mesh(source)
    if guides is None:
        guides = _fit(points, triangles, profile, facing, segments)
    guides.validate()
    rotations, poles = limb_frames(guides)
    low, high = bounds(points)
    span = max(b - a for a, b in zip(low, high))
    ground = (*midpoint(low, high)[:2], low[2])
    name = source.get_name().removeprefix("SM_") or "Mesh"
    base = f"{output}/{name}"
    folder = base
    version = 1
    library = ue.EditorAssetLibrary
    while library.does_directory_exist(folder):
        version += 1
        folder = f"{base}_{version:02d}"

    tools = ue.AssetToolsHelpers.get_asset_tools()
    paths = [f"{folder}/{prefix}_{name}" for prefix in ("SKEL", "SK", "CR")]
    if any(library.does_asset_exist(path) for path in paths):
        raise RuntimeError(f"Output already in use: {folder}")
    try:
        skeleton = tools.create_asset("SKEL_" + name, folder, ue.Skeleton, None)
        if not skeleton:
            raise RuntimeError("Could not create the skeleton.")
        mesh = seed_skeleton(dynamic, source, skeleton, paths[1])
        add_bones(mesh, guides, rotations)
        if edits and (edits.source != source or edits.guides != guides):
            raise ValueError("Edited weights require matching mesh and guides.")
        plan = bind_weights(mesh, guides, skin, edits)
        if edits:
            library.set_metadata_tag(mesh, LOCKS, json.dumps(sorted(edits.locked)))
        rig = RigBuilder(mesh, paths[2], span).build(guides, poles, ground, plan)
        mesh.set_editor_property("default_animating_rig", rig)
        store_setup(mesh, source, guides, skin, output)
        build_lods(mesh, lod_count)
        for item in (skeleton, mesh, rig):
            if not library.save_loaded_asset(item, False):
                raise RuntimeError(f"Could not save {item.get_path_name()}")
    except Exception:
        # These paths were reserved in an empty output directory by this editor task.
        partial = [library.load_asset(path) for path in paths if library.does_asset_exist(path)]
        if partial:
            library.delete_loaded_assets(partial)
        raise
    ue.log(f"Mesh to Rig: {source.get_name()} → {folder} ({len(guides.positions)+1} bones)")
    return mesh, rig
