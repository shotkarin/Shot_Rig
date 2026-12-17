# Getting started with Shot_Rig

**Shot_Rig 0.67.5 · Blender 5.2.0+**

Press **N** in the 3D Viewport to open the sidebar. The add-on has two tabs. Use **Shot_Rig** to set up the skeleton, generate controls and pose the character. Use **Shot_Retarget** to work with existing animation.

!!! tip "Already have animation?"
    [Open the Shot_Retarget guide](retarget.md) to convert motion between **FK** and **IK**, transfer it from another skeleton, bake dynamics or prepare clips for export. If the motion is already on your **RIG**, you don't need a second skeleton.

## Which object should I use?

| Object | Where to work |
| --- | --- |
| **META** | Edit bones, set up **Bone Blocks**, paint the source weights. |
| **RIG** | Pose, switch systems, animate, bake and retarget. |
| **EXPORT** | Optional baked copy for delivering one model with multiple clips. |

## Install

Open **Edit → Preferences → Get Extensions**. If **Shot_Rig** is not listed, download the extension ZIP from [Releases](https://github.com/shotkarin/Shot_Rig/releases/latest), choose **Install from Disk** from the menu and select the archive.

## Make a two-bone test

1. Save a copy of the scene. Select a standalone armature in Object Mode and click **New**. The original becomes **META**. Its placement and external parent are retained.
2. On **META** in Edit Mode, make a chain of two bones with a slight bend at the joint. Select only the first bone.
3. Press **+** beside **Bone Blocks**. Enable **Deform**, **FK** and **IK**. The child inherits the block.
4. Click **Generate RIG**. On the **RIG** in Pose Mode, rotate the first **FK** control. Click the magnet under **IK**, then move the **IK** target. The bend should follow the pole.
5. Check **Info**. If the chain is straight, bend it slightly on **META** and generate again.

!!! warning "Before rebuilding"
    **Generate** resets the pose and system defaults. For a compatible update, use [Regenerate and overrides](deform.md). Keep a scene backup before structural changes.

## Next steps

[Organize blocks](blocks.md) · [Controls and snapping](controls.md) · [Shot_Retarget](retarget.md) · [Export FBX](export.md) · [Troubleshooting](help.md)
