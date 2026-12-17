# Shot_Retarget

**Shot_Retarget is the main tab for working with existing animation.** Select the working **RIG** in Object or Pose Mode. In the 3D Viewport press **N**, open **Shot_Retarget** and expand the panel.

If the motion is already on your **RIG**, start with **RIG Controls Bake**. Use **TARGET** at the top of the panel when transferring motion from another skeleton.

| What do you want to do? | What to use |
| --- | --- |
| Convert animation to a different control system | **FK**, **IK** or **SPL** — the system that should receive the keys |
| Key a group of controls | **CTRL** or **Tweak & BB** |
| Bake dynamics | **FK** for **FK Dynamics**, **Tweak & BB** for **Tweak Dynamics** |
| Transfer motion from another skeleton | **TARGET → Auto Retarget → Bake Retarget** |
| Prepare the first clip or add another | **Prepare Export Rig** or **Add Export Action** |

Hover over **Shot_Retarget** and press **S**. Without a **TARGET**, this switches between **META** in Edit Mode and **RIG** in Pose Mode. With a **TARGET**, it switches **META ↔ TARGET** in Edit Mode and **RIG ↔ TARGET** in Pose Mode. Returning from **TARGET** can assign the selected bone to the active block.

## Frame range

In **RIG Controls Bake**, set **Start** and **End**. Both frames are included. Click **Now** to fill in the range once or enable **Sync Length** to update it when you switch animations.

The range includes the active Action slot and enabled NLA strips, accounting for scaling and repeats. If both the generated **RIG** and **TARGET** have animation, the **RIG** takes priority. To bake a different range, turn off **Sync Length** and set the bounds manually.

## Convert a sequence between systems

The [magnet in Shot_Rig](controls.md) matches controls to a pose on one frame. To transfer motion across a range of frames, use **RIG Controls Bake**:

1. Select the source Action on the **RIG**. Exit NLA **Tweak** Mode and mute NLA tracks containing strips. System conversion works on the active Action alone.
2. Check the range. To convert only part of the rig, select controls on the relevant chains in Pose Mode and enable **Only Selected**.
3. Click the **destination** system. For **IK** to **FK**, click **FK**. For **FK** to **IK**, click **IK**. Only systems available on this rig appear.
4. The result is a separate Action. Check the pose match percentage in **Info**. Compare the result with the original on frames where hands or feet should stay planted.

**CTRL** and **Tweak & BB** key the corresponding groups in the current Action (or a copy when recording dynamics) without switching systems. Here **Only Selected** limits the bake to individual controls rather than whole chains.

## Bake dynamics

Turn off **Only Selected** and set the frame range. If both systems are active, click **FK**. Compatible chains switch to **FK** and the new Action records **FK Dynamics**. **Tweak Dynamics** stays live.

Keep the resulting Action active and click **Tweak & BB** for the same range. The final Action keeps the **FK** keys and adds **Tweak** and **BB** motion including **Tweak Dynamics**. On a rig without **FK**, use this step alone.

When baking creates a new Action, its name gets a ` - Baked` suffix. Blender numbers duplicate names. **Info** shows the previous and new names. Select the original Action from before the first bake to resume both simulations.

**Only Selected** skips dynamics. See [Dynamics and collisions](dynamics.md).

## Transfer motion from another skeleton

1. Select the **RIG** that should receive the animation. In **TARGET**, choose the **source** of the motion. This can be an imported **EXPORT** skeleton.
2. Click **Auto Retarget**. Review the bone pairs in **Retarget Blocks** and play back the motion. Fix mismatched names or disable the affected blocks. When transferring from **DEF** bones, check that keys or drivers do not switch the receiving chains out of **FK**.
3. Check the range and choose **Bake Channels** for each block. For a partial transfer, select the receiving bones on the **RIG** and enable **Only Selected**.
4. Click **Bake Retarget**. This writes keys to the **RIG** and disables the baked blocks. Compare the first frame, contact frames and last frame with the source.

!!! note "If bones twist around their length"
    Check bone orientation before baking. On **META** in Edit Mode, set the source in **TARGET**, review the pairs in **Orientation Blocks** and use **Normalize Orientation** if the roll needs adjusting. After changing rest bones, run **Generate RIG** and return to the transfer on the **RIG**.

## Prepare for export

Open **RIG Export** below **RIG Controls Bake**. Set the frame range in the upper section.

**Prepare Export Rig** creates a separate **EXPORT** skeleton with the first clip. To add another animation, select a different Action on the working **RIG**, check **Export Rig** and click **Add Export Action**. A clip with the same name and its corrective shapes are replaced without confirmation.

Unlike system conversion, export preparation includes the evaluated motion from NLA tracks. **Only Selected** does not limit export.

[Multiple animations on one skeleton](clips.md) · [FBX export and import](export.md)
