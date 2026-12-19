# Shot_Retarget

**Shot_Retarget is the main tab for working with existing animation.** Select the working **RIG** in Object or Pose Mode. In the 3D Viewport press **N**, open **Shot_Retarget** and expand the panel.

If the motion is already on your **RIG**, start with **RIG Controls Bake**. Use **TARGET** at the top of the panel when transferring motion from another skeleton.

## Choose a tool

| What do you want to do? | What to use |
| --- | --- |
| [Convert animation to a different control system](bake.md) | **FK**, **IK** or **SPL** — the system that should receive the keys |
| [Key a group of controls](bake.md) | **CTRL** or **Tweak & BB** |
| [Bake dynamics](bake-dynamics.md) | **FK** for **FK Dynamics**, **Tweak & BB** for **Tweak Dynamics** |
| [Transfer motion from another skeleton](transfer.md) | **TARGET → Auto Retarget → Bake Retarget** |
| [Prepare the first clip or add another](rig-export.md) | **Prepare Export Rig** or **Add Export Action** |

## Switch between armatures

Hover over **Shot_Retarget** and press **S**. Without a **TARGET**, this switches between **META** in Edit Mode and **RIG** in Pose Mode. With a **TARGET**, it switches **META ↔ TARGET** in Edit Mode and **RIG ↔ TARGET** in Pose Mode. Returning from **TARGET** can assign the selected bone to the active block.
