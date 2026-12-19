# Controls and snapping

## Choose a system on META

| System | Use it for |
| --- | --- |
| **FK** | Rotate links from parent to child. For a child with **Connected** on **META**, **FK** location is locked but rotation is not. |
| **IK** | Place an end target and guide the bend with the pole. Start with a bent limb. |
| **Spline IK** | Bend a chain along a curve. **Middle Controls** counts intermediate controls. At zero (**No Middle**), both ends remain. |
| **Simple Control** | Independent **CTRL** instead of an **FK**, **IK** or spline system. Turn off all three systems first. |

## Change systems without a jump

A **system button** changes the active system. A **magnet** first matches the destination controls to the current pose. From **FK**, click the magnet **under IK** to keep the hand in place. Check the match percentage in **Info**. At a blended slider position no single source is active, so there is no magnet. For a sequence use [Shot_Retarget → RIG Controls Bake](bake.md).

- **IK Stretch** lets the chain reach beyond its normal length. **IK Rotation** follows target rotation at the end of the chain. For a change on frame 20, key the off state on 19 first.
- **Insert Key** records panel properties such as system, parent, influence and stretch. Key the transforms of moving controls separately.
- **Visibility** groups Control, **Deform**, **Tweak**, **BB** and Hidden. **Control** also toggles **Root**, even on rigs with no other control systems. Showing **Control** does not activate an inactive system. In Pose Mode the system eye hides its settings and bones. The header and sibling systems stay visible. Showing the system respects the current FK/IK mode and layer visibility. The collection eye controls the entire group and its bones. Reordering here does not reorder **META** or reparent bones.

The **Generated RIG** dot follows the active controller, including in a multi-selection. Selecting **Root** or a bone without a system keeps the previous dot. This does not change the **FK/IK** blend. **Tweak** and **BB** visibility is independent, but **Shot_Retarget** still bakes them together.

!!! video "Switching between FK and IK"
    A video tutorial will be added here.
