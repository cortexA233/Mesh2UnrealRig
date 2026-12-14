# Mesh to Rig 2.0

[简体中文](README.zh-CN.md)

Mesh to Rig is an Unreal Engine 5.8 editor plugin. It fits joints to an unrigged Static Mesh at LOD 0, calculates skin weights and creates a Skeleton, a Skeletal Mesh and an editable Control Rig Blueprint. It runs locally using the engine's built-in Geometry Script, Skeletal Mesh Editing Tools, Control Rig and Python plugins.

## 2.0 · Production workflow

1. **Open Mesh to Rig Panel** opens a dockable tab with the same actions as the menu. Select the input assets in the Content Browser. Use **Suggest and Review** for a first fit. Keep the entire plugin folder, including the editor widget asset.
2. **Batch Selected Meshes** analyzes each Static Mesh independently. Ambiguous suggestions stay pending by default. Choose 1–8 LODs including the original. Extra LODs use UE skeletal reduction, not imported custom LODs. The report in `Saved/MeshToRig/batch_*.json` lists outputs and failures. An error on one mesh does not stop the others.
3. **Rebuild on Copy** reads the selected generated SK. Use its saved setup, or open **Inspect Binding → Return to Guides**, move the guides, then rebuild. Choose all previous weights, only locked vertices, or a fresh solve. Reusing weights requires identical vertex and triangle order. Removing a bone, reparenting a joint or changing the facing requires fresh weights. A new folder contains the new skeleton, mesh and default rig. Source assets, hand-edited rig graphs and existing Sequencer bindings stay on the old version.
4. **Retarget Animations** takes two generated meshes. Check the source and target fields. With no clips it creates editable IK Rigs and an IK Retargeter. Add source AnimSequences to bake copies under `/Game/MeshToRigTransfers`. Exact chain names are mapped. Review unmatched chains, root motion, twist helpers and contacts. For different horizontal facing axes, the plugin reorients the baked motion in each joint’s parent frame. Inspect the generated copies. The native retarget preview alone does not include this extra adjustment. Vertical-to-horizontal conversion and automatic replacement of existing sequence tracks are outside this workflow.

```python
import mesh_to_rig as mtr
batch = mtr.batch_generate(static_meshes, lod_count=2)
edits = mtr.SkinEdits(old_mesh)
changes = mtr.compatibility(old_mesh, edits.guides)
new_mesh = mtr.rebuild(old_mesh, edits.guides, preserve="locked")["mesh"]
plan = mtr.transfer_plan(old_mesh, new_mesh)
copies = mtr.retarget(old_mesh, new_mesh, animations)["animations"]
```

Install into the project's `Plugins` folder with the editor closed. Remove the previous **plugin folder only** from the search path before installing. Keep existing project content. Setups from 1.3 onward remain readable. Older rigs require a fresh fit from their original Static Mesh.

## 1.5.1 · Release checks

The standalone installation includes `Tests/acceptance.py` and four procedurally generated samples. The separate 14-model release suite and its external models are not required for installation.

## 1.6 · Inspect a Level Sequence

Pause a top-level Level Sequence with a bound default rig. Select the generated SK mesh if necessary. **Scan Sequencer Motion** reads every display frame in the playback range, restores the playhead and writes `Saved/MeshToRig/*_motion.json`. **Next Problem Frame** highlights a sample point per issue for five seconds. Rescan after edits. Local rotation jumps over 100° and horizontal ankle drift near resting height are review hints. The floor is flat. Geometry uses linear skin estimates without cloth, props or scene collision. For known contacts use `mtr.audit_sequence(mesh, start=0, end=60, planted={'foot_l': [(0, 12)]}, slide_cm=0.5)`. Range ends are exclusive.

## 1.7 · Key limb poses

In a paused sequence select a limb control and use **Match to IK/FK**. The destination must reproduce the pose within 0.01 cm and 0.002 radians. A mismatch (e.g. twist or reach) is rejected before keying. **Switch to World** and **Return to Parent** use native space keys. **Pin IK Goal to Playback End** keys every frame from the cursor. This locks the control. Disable foot clearance and roll for exact contact and check reach. These commands edit the sequence. Undo with Ctrl+Z. Python accepts an exclusive end in `mtr.lock_goal('foot_l', 10, 30, mesh)`.

