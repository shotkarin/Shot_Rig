# Bone Block settings

On **META**, open **Shot_Rig → Bone Blocks** and click a bone row, not a collection. If a field is missing, check what enables it below. [How descendants inherit settings](blocks.md)

## Deformation and subdivision

| Setting | How to use it |
| --- | --- |
| **Deform** | Creates **DEF** bones to deform the mesh using vertex weights. A new block starts with the **META** bone's deform setting. Turning it off hides the subdivision settings. Turning it back on restores the previous segment and cut counts. |
| **BB-Segments** · 1–64 | Bending segments *inside* each deform bone. At 1 the bone is straight. Above 1 you get **BB** handles and **Automatic BB Angle**. Increase this for smoother bending without adding **DEF** bones. |
| **Automatic BB Angle** | Guides handle rotation as the chain moves. For a smooth joint, keep the parent relationship and align the parent's tail with the child's head on **META**. **Connected** can be off. A gap or a branch does not define a unique joint. To set tangents manually, turn it off and rotate the **BB** handles. |
| **Subdivide Bones** · 0–64 | Cuts per source bone. Three cuts produce four **ORG** and **DEF** segments per bone. **FK** and **IK** do not gain controls for each cut. **Spline IK** follows all segments and **Tweak** provides intermediate adjustment points. |
| **Weights** under **Subdivide Bones** | Appears when there are cuts. Raising the count from 0 turns it on automatically. Distributes the original weight across **DEF** segments while respecting locked groups. If you turn it off manually, changing 2 → 3 does not turn it back on. |

!!! tip "When do I need both settings?"
    For a smooth bend in one bone, increase **BB-Segments**. To move the middle by hand, add cuts and enable **Tweak**. For example, **Subdivide Bones** = 2 and **BB-Segments** = 4 produce three **DEF** bones with four bending segments each, not twelve bones.

## Relations and direction

**Relations** sets one mode at the start of the block. The initial mode is **Switch Parent**. Descendants do not get a separate copy of the mode.

- **Hide Children** hides descendant controls. **Only Children** hides the block bone's controls. With **Deform** on, enable **Keep Deform Bones** if the hidden part still needs to deform the mesh.
- **Remove Parent** unparents generated bones at the start of the block except **DEF**. **Switch Parent** lets you change parent space during animation. [Setting Parent-1, Parent-2 and Add Parent](relations.md)
- **Switch Direction** is independent of **Relations**. It reverses **ORG**, **CTRL**, **FK** and **IK** controls without reversing the **DEF** hierarchy. **Generate RIG** converts animated **META** poses to the new pivots. Where a reversed pelvis and spine share **CTRL-Hips_Parent**, that control follows the joint without applying the same rotation twice to its child.

## Hips to Root

With an active **Action** on **META** and a single root bone named **Hips** or **mixamorig:Hips**, **Hips to Root** appears below the generation buttons. It applies to the whole **META**, not individual blocks. Choose a mode before **Generate RIG**. The fast **Regenerate RIG** refresh does not rebake animation.

- **On** (default): **Root** receives horizontal pelvis displacement relative to the first frame, including lateral motion. Pelvis controls retain height and rotation.
- **Off**: pelvis controls retain the entire movement. Both modes preserve the original **META Action**.

For an in-place walk, go to the first frame and mute only the **Location** curves of **Root** in the **Graph Editor**. If Blender holds the last offset, select only **Root** and press **Alt+G** with **Auto Keying** off. Unmute the curves and change frames to restore travel. No separate **Root** bake is needed. **EXPORT** still includes the motion in the top **DEF** bones without adding a separate **Root** bone to the FBX.

## Control systems

