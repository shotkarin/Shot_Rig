# Shot_Rig 0.67.5

**Blender 5.2.0 or later.** Tested in Blender 5.3.1.

## Getting started

Install the extension ZIP from Preferences → Get Extensions → Install from Disk.
Open the 3D Viewport sidebar with N. Select an armature and click New in Shot_Rig.
In **META** Edit Mode, select the first bone of a chain and add a **Bone Block**.
Choose **Deform** and **FK** for a first test. Add **IK** for a bent chain with a clear bend plane.

- **Generate RIG** builds the skeleton and resets manual pose, visibility and switches.
- **Regenerate RIG** refreshes compatible settings and weights while retaining the pose where possible.
- **Keep RIG Overrides** protects selected compatible edits: constraints, bone display and collections, **IK** target parenting, and weights.
- **Shot_Retarget** maps motion from **TARGET**, bakes controls and prepares export copies.
- **File → Export → Shot_Rig (.fbx)** exports **DEF** under a static **Root**. Use **Include Meshes** with **Automatic Mesh Correction** when the mesh needs bend or stretch corrections.
- **Add Export Action** replaces matching clips without asking. Keep a backup before rebuilding or replacing clips.

## Changes in 0.67.5

**FK** and **Tweak & BB** now bake their own dynamics independently. To bake both, keep the first output Action active for the second bake. **Only Selected** leaves both simulations live.

## Changes in 0.67.4

Full **FK** baking now records FK Dynamics in the output Action. **Only Selected** keeps simulation live. **Bake Dynamics** remains available for Tweak Dynamics. Russian labels preserve FK, IK, SPL, BB and Tweak.

## Changes in 0.67.3

The FBX sampler is local to Shot_Rig. Missing or reparented **Root** and empty legacy export clips now stop export with a diagnostic. The manifest declares file access for FBX.

## Permissions and licenses

Files: read and write user-selected FBX files. Clipboard: copy reports on request. No network connection is required. Code: GPL-3.0-or-later. The widget library is CC0-1.0.

The source repository contains the full English and Russian guides under `docs/manual`.
