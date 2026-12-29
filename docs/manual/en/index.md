# Getting started with Shot_Rig

**Shot_Rig 0.78.5 · Blender 5.2.0+**

Click **Download** and select the `shot_rig-<version>.zip` installer under **Assets** on GitHub. The number in the filename identifies the published version.

**Shot_Rig is a procedural, modular auto-rigging and animation toolkit for Blender.**

Use **Bone Blocks** to choose **FK**, **IK**, **Spline IK** or **Tweak** controls for each chain of an existing armature. Shot_Rig generates the rig from those settings. You can then add dynamics, retarget motion and export multiple animations on one skeleton.

Press **N** in the 3D Viewport to open the sidebar. Use **Shot_Rig** to build the rig and pose the character. Use **Shot_Retarget** to transfer motion, bake animation and prepare animations for export.

!!! tip "Already have animation?"
    [Open the Shot_Retarget guide](retarget.md) to convert motion between **FK** and **IK**, transfer it from another skeleton, bake dynamics or prepare animations for export. If the motion is already on your **RIG**, you don't need a second skeleton.

## Which object should I use?

| Object | Where to work |
| --- | --- |
| **META** | Edit bones, set up **Bone Blocks**, paint the source weights. |
| **RIG** | Pose, switch systems, animate, bake and retarget. |
| **EXPORT** | Optional baked copy for delivering one model with multiple animations. |

## Install

Open **Edit → Preferences → Get Extensions**. If **Shot_Rig** is not listed, download the extension ZIP from [Releases](https://github.com/shotkarin/Shot_Rig/releases/latest), choose **Install from Disk** from the menu and select the archive.

**Sharing a rig.** Keep both **META** and **RIG** in the saved `.blend`. The recipient can enable Shot_Rig after opening the file. Select **RIG** in **Pose Mode** for the system switches or **META** to edit blocks. The file stores the settings, not the add-on or its panels.

## Make a two-bone test

1. Save a copy of the scene. Select a standalone armature in Object Mode and click **New**. The original becomes **META**. Its placement and external parent are retained.
2. On **META** in Edit Mode, make a chain of two bones with a slight bend at the joint. Select only the first bone.
3. Press **+** beside **Bone Blocks**. Enable **Deform**, **FK** and **IK**. The child inherits the block.
4. Click **Generate RIG**. On the **RIG** in Pose Mode, rotate the first **FK** control. Click the magnet under **IK**, then move the **IK** target. The bend should follow the pole. In **Generated RIG**, the dot beside the name identifies the active controller’s system.
5. Check **Info**. If the chain is straight, bend it slightly on **META** and generate again.

!!! warning "Before rebuilding"
    **Generate** resets the pose and system defaults. For a compatible update, use [Regenerate and overrides](deform.md). Keep a scene backup before structural changes.

## Next steps

[Bone Blocks](blocks.md) · [Block settings](parameters.md) · [Shortcuts](shortcuts.md) · [Controls and snapping](controls.md) · [Shot_Retarget](retarget.md) · [Export FBX](export.md) · [Troubleshooting](help.md)

!!! video "Building a first two-bone rig"
    A video tutorial will be added here.
