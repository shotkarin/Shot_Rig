# Shot_Rig 0.78.6

**Blender 5.2.0 or later.** Tested in Blender 5.3.1.

Shot_Rig adds animation controls to an existing armature. Set up dynamic chains, transfer motion between skeletons and export several animations on one FBX skeleton.

## Getting started

Install the extension ZIP from Preferences → Get Extensions → Install from Disk.
Open the 3D Viewport sidebar with N. Select an armature and click New in Shot_Rig.
In **META** Edit Mode, select the first bone of a chain and add a **Bone Block**.
Choose **Deform** and **FK** for a first test. Add **IK** for a bent chain with a clear bend plane.

- **Generate RIG** rebuilds the skeleton. With animation on RIG, it keeps compatible controls and switches. Without animation, it resets the manual pose and switches.
- **Regenerate RIG** refreshes compatible settings and weights while retaining the pose where possible.
- **Keep RIG Overrides** protects constraints, bone display and collections, and weights. Set **IK Target Parent** under **META → IK → IK Target Setup**.
- **Shot_Retarget** maps motion from **TARGET**, bakes controls and prepares export copies.
- **File → Export → Shot_Rig (.fbx)** exports only **DEF** bones. Use **Include Meshes** with **Automatic Mesh Correction** when the mesh needs bend or stretch corrections.
- **Add Animation to EXPORT** replaces matching animations without asking. Keep a backup before rebuilding or replacing animations.

## Dynamic chains

Use **FK Dynamics** for a chain of FK controls or **Tweak Dynamics** for Tweak joints, with or without **Deform**. Preview the motion during playback, animate **Influence** on **RIG** and use **Collision** to keep links outside moving meshes. Under **Force Fields**, set a response above zero to choose a field collection independently of the collision meshes. Use **Regenerate RIG** to apply setting changes. Adding the FK mechanism requires **Generate RIG**.

To record both systems, turn off **Only Selected** in **Shot_Retarget → RIG Controls Bake**. Click **FK**, leave the resulting Action active and click **Tweak & BB** for the same range. To edit live motion again, switch back to the original Action. Removing keys from a baked Action does not re-enable the simulation.

## Changes in 0.78.6

- Full Generate keeps the RIG animation, rotation modes, local transforms and system switches independently of Keep RIG Overrides. Existing Action and NLA animation takes precedence over copying motion from META.
- Check Info for unresolved animation paths. Their keys stay in the Action. Changes to hierarchy, constraints and older FK stretch behavior can still change the result.

### Changes in 0.78.5

- FK location, rotation and scale follow their own animation curves independently of IK Stretch. Generated controls respect explicit META locks, not the Connected flag. Back up older rigs and run Generate RIG once to rebuild the constraints.
- Shared Tweak joints follow local FK translations. Baking mixed poses to FK accounts for the shared joint.
- Delete Key removes only the current frame's keyed panel properties from the active animation slot.

### Changes in 0.78.4

- Removed the extra 1.75× endpoint widget scale on SPL controls. **Regenerate RIG** refreshes old widget bindings unless shape overrides are protected. New blocks use Theme 09 for CTRL and Theme 07 for SPL. Synchronizing rules no longer resets custom SPL colors, rotations or scale.
- Snapping to SPL aligns curve handles with the posed chain. SPL → FK fits the full span of each bone, including subdivided and stretched chains, independently of IK Stretch.

### Changes in 0.78.3

- Snapping to FK starts live FK Dynamics from the matched pose. A following control no longer compensates for stale spring motion when matching stretched IK chains.
- Switching a block from IK alone to FK + IK keeps the generated IK Stretch and IK Rotation drivers on the solver. Use **Generate RIG** once to repair older misdirected drivers.

### Changes in 0.78.2

- Shared parent controls prefer a central bone over a left/right branch. Non-deforming branch starts no longer put the first DEF under an ORG helper. Reversed branches without Tweak follow the shared control. Use **Generate RIG** to update the hierarchy.

### Changes in 0.78.1

- Copying enabled blocks now preserves the collection tree, order and icon colors. Paste updates matching collections by name.
- Independent META roots at the same head position share one parent control. Their first DEF bones still parent to Root. Run **Generate RIG** once to replace separate parent controls on older rigs.

### Changes in 0.78.0

- **File → Import → Shot_Rig (.fbx)** shifts zero-based animation to frame 1. **Normalize Mixamo** applies the armature rotation and uniform scale, updates animation and skinning, removes the namespace and unused terminal markers, and connects the spine.
- **Generate RIG** accounts for reversed pivots and shared parent controls when transferring an animated **META**. **Hips to Root** separates horizontal travel from the pelvis animation.
- The generated controls panel ignores the imported `lockInfluenceWeights` attribute.

## Earlier versions