| Setting | When to use it |
| --- | --- |
| **Tweak** | Fine adjustments on top of the main pose. Enables [**Tweak Dynamics**](dynamics.md) even without **FK** or **Deform**. |
| **Simple Control** | An independent **CTRL**. Turn off **FK**, **IK** and **Spline IK** first. Those three systems are unavailable while **Simple Control** is on. |
| **FK** | Forward kinematics: rotate links from base to tip. Enables **FK Dynamics** settings. |
| **IK** | Inverse kinematics: move the target and use the pole to guide the bend. A multi-bone chain cannot be perfectly straight. Give it a slight bend on **META** before generation. |
| **IK Target Setup** | Optional **IK** setting. Set a goal parent, rotation compensation or both. Off by default. [Foot Roll setup](controls.md#snap-mapping). |
| **IK Target Parent** | The **META** bone generating the **Simple Control** or mechanism-only **MCH** parent of the **IK** target. Takes precedence over a preserved manual parent. |
| **Rotation Compensation** | For blocks with both **FK** and **IK**. Accounts for the source contribution during snaps and rotation baking to avoid adding it twice. |
| **Shared Control** | The **Simple Control** that bends the followers of both systems together. |
| **Rotation Source** | An optional **Simple Control** driving the shared control through **Transformation** or **Copy Rotation**. |
| **Spline IK** | Shape the chain along a curve. **No Middle** (0) leaves two end controls named with the **SPL** prefix. **Middle Controls** sets the number of additional controls between them. |

You can combine **FK**, **IK** and **Spline IK** in one block and [switch on RIG](controls.md). **IK** and **FK Dynamics** require an unbranched chain. If the last common bone has multiple children, start a separate block on each branch.

## Dynamics and collisions

**FK Dynamics** adds inertia to **FK** rotations. Use **Generate RIG** to add or remove this mechanism. **Tweak Dynamics** moves **Tweak** points around a fixed base, including points created by subdivision. If those points already exist, **Regenerate RIG** is sufficient. The two systems have separate settings.

| Setting on META | Effect |
| --- | --- |
| **Stiffness** | Higher values pull the links back toward the animated pose more strongly. |
| **Damping** | Higher values stop oscillations sooner after motion stops. |
| **Gravity** | Pulls the chain down along world −Z regardless of rig orientation. |
| **Force Fields** | Response to supported fields. At 0 fields are ignored. Above 0, leave **Collection** empty for the entire view layer or restrict fields to a collection and its children. |
| **Collision** | Enables collisions. Leave **Collection** empty for meshes with **Physics → Collision** enabled in the current view layer. An explicit collection includes its meshes and subcollections even without Blender physics. Avoid meshes deformed by those same links. |
| **Radius** | Clearance from the mesh surface in world units. This is the initial value for each link, not the widget size. |

On **RIG**, **Influence** blends the animated pose with the simulation result. It does not set stiffness. Select a moving link to adjust its multiplier and, with collisions configured, its own **Radius**. [Force fields, radii and simulation limits](dynamics.md)

## Preserving manual edits

**Keep RIG Overrides** is off by default. When you enable it on a new block, all three categories are checked. Uncheck the ones you want to refresh from **META** on the next rebuild.

- **Constraints** — constraints and their drivers, the system name in **Generated RIG**, chain and link **Influence** and individual collision radii.
- **Bone Shapes** — display settings and bone collection assignments, including hidden collections.
- **Weights** — weights painted on **RIG** when **DEF** groups match. This protects the result, not the subdivision algorithm.

Back up the scene and turn off **Weights** protection before changing the subdivision layout. [When to use Generate or Regenerate](deform.md)

## Bone Shapes

Expand **Bone Shapes**. This edits the appearance, unlike the override checkbox of the same name. Only applicable rows appear: **FK**, **IK**, **SPL**, **Tweak**, **BB**, **CTRL**.

1. Choose a widget object **Collection**. With **None**, no custom shapes are assigned and the rows are hidden.
2. Select an object for the control type. **None** in a row disables just that shape. Color remains available, but **Scale** does not.
3. New blocks use **Theme 09** for **CTRL** and **Theme 07** for **SPL**. **Custom** exposes **Regular**, **Select** and **Active** colors.
4. **Scale** changes widget size uniformly, not bone length. To edit multiple blocks, [hold Alt while editing](shortcuts.md).

!!! video "Configuring a chain on META"
    A video tutorial will be added here.
