# Bake controls on the RIG

## Frame range

In **RIG Controls Bake**, set **Start** and **End**. Both frames are included. Click the refresh icon next to **End** to fill in the range once or enable **Sync Length** to update it when you switch animations.

The range includes the active Action slot and enabled NLA strips, accounting for scaling and repeats. If both the generated **RIG** and **TARGET** have animation, the **RIG** takes priority. To bake a different range, turn off **Sync Length** and set the bounds manually.

**Action** and **Slot** in [EXPORT Preview](rig-export.md) affect only the two preview buttons. They do not change the animation used for control baking.

## Convert a sequence between systems

The [magnet in Shot_Rig](controls.md) matches controls to a pose on one frame. To transfer motion across a range of frames, use **RIG Controls Bake**:

1. Select the source Action on the **RIG**. Exit NLA **Tweak** Mode and mute NLA tracks containing strips. System conversion works on the active Action alone.
2. Check the range. To convert only part of the rig, select controls on the relevant chains in Pose Mode and enable **Only Selected**.
3. Click the **destination** system. For **IK** to **FK**, click **FK**. For **FK** to **IK**, click **IK**. Only systems available on this rig appear.
4. The result is a separate Action. Check the pose match percentage in **Info**. Compare the result with the original on frames where hands or feet should stay planted.

## Individual controls

**CTRL** and **Tweak & BB** key the corresponding groups in the current Action (or a copy when recording dynamics) without switching systems. Here **Only Selected** limits the bake to individual controls rather than whole chains.

If dynamics are enabled, check the [FK and Tweak bake order](bake-dynamics.md).

!!! video "Baking motion to another control system"
    A video tutorial will be added here.