On newly generated smooth bipeds with ball joints, key `foot_l_roll` and `foot_r_roll` on the root. Positive values pivot about the ball, negatives about the estimated heel. Edit Guide → Limit FK rotation sets local XYZ limits in degrees around rest. IK uses its own solver.

## 1.8 · Edit final weights on a copy

Select a generated SK and use **Edit Weights on Copy**. Enter final vertex IDs from the motion or stress report, optionally expanding the selection by radius in mesh cm. Set an influence, smooth one ring, mirror to the other side, or lock/unlock vertices. Mirroring swaps `_l` and `_r` within 0.1% of the bounds diagonal. Each operation builds new assets. Keep working on the new mesh. Locks persist there. Topology and vertex order must match. Python can group edits using `edit = mtr.SkinEdits(mesh)`, `edit.paint([42], 'hand_l', .7)`, `edit.lock([42])`, `edit.build()`.

**Twist / volume helper** creates a sibling bone at a joint. It follows half the relative rotation, including bend. Shared parent/child influence moves to the helper. Use on smooth joints, then verify motion. This changes the skeleton and does not create corrective morph targets.

## 1.9 · Review a suggested fit

Select a Static Mesh and choose **Suggest and Review**. Inspect the proposed facing and guides before building. Symmetry, ground contacts and mesh sections drive the suggestion. Symmetric vehicles, nonstanding poses and intersecting branches can be ambiguous. `mtr.recommend(source)` returns the proposal and `mtr.fit_smart(source)` returns editable guides. Existing profiles keep their earlier layouts. The new path can split visible digit groups, trace a raised curled tail or curved vertical chain and find pivots on segmented lamps and fans. It cannot infer separate fingers from a fused mitten. `mtr.fit_extensions(source, guides, 'hand_l', '-Y', -68.)` adds FK branches beyond a mesh-space cut. Adjust parent, signed axis and cut in cm to the model.

## Install and run

1. Copy the entire `MeshToRig` directory into your project's `Plugins` folder. Enable **Mesh to Rig** under **Edit → Plugins** and restart the editor.
2. Select a Static Mesh in the Content Browser. Open the **Mesh to Rig** dropdown beside Play and choose a profile. You can also right-click a Static Mesh or use **Tools → Mesh to Rig**.
3. Check **Static Mesh**, **Forward / Chain Axis**, **Skinning Mode** and **Output Folder**. For a standing character, use Z up and choose the local axis that points forward. For a chain, choose the direction from base to tip and set **Joint Count**.
4. Click **OK** to build the assets and open the Control Rig. To adjust the fit first, turn on **Review Joint Guides** before clicking **OK**. Select a guide sphere in the viewport or Outliner and press **W** to move it. Reduce grid snapping for finer adjustments.
5. Choose **Mesh to Rig → Build from Guides** to use the adjusted positions. **Clear Guides** discards the preview and restores the camera. The preview uses temporary actors and may mark the current level as modified. Finish or clear the preview before switching levels.

The plugin reads the editor language at startup. Its labels, tooltips and guide prompts use English by default and Chinese in a Chinese-language editor. Restart UE after changing the editor language. Profile identifiers and control names stay consistent across languages.

## Adjust clearance in Sequencer

Regenerate from the original Static Mesh to add the new controls. Existing rigs keep their original behavior. Select **root_ctrl** and look for the following animation channels on compatible rigs. Both default to 1. Set the value to 0 for exact input placement, or key an intermediate value to blend the effect.

- **foot_clearance** applies to smooth or Auto bipeds with two separate two-bone legs and standard landmarks. When a raised IK goal approaches the other IK goal, the rig adds a forward offset based on lower-leg width and depth. The planted foot stays in place. The offset is in root space and does not move the input control. Disable it for precise contact with a prop or while matching an existing foot track.
- **head_clearance** applies to a rigid head shell attached directly to the thorax of a segmented multi-legged model. Turning the head adds a short forward slide in thorax space. It preserves the requested rotation. The slide is bounded by 8.5% of the largest rigid head part's width.

