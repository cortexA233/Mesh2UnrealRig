# Mesh2UnrealRig

**English** · [简体中文](README.zh-CN.md) · [Download the plugin for UE 5.8](https://github.com/cortexA233/Mesh2UnrealRig/raw/refs/heads/main/dist/MeshToRig-2.0-UE5.8.zip) · [User guide](MeshToRig/README.md)

Turn a Static Mesh into an editable **Skeleton, Skeletal Mesh and Control Rig** in Unreal Editor. Check the joint placement, inspect skin weights and try the rig in Sequencer. Fitting and skinning run locally.

[![Iron the robot and a low-poly fox progress from static meshes through joint guides and weight maps to keyed motion in Unreal Editor. Open the English walkthrough.](media/preview.gif)](https://raw.githubusercontent.com/cortexA233/Mesh2UnrealRig/main/media/Iron-and-Fox.mp4)

**[Watch or download the English walkthrough](https://raw.githubusercontent.com/cortexA233/Mesh2UnrealRig/main/media/Iron-and-Fox.mp4)** · 2 min 33 s · 1080p · [English subtitles](media/Iron-and-Fox.en.srt) · [中文字幕](media/Iron-and-Fox.zh-CN.srt)

## Try it in a blank project

1. Close Unreal Editor. Extract the [2.0 ZIP](https://github.com/cortexA233/Mesh2UnrealRig/raw/refs/heads/main/dist/MeshToRig-2.0-UE5.8.zip) into your project's `Plugins` folder. If you cloned this repository, copy just the `MeshToRig` folder. Check for `YourProject/Plugins/MeshToRig/MeshToRig.uplugin`.
2. Open **Edit → Plugins**, enable **Mesh to Rig** and restart. The editor shows **Mesh to Rig** on the toolbar and under **Tools**. The plugin follows the editor language at startup.
3. Choose **Mesh to Rig → Create Sample Meshes**. Select `SM_Hound` under `/Game/MeshToRigSamples`. Choose **Quadruped**, **+X**, **Rigid**, and **Review Joint Guides**.
4. Select a guide sphere and press **W** to move it. Use **Show / Hide Weights** to check how the surrounding mesh follows the joint. Choose **Build from Guides** when ready, or **Clear Guides** before changing levels.
5. Add the generated `SK_Hound` to a Level Sequence. Use its default `CR_Hound` rig, move a foot target and set a key. New builds go into numbered folders so you can compare results.

The plugin includes four procedurally generated samples. The two film models are shown in the video only. No model download is needed for the steps above.

## Follow the recording

| Start | Model and task | Settings used in this take |
| --- | --- | --- |
| 00:13 | Import Iron as one static FBX mesh | Biped · +Y · Auto |
| 00:28 | Inspect shoulders, elbows, knees and weights | Review Joint Guides · Joint Axes and IK Pole |
| 00:50 | Generate Iron's assets and open the graph | 19 guides · 20 bones with root |
| 01:04 | Key the hand wave and crouch | Two arm and two leg IK targets |
| 01:23 | Import a static copy of the fox | Quadruped · +Y · Smooth |
| 01:40 | Check the legs and four tail joints | Compare front and hind leg weights |
| 02:00 | Build the fox and animate one paw | 21 guides · 22 bones with root · four leg IK targets |
| 02:24 | Play the two rigs together | Separate Control Rig tracks |

Choose the axis that points forward in **your imported mesh**. Both recordings use +Y. The built-in Hound faces +X. For GLB input, remove prior skinning and animation from a copy before import. Keep Z up for standing characters.

The video is screen capture from UE 5.8.3. Unreal Python drives the editor and plugin operations. Camera moves, test keyframes, English narration, overlays and cuts were prepared for this walkthrough. The plugin generates the rig. The wave, crouch and paw lift are keyed examples. [Recording details, model credits and verification](docs/walkthrough.md)

## What you can build

| Task | Tools |
| --- | --- |
| Fit a mesh | Biped, Quadruped, Hexapod, Spider, Vehicle, Chain and Custom profiles, plus **Suggest and Review** |
| Refine the bind | Editable branches, component assignments, weight maps, vertex locks, mirroring and twist helpers |
| Animate | Native FK, two-bone IK, multi-link FABRIK, foot roll, space switching and IK/FK matching |
| Check a take | Inspect Binding, frame-by-frame Sequencer scans and navigation to flagged frames |
| Iterate | Batch generation, rebuilds on copies, generated LODs, IK Rig and animation retargeting |

## Environment and limits

Tested on Windows with UE 5.8.3. The fitter reads editable LOD 0 geometry. Check unusual poses and proportions before building. Geometry checks estimate linear skinning at the tested poses. Review cloth, props and ground contact in the actual shot. Keep the original mesh and default rig for inspection and rebuilds.

## Automate and test

In Unreal Editor's Python console, after importing a static fox at the example path, run the following in Python mode.

```python
import unreal
import mesh_to_rig as mtr

source = unreal.load_asset("/Game/Inputs/Fox/SM_Fox")
guides = mtr.fit(source, profile="Quadruped", facing="+Y")
mesh, rig = mtr.generate(source, guides=guides, skin="Smooth")
report = mtr.audit_deformation(mesh, rig, guides)
print(report["status"], report["warnings"])
```

Run [Tests/acceptance.py](MeshToRig/Tests/acceptance.py) with **Execute Python Script** in a disposable Unreal project. The suite creates assets and saved profiles. Look for `MTRTEST ACCEPTANCE PASS` in the Output Log. To build the install ZIP locally, run `python tools/package.py` from the repository root with Python 3.10 or later.

[Full guide](MeshToRig/README.md) · [Recorded results](docs/walkthrough-checks.json) · [Package SHA-256](dist/MeshToRig-2.0-UE5.8.sha256)
