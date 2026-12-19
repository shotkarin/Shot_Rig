# Controls and snapping

## Choose a system on META

| System | Use it for |
| --- | --- |
| **FK** | Rotate links from parent to child. Check **Connected** on **META** if a location channel is locked. |
| **IK** | Place an end target and guide the bend with the pole. Start with a bent limb. |
| **Spline IK** | Bend a chain along a curve. **SPL** Controls counts intermediate controls only; 0 still creates two ends. |
| **Simple Control** | Independent **CTRL** instead of an **FK**, **IK** or spline system. A separate **CTRL** can be chosen as a pole. |

## Change systems without a jump

A **system button** changes the active system. A **magnet** first matches the destination controls to the current pose. From **FK**, click the magnet **under IK** to keep the hand in place. Check the match percentage in **Info**. At a blended slider position no single source is active, so there is no magnet. For a sequence use [Shot_Retarget → RIG Controls Bake](bake.md).

- **IK Stretch** lets the chain reach beyond its normal length. **IK Rotation** follows target rotation at the end of the chain. For a change on frame 20, key the off state on 19 first.
- **Insert Key** records panel properties such as system, parent, influence and stretch. Key the transforms of moving controls separately.
- **Visibility** groups Control, **Deform**, **Tweak & BB** and Hidden. **Control** also toggles **Root**, even on rigs with no other control systems. Showing **Control** does not activate an inactive system. The eye hides a panel block but leaves its header available. Reordering here does not reorder **META** or reparent bones.