These are native RigVM operations. They use rest geometry and control positions and do not query scene collisions. Check unusually large angles, backward steps and different proportions in motion. Backwards Solve bakes the resulting pose to FK and resets clearance channels to zero to avoid applying the offsets twice.

**Inspect Binding** lists adjustments separately from geometry warnings. The stress JSON reports raw IK control distance (`target_error_cm`), the applied offset (`clearance_cm`) and the remaining error against the resolved target (`solver_error_cm`). A pose with a deliberate offset can have a large raw distance. A missed resolved target still triggers a warning. A report with adjustments and no warnings has status `adjusted`.

## Inspect weights, axes and difficult poses

- During guide review, select one guide in the Outliner and choose **Show / Hide Weights**. Select another guide to update the heat map. Dark means zero influence, blue through yellow indicates intermediate values and red means one. The Outliner shows the peak weight. **Joint Axes and IK Pole** displays local X, Y and Z in red, green and blue, plus the two-bone pole direction.
- After a build, select the generated **Skeletal Mesh** in the Content Browser and choose **Mesh to Rig → Inspect Binding**. This runs additional poses on transient native rig instances and opens the result in the viewport. Use **Next Pose** and **Previous Pose** to cycle through them, starting with flagged poses. Red indicates unexpected motion, gold stretch or compression, orange collapse and purple new crossings. Look for the Pose actor in the Outliner. See the Output Log and `Saved/MeshToRig/*_stress.json` for sample vertices, part keys, influences and adjustment suggestions.
- Choose **Return to Guides**, select a guide and enable the heat map to see the final stored weights. Editing a guide invalidates the previous inspection. Reopen the heat map to preview new weights. **Build from Guides** writes new assets. **Clear Guides** closes the review. Avoid saving or changing levels with a review open.

Inspect Binding reads the saved setup from meshes generated with 1.3 or later. Keep the original Static Mesh and default Control Rig available. The new checks can flag old weights. To apply the new fit and weights, generate again from the Static Mesh. Existing assets stay unchanged. For older builds call `mtr.stress_test(mesh, rig, guides)` with the original guides. Pass `save=False` to skip writing the report.

With the standard biped hierarchy, the solver preserves a shoulder transition while separating the arms from the trunk and the skull from the chest. Hand probes now check the central trunk and opposite arm. Standing leg probes also check the opposite lower leg and the upper body. Keep the standard landmark names and use the correct facing axis. Explicit region and part assignments take priority over these automatic boundaries.

The Inspector samples IK lifts, crouches, head turns, wheel roll with steering, or 25-degree FK rotations as applicable. Edge ratios above 1.8 or below 0.45 and triangle areas below 25% of rest are flagged. The intersection test looks for nonadjacent triangle interiors crossing, excluding tangent, coplanar and existing intersections. Changed triangle pairs on already intersecting separate parts are counted separately. A capped search reports incomplete coverage. Always check clearance and playback for the intended motion.

## Animate the result

By default, the assets appear under `/Game/AutoRigs/<name>/`. Each subsequent run creates a numbered folder. Drag `SK_<name>` into your level, add it to Sequencer and use its default rig, `CR_<name>`.

Select `root_ctrl` to access each limb's `<end_joint>_ik` channel. Set it to 1 for IK or 0 for FK. Boxes are IK targets. Diamonds set the bend direction. Backwards Solve writes the pose to FK controls. Use **Match to IK/FK** or align the poses before editing the channel directly.

## Choose a profile

Use **Mesh to Rig → Create Sample Meshes** to create four original, unrigged models in `/Game/MeshToRigSamples`. Existing assets at those paths are reused. Select one mesh, choose the profile below, keep **+X** and use **Rigid** for these separate mechanical parts. Turn on **Review Joint Guides** to inspect the fit.

