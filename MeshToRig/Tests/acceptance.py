"""Run once in a disposable UE project. Creates assets and project-local JSON profiles."""
from pathlib import Path
import runpy

import unreal as ue
import mesh_to_rig as rig


def run():
    here = Path(__file__).resolve().parent
    ue.log("MTRTEST ENGINE " + ue.SystemLibrary.get_engine_version())
    for script in ("templates.py", "guide_editor.py", "skin_rules.py", "surface_rules.py",
                   "rig_modules.py", "fabrik.py", "deformation.py", "shape_checks.py", "viewport.py"):
        runpy.run_path(str(here / script))
    # Optional regression for the IronRig demo project. Never edit its original Static Mesh.
    if ue.EditorAssetLibrary.does_asset_exist("/Game/Iron/SM_Iron"):
        source = ue.load_asset("/Game/Iron/SM_Iron")
        guides = rig.fit(source, "Biped")
        assert len(guides.limbs) == 4
        mesh, blueprint = rig.generate(source, guides=guides, skin="Auto", output="/Game/TestModules")
        assert mesh.get_editor_property("default_animating_rig") == blueprint
        assert blueprint.create_control_rig().execute("Forwards Solve")
        ue.log(f"MTRTEST BIPED PASS {len(guides.positions) + 1} bones")
    ue.log("MTRTEST ACCEPTANCE PASS")


run()
