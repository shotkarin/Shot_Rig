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
| [Prepare the first animation or add another](rig-export.md) | **Prepare Export Rig** or **Add Export Action** |

## Switch between armatures

Hover over **Shot_Retarget** and press **S**. Without a **TARGET**, this switches between **META** in Edit Mode and **RIG** in Pose Mode. With a **TARGET**, it switches **META ↔ TARGET** in Edit Mode and **RIG ↔ TARGET** in Pose Mode.

**Returning from TARGET can change a mapping.** On **META**, the active **Orientation Blocks** row receives the selected active edit bone. On **RIG**, the active **Retarget Blocks** row receives the active pose bone. To navigate without assigning a bone, first press **Alt+A** over the panel to clear the row selection.

## Working with the list

**B** adds entries for selected receiving bones, **R** changes only the row label and **X** removes the mapping. For **Ctrl+C** and **Ctrl+V**, select a row and keep the pointer over the intended list. To transfer an entire set, use the buttons above the list.

[All shortcuts and mirror paste rules](shortcuts.md)

!!! video "Navigating META, RIG and TARGET"
    A video tutorial will be added here.