| Sample | Profile | What to inspect |
| --- | --- | --- |
| SM_Hound | Quadruped | Front and rear legs bend in opposite directions. |
| SM_Beetle | Hexapod | Three pairs of feet and six independent IK targets. |
| SM_Spider | Spider | Four pairs of feet and eight independent IK targets. |
| SM_Rover | Vehicle | Four wheel pivots and a chassis. |

| Profile | Mesh preparation | What the plugin fits |
| --- | --- | --- |
| Biped | Symmetrical T-pose or A-pose, legs apart and arms clear of the torso | Torso and limb cross-sections locate the joints. Nearby spherical parts attract the joint pivots. Hands and feet get IK and FK controls. |
| Quadruped | Standing animal or machine with four separate feet and a clear forward axis | The fitter separates the front and rear leg pairs, fits the torso, neck and head, and adds a tail if detected. Each leg uses a two-bone IK chain. |
| Hexapod / Spider | Standing, legs spread to the sides. Feet on each side must be separated front to back. | Fits three or four pairs. A folded leg with a distinct projecting foot can receive an ankle and three-link FABRIK. Other legs use two-bone IK. |
| Vehicle | Four separate, round tire shells on level ground, axles across the vehicle | Finds wheel centers by shell shape and location. Use rigid skinning for mechanical parts. |
| Chain | A tail, tentacle or prop that extends along one axis without doubling back | The fitter samples 2–64 cross-sections along the selected axis and builds an FK chain through their centers. |

**Auto** uses rigid weights for small mechanical parts and smooth weights for connected surfaces and complete detached limbs. **Smooth** follows triangle edges, blends nearby weights and limits each vertex to four influences. **Rigid** assigns each part to one bone. Use separate tire meshes for Vehicle. A continuous character should use Auto or Smooth.

Quadruped traces the leg pairs up from their ground contacts to reduce interference from low tails. Hexapod and Spider look for separate arched legs, joint caps on segmented limbs, or connected branches traced inward from each foot. Check the ankle fit before building. Extra ankle joints change the hierarchy and may require animation retargeting. Unmodified monotone FK chains blend by longitudinal position using cubic splines. Some GLB files retain vertex weights after a forced Static Mesh import. Remove old skin and animation in a copy before importing it.

The built-in profiles estimate joint placement from geometry. Review the guides for unusual proportions, overlapping limbs or unexpected bends. Use custom profiles for fingers, facial joints or additional limbs. You can refine the weights in the Skeletal Mesh Editor.

## Edit a Guide Skeleton

Start any profile with **Review Joint Guides** enabled. **Custom** starts with just `base` and `tip` and defaults to review mode. Use the **Guide Skeleton** section of the Mesh to Rig menu while the preview is open.

1. Select one guide sphere or its `Guide …` actor in the Outliner. Press **W** to move it. **Edit Selected Guide** accepts mesh-local centimeters, a unique name and an exact parent name without the `Guide ` prefix. Use `root` for a top-level branch.
2. **Add Child** starts at the selected joint or at `root` with nothing selected. **Duplicate Branch** copies the subtree and offsets it upward. **Mirror Branch** reflects across the mesh center using the chosen forward axis. Use `_l` or `_r` on the entire branch. Existing matching guides on the opposite side move to the reflected positions.
3. **Delete Branch** removes the whole subtree after confirmation. Keep at least two joints. **Undo Guide Edit** restores up to 20 previous menu edits. Use Ctrl+Z for ordinary viewport moves. Cycles, duplicate names and broken IK chains are rejected.
4. **Save as Profile** writes a new JSON file to the project's `Config/MeshToRig` directory and refreshes the menu. Choose a new name for each revision. **Clear Guides** ends the preview. Fit the saved profile to another similar mesh with the same forward direction, or choose **Build from Guides** to generate assets directly.

Use **Show / Hide Mesh** to inspect the skeleton without the wireframe. Move the colored spheres. The green links follow them automatically. Saved positions scale with the mesh bounds. Moving a guide changes its own pivot. Children keep their mesh positions. The menu operates on temporary guides, so use **Delete Branch** instead of deleting actors from the Outliner.