The notes below describe previous releases. Names and behaviour may differ from the current [manual](https://shotkarin.github.io/Shot_Rig/).

### Changes in 0.77.0

**Regenerate RIG** now applies and clears transform locks from **META** even with **Keep RIG Overrides** enabled. It preserves the rotation mode and required rig locks. **Tweak Dynamics** now supports non-deforming links and mixed chains, including collisions, force fields and **Tweak & BB** baking.

### Changes in 0.76.0

**Shot_Retarget → EXPORT Preview** gives **Add EXPORT** and **Add Animation to EXPORT** the same source fields. Leave **Action** and **Slot** empty to bake the current RIG including NLA, or choose a separate animation without switching the working Action. With **Sync Length**, the preview shows the selected slot's range. The refresh icon next to **End** copies the current RIG range once.

### Changes in 0.75.1

FK and Tweak Dynamics now use active Blender Collision meshes when Collection is empty. Shot_Retarget aligns the bake controls and groups Create Preview and Add Animation under Export Preview. New previews and FBX files contain only DEF bones. Root motion is baked into the top DEF bones. Recreate previews containing the old Root before exporting.

### Changes in 0.75.0

Apply Modifiers bakes supported viewport geometry on export copies while preserving relative Shape Keys and the Armature. Preserve Modifier Settings embeds a supported stack snapshot in each FBX mesh object. Shot_Rig import can restore it without applying baked effects twice. Multires sculpt grids are not serialized.

### Changes in 0.74.0

Prepare Export Rig and FBX preserve relative Shape Keys and sample their weights for each animation. Preserve Volume is converted to linear skinning; enable Automatic Mesh Correction to compensate for differences. Inactive object animation data and a single Armature with Multi Modifier no longer exclude a mesh. Info lists the reason for each skipped mesh.

### Changes in 0.73.2

FK and Tweak Dynamics start at full Influence. Assigned IK target controls and rotation sources follow IK visibility while shared controls remain available.

### Changes in 0.73.1

**IK Target Setup** replaces the **Snap Mapping** label. With **IK Target Parent** set, the original solver goal stays in the IK collection's **Hidden** child. Rotation compensation alone keeps the original goal available.

### Changes in 0.73.0

**Snap Mapping** supports multiple shared controls per IK block. Leave **Rotation Source** blank to use existing constraints without installing a driver. Compatible legacy IK parents and shared controls migrate to META. The two old switches are no longer part of the interface.

### Changes in 0.72.0

**META → IK → Snap Mapping** configures the IK goal parent and optional shared rotation compensation for an existing mechanism such as Foot Roll. **Generate RIG** applies the links. FK/IK snapping and rotation baking account for the current contribution of the source control. Manual **Relations** remain available for other goals.

### Changes in 0.71.0

**Simple Control → Snap Shared Rotation** keeps the shared bend on a common controller during FK/IK snapping and rotation baking. It compensates for the active constraints on the way back and keeps individual follower rotations when they reproduce the pose. Off by default.

### Changes in 0.70.7

**Generate RIG** now retains drivers on compatible user constraints when **Keep RIG Overrides → Constraints** is enabled on the block that owns the constraint. Previously it could freeze **Influence** at the last evaluated value.

### Changes in 0.70.6

The FK → IK magnet keeps the current goal, its parent control and pole when they already reproduce the chain and foot pose. Individual toe edits can be matched separately. Range baking is unchanged.

### Changes in 0.70.5

Reduced redundant pose updates during live Tweak playback and editing. Repeated FK frames can reuse previously calculated helper transforms as an initial estimate. The solver still checks current animation inputs. Resting chains skip unnecessary work; collisions and force fields continue to sample their environment.

### Changes in 0.70.4

The system eye now hides the corresponding pose bones as well as the settings, without hiding sibling systems in the same collection.

### Changes in 0.70.3

Fixed the eye button for nested systems in Generated RIG. It now hides only the settings of that system, leaving its header, sibling systems and bone collections visible.

### Changes in 0.70.2

Generate and Regenerate now account for the actual width of WGT-Root when sizing the Root control to the resting skeleton. Bone length and hierarchy are unchanged.

### Changes in 0.70.1

The Tweak and BB visibility buttons now share their cell equally.

### Changes in 0.70.0

Visibility now separates Tweak controls from BB handles. The existing Generated RIG selection dot follows the active controller without changing the pose or system blend. Shot_Retarget still bakes Tweak & BB together.

### Changes in 0.69.2

**Control** now includes **Root**. Both **FK Dynamics** and **Tweak Dynamics** offer local **Influence** and collision **Radius** on the active moving link. Enable **Keep RIG Overrides → Constraints** before regenerating to keep the chain label, influence settings and edited radii. Use **Regenerate RIG** to add the new controls to an existing compatible rig.

### Changes in 0.69.1

New control bake Actions use the ` - Baked` suffix. **Info** shows the Action change. Export tools now have a separate **RIG Export** section. **Shot_Retarget** can switch between **META** and **RIG** without a **TARGET**.

### Changes in 0.69.0

**Force Fields** now supports 12 types, including Curve Guide, Texture and gas-domain Fluid Flow. Use **Collection** to limit fields separately for **FK Dynamics** and **Tweak Dynamics**. Return to the original Action to edit live motion after baking.

### Changes in 0.68.0

The new **Force Fields** slider under **FK Dynamics** and **Tweak Dynamics** controls the response to **Wind**, **Force**, **Vortex** and **Turbulence**. It defaults to zero. Set each response on **META** and run **Regenerate RIG**. Animate the field object itself to vary its effect.

### Changes in 0.67.5

**FK** and **Tweak & BB** now bake their own dynamics independently. To bake both, keep the first output Action active for the second bake. **Only Selected** leaves both simulations live.

### Changes in 0.67.4

Full **FK** baking now records FK Dynamics in the output Action. **Only Selected** keeps simulation live. **Bake Dynamics** remains available for Tweak Dynamics. Russian labels preserve FK, IK, SPL, BB and Tweak.

### Changes in 0.67.3

The FBX sampler is local to Shot_Rig. Missing or reparented **Root** and empty legacy export animations now stop export with a diagnostic. The manifest declares file access for FBX.

## Permissions and licenses

Files: read and write user-selected FBX files. Clipboard: copy reports on request. No network connection is required. Code: GPL-3.0-or-later. The widget library is CC0-1.0.

The source repository contains the full English and Russian guides under `docs/manual`.
