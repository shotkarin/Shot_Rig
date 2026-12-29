# Controls and snapping

## Choose a system on META

| System | Use it for |
| --- | --- |
| **FK** | Rotate links from parent to child. To move a joint, select the child control and press **G**. Translation is independent of **IK Stretch** and **Connected**. Check **Location** locks on **META**. |
| **IK** | Place an end target and guide the bend with the pole. Start with a bent limb. |
| **Spline IK** | Bend a chain along a curve. **Middle Controls** counts intermediate controls. At zero (**No Middle**), both ends remain. |
| **Simple Control** | Independent **CTRL** instead of an **FK**, **IK** or spline system. Turn off all three systems first. |

## Change systems without a jump

A **system button** changes the active system. A **magnet** first matches the destination controls to the current pose. From **FK**, click the magnet **under IK** to keep the hand in place. Check the match percentage in **Info**. At a blended slider position no single source is active, so there is no magnet. For a sequence use [Shot_Retarget → RIG Controls Bake](bake.md).

When switching **IK → FK**, the magnet also transfers chain stretch. Leave **Scale** unlocked on the **FK** controls when using **IK Stretch**. You can leave **FK Dynamics** on: simulation resumes from the matched pose. If **IK Stretch** or **IK Rotation** stopped responding after you added **FK** to an older **IK** system, run **Generate RIG** to rebuild the drivers.

When switching **FK → IK**, the magnet checks whether the existing **IK** target and pole already reproduce the chain and foot pose. If so, they stay in place even when the target is out of reach. If you edited only the toes, the magnet matches them separately. Changing the leg or foot pose triggers the usual target and pole fit. The magnet does not reset **Foot Roll**.

For **FK → SPL** and **IK → SPL**, the magnet fits the curve points and handle directions to the pose. **SPL → FK** measures each link between its endpoints even when **IK Stretch** is off. Unlock **Scale** on the **FK** controls to transfer length. For **SPL → IK**, check the intermediate joints: one **IK** target cannot always reproduce every bend in the curve. Without **IK Stretch**, targets beyond the chain length are out of reach.

- **IK Stretch** lets the chain reach beyond its normal length. **IK Rotation** follows target rotation at the end of the chain. For a change on frame 20, key the off state on 19 first.
- **Insert Key** records panel properties such as system, parent, influence, stretch and custom properties. Key control transforms separately.
- **Delete Key** removes keys for those same properties only at the current frame in the active **Action** slot. It leaves location, rotation and scale keys, other frames and other slots untouched.
- **Visibility** groups Control, **Deform**, **Tweak**, **BB** and Hidden. **Control** also toggles **Root**, even on rigs with no other control systems. Showing **Control** does not activate an inactive system. In Pose Mode the system eye hides its settings and bones. The header and sibling systems stay visible. Showing the system respects the current FK/IK mode and layer visibility. The collection eye controls the entire group and its bones. Reordering here does not reorder **META** or reparent bones.

In **FK**, key **Location**, **Rotation** and **Scale** on the control itself. Blender interpolates each channel according to its curve in the **Graph Editor**. **IK Stretch** is an on/off switch for **IK**: its keys do not affect motion in **FK**. If the motion steps between poses, check whether the keys use **Constant** interpolation.

Moving a joint shared by two **Tweak** endpoints in the same chain reshapes both adjacent links.

For rigs built before **0.78.5**, save a backup and run **Generate RIG** once. The fast **Regenerate RIG** command does not rebuild constraints and drivers.

The **Generated RIG** dot follows the active controller, including in a multi-selection. Selecting **Root** or a bone without a system keeps the previous dot. This does not change the **FK/IK** blend. **Tweak** and **BB** visibility is independent, but **Shot_Retarget** still bakes them together.

!!! video "Switching between FK and IK"
    A video tutorial will be added here.

## IK Target Setup for Foot Roll { #snap-mapping }

Set up **IK Target Setup** on **META** to attach the **IK** goal to a foot roll mechanism on every build. The mechanism must already exist: the add-on does not create pivots or choose bend angles.

1. On the leg block, open **IK → IK Target Setup**. Set **IK Target Parent** to the **META** bone that should carry the **IK** goal. Use a **Simple Control** or a helper with **Deform**, **Tweak**, **FK**, **IK** and **Spline IK** off. Do not select a bone that depends on the leg it will drive.
2. If the roll also bends the toes, enable **FK** and **Rotation Compensation**. Set **Shared Control** to the toe master and **Rotation Source** to the roll control. Both must be **Simple Controls**. Pick the **META** names, without generated prefixes. You can leave the parent empty for compensation alone.
3. Check the **META** constraints. If a source is set, the shared control needs **Transformation** with rotation output or **Copy Rotation** from the source. Toe followers must read the shared control directly in **Local Space** or **Local Space (Owner Orientation)** in both systems. Set up separate links for the other leg.
4. Save a backup and click **Generate RIG**. Check the animation after [rebuilding](deform.md): changing a parent can change a trajectory. **Regenerate RIG** does not change parents or install drivers.

Generated drivers apply the original **Influence** in **IK** and disable the source contribution in **FK**. Preserved custom drivers take precedence; check their expressions if they work differently. To use the **META** constraints instead, turn off **Keep RIG Overrides → Constraints** on the shared control before generation. This also discards other manual constraint edits on that block.

Test by rolling the foot and rotating one toe independently. Use the magnets for **IK → FK → IK**. The common bend should stay on the shared control in **FK** without doubling on return to **IK**. To bake a range, include rotation in **Shot_Retarget**.

### Where the IK goal goes

After setting **IK Target Parent**, animate the mechanism control. The original **IK-…_Target.L** stays in the skeleton under **Hidden** inside its **IK** collection. The right side uses its own **.R** collection. Enable **Hidden** to inspect helpers. Rotation compensation without a parent leaves the original goal available in **IK**.

The target control and its assigned **Rotation Source** hide in **FK** and appear in **IK** or an **FK/IK** blend. The shared toe control stays available in both systems.

### When Rotation Source matters

**Rotation Source** identifies which constraints should get an **Influence** driver during **Generate RIG**. It does not turn snapping on or off. If **Constraints** preserves an existing custom driver, that driver works with either setting.

The difference appears on a fresh build. Suppose the roll constraint on **META** has influence 1. With a source, the generated driver changes the influence from 0 in **FK** to 1 in **IK**. Without a source or a custom driver, influence stays at 1 in both modes: rolling the foot still bends the toes in **FK**.

## Multiple controls and older rigs { #shared-rotation }

Click **+** next to **Rotation Compensation** for each additional **Shared Control**. Use **×** to remove an extra link. Assign each control only once.

Leave **Rotation Source** blank for an existing setup. Snapping uses the evaluated rotation without adding drivers. To retain a custom driver on **RIG**, enable **Keep RIG Overrides → Constraints** on its owner.

When loading an old **META** and **RIG** pair, compatible IK goal parents and shared controls migrate to the corresponding chain block. Check the fields before **Generate RIG**. Custom drivers are not automatically replaced.

The **IK** magnet accounts for the current **Foot Roll** contribution. If the desired bend is 31° and the mechanism already supplies 35°, the local channel reads −4°. The magnet leaves **Foot Roll** alone. If constraints or locks prevent a match, the usual visual fit handles the followers. Check **Info** for the result.

**Auto Key** records the shared control's rotation. For a range, include rotation when baking in **Shot_Retarget**. Plain system switches and **SPL** transitions do not apply this compensation.