**Select Branch** selects a guide and all its descendants for a group move. **Insert Parent Guide** splits the incoming FK link at its midpoint. Switch the end to FK before editing solved links. **Redo Guide Edit** reapplies an undone menu operation.

## Assign parts and set skin rules

1. In guide review, choose **Show / Hide Parts**. The colored geometry represents connected parts. Split triangles at coincident UV or normal edges can reconnect for analysis. The source mesh stays unchanged. Part preview supports up to 256 pieces.
2. Ctrl-select one or more Part actors and a single guide in the viewport or Outliner. Choose **Assign Parts to Guide** to bind the selected geometry to that guide. Check the owner in the Outliner. Select parts and choose **Clear Part Assignment** to return them to automatic assignment.
3. Select one guide and choose **Edit Skin Rules**. Explicit assignments default to rigid. Choose Smooth to blend over eligible bones. Use a shared **Skin Region** name on guides that should influence the same part. **Rigid Owner** redirects rigid weights to an exact joint name. **Exclude Bones** accepts comma-separated guide names. **Max Influences** accepts 1–4. Higher **Falloff** favors closer bones. **Blend Distance** is in centimeters, with zero for automatic sizing.
4. **Skin Role** provides hints. Body and Head restrict limb influence. Limb isolates other solver chains. Eye and Accessory default to rigid. A wheel can only claim parts within its radius and axle envelope unless assigned explicitly. Check the result on unusual geometry or overlapping parts.

Saved profiles include guide-keyed `skin_rules` and geometry-keyed `part_owners`. Part selections apply to matching geometry only. Clear them before reusing a profile on a different model. A missing or ambiguous key stops the build. Editing one joint cannot separate disconnected weights inside a single welded surface. Use the Skeletal Mesh Editor for local paint corrections.

## Build controls with labels and attributes

Select a guide and choose **Edit Selected Guide → Label**. Only the fields for the chosen label are used. **Control Scale** changes the handle size without moving the pivot.

| Label | Placement and attributes | Generated Control Rig |
| --- | --- | --- |
| FK | Default for ordinary joints | An FK control relative to its parent. |
| FABRIK End | Set Link Count to 3–63. A chain of three links needs four guides. Give the rest chain a slight bend. | A native FABRIK target and FK/IK switch. The chain preserves link lengths and stops at maximum reach. No pole control. |
| Two-Bone IK End | Put it on the last joint of a three-joint chain. Set **Start in IK** and a nonzero **Fallback Pole** direction in mesh space for straight limbs. | An IK target, a pole control, FK controls and a switch under `root_ctrl`. Each solver needs its own three joints. Set the end back to FK before reparenting the middle or end. |
| Wheel | Place at the hub. Set **Radius (cm)** and enable **Steering** on the turning wheels. The axle follows the lateral axis. | All wheels share `travel_cm` on `root_ctrl`. Turning wheels also use `steer_deg`. |

For SM_Rover, set `travel_cm` to 40.84 and `steer_deg` to 45. The 26 cm tires rotate a quarter turn and the front pair also steers. Key the travel distance explicitly alongside chassis motion. This rig does not infer distance from world motion or simulate suspension. Backwards Solve bakes the resulting pose into FK and clears procedural offsets.

## Add a JSON profile

Save the example below as `Config/MeshToRig/Fork.json` in the target project. Restart the editor to see **Fork** in the menu.

Each joint has a name, a parent and a normalized position in forward, right and up order. Values 0 and 1 mark the two ends of the mesh bounds. The built-in `root` sits at the mesh origin. Define parents before children. Names must start with a letter and contain only letters, digits and underscores. Use `_l` and `_r` for left and right.

```json
{
  "joints": [
    ["hub", "root", [0.5, 0.5, 0.15]],
    ["boom_l", "hub", [0.5, 0.38, 0.3]],
    ["hinge_l", "boom_l", [0.5, 0.2, 0.55]],
    ["tip_l", "hinge_l", [0.5, 0.05, 0.93]],
    ["boom_r", "hub", [0.5, 0.62, 0.3]],
    ["hinge_r", "boom_r", [0.5, 0.8, 0.55]],
    ["tip_r", "hinge_r", [0.5, 0.95, 0.93]]
  ],
  "ik": [
    ["boom_l", "hinge_l", "tip_l", [1, 0, 0]],
    ["boom_r", "hinge_r", "tip_r", [1, 0, 0]]
  ]
}
```

