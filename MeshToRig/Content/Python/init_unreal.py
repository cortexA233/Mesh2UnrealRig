from pathlib import Path

import unreal

if unreal.ToolMenus.get():
    from mesh_to_rig.editor import install_menu
    from mesh_to_rig.profiles import load_profile

    directory = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_config_dir()))
    for profile in sorted((directory / "MeshToRig").glob("*.json")):
        try:
            load_profile(profile)
        except (OSError, ValueError) as error:
            unreal.log_warning(f"Mesh to Rig: skipping {profile.name}: {error}")
    install_menu()