Each `ik` entry specifies the start, bend and end joints followed by a fallback pole direction for a straight limb. These joints must form a direct chain. Each joint can belong to only one IK solver. Omit `ik` for an FK-only rig. Template positions scale to the bounding box and can be adjusted in the guide preview.

Version 3 profiles use `modules` for rig labels and preserve part assignments and skin rules. Version 2 files and the legacy `ik` list remain supported. Each entry is keyed by a guide. For example, replace the `ik` field above with the `modules` field from this example.

```json
{
  "modules": {
    "tip_l": {"label": "TwoBoneIK", "pole": [1, 0, 0], "default_ik": true},
    "tip_r": {"label": "TwoBoneIK", "pole": [1, 0, 0], "default_ik": true},
    "hub": {"label": "FK", "scale": 1.25}
  }
}
```

Wheel entries use `{"label": "Wheel", "radius_cm": 26, "steer": true}`. When a saved profile includes `reference_span`, wheel radii scale with the longest mesh dimension. Built-in profiles and authored guides share the same generator.

## Extend the fitter in Python

Use the UE Python console or an editor script for batch processing.

```python
import unreal
import mesh_to_rig as mtr

source = unreal.load_asset("/Game/Characters/SM_Creature")
guides = mtr.fit(source, profile="Quadruped", facing="+X")
mesh, rig = mtr.generate(source, guides=guides, skin="Auto")
```

Register a custom function with `mtr.register_profile("MyProfile", fitter)`. The function takes `surface, segments` and returns an `mtr.Guides()` tree. Use `joint(name, parent, position)` and optionally `ik(start, bend, end, pole)` to describe its branches. The fitter works in centimeters with +X forward, +Y right and +Z up. It can use `surface.points`, `surface.parts`, `surface.section(axis, value)` and `surface.snap(estimate, tolerance)`.

After registering a profile at runtime, call `mtr.editor.install_menu()` to refresh the menus. Register Python profiles again when the editor starts.

## Check deformation

Menu builds run isolated IK and wheel probes on a temporary rig instance after saving the assets. Check the Output Log and `Saved/MeshToRig/*.json`. Reports estimate displacement in centimeters from the native solver transforms and final vertex weights. Reference vertices come from separate non-target components, other contact regions or geometry outside wheel envelopes. The default warning threshold is the larger of 0.01 cm or 0.1% of the longest mesh dimension. FK-only rigs report `no_ik_or_wheels`. A pass covers the sampled poses and vertices only. Check collisions, foot sliding, volume and joint orientation in motion.

Batch scripts can use `mtr.audit_deformation(mesh, rig, guides)` or pass a fourth argument such as `{"front_foot_l": (0, 10, 12)}` for a custom mesh-space offset. This check does not create keyframes or alter the saved rig.

## Run the acceptance tests

Use a disposable project with Mesh to Rig enabled. The scripts create sample meshes, rig assets and named JSON profiles in the project. Run `Tests/acceptance.py` with Unreal Editor's **Execute Python Script** or `UnrealEditor-Cmd.exe <project.uproject> -ExecutePythonScript=<absolute_path_to_acceptance.py> -unattended -RenderOffscreen`. Confirm `MTRTEST ACCEPTANCE PASS` in the output log. The guide test creates real transient actors and exercises editor commands programmatically. It does not click through modal dialogs.

`Tests/isolation.py` is a separate field test. It needs the clean Fox and Spider assets at `/Game/StaticOnly/Fox/SM_Fox` and `/Game/StaticOnly/Spider/SM_Spider`, the combined sedan at `/Game/Inputs/Sedan/SM_Sedan`, and the three Reviewed profiles in `Config/MeshToRig`. These external fixtures are not bundled.
