# Deformation and rebuilding

## What changes the mesh?

| **META** option | Result |
| --- | --- |
| **Deform** | Creates **DEF** bones for skinning. **ORG** carries the system result; **MCH** supplies internal mechanisms. |
| **BB-Segments** | Changes the bend resolution inside a B-Bone. Multiple segments create **BB** handles. |
| **Automatic BB Angle** | Guides handles using the active system. Coincident ends can form a smooth bend. It does not connect separated joints. |
| **Subdivide Bones** | Adds actual segments: 3 cuts produce 4 **DEF** bones. **FK** and **IK** keep their original control count. |
| **Weights** below Subdivide | Distributes the source weights across **DEF** segments. Locked groups are protected. |
| **Tweak** | Adds local adjustment points. Move one to reshape a joint; rotate **BB** handles for tangent control. **Tweak** can also serve as a non-deforming connector. |

Location is locked on **BBSH** (start) and **BBEH** (end) handles. Move **Tweak** to reposition the joint itself. If adjacent bones share a **Tweak** point, moving it affects both sides of the joint.

## Generate or Regenerate?

**Generate RIG** rebuilds structure, resets pose and shows Control. It picks the first available system in **FK** → **IK** → **SPL** order, Parent-1 and no **IK Stretch** or **IK Rotation**. Use it after changing hierarchy, subdivision or control systems.

**Regenerate RIG** updates compatible settings in place, keeping the pose and current modes where possible. It can update existing groups from **META** without rebuilding the skeleton. Follow **Info** if it requires **Generate**.

To prevent a control from scaling, lock **Scale** on its source bone in **META** Pose Mode and click **Regenerate RIG**. To allow scaling again, unlock the axes on **META** and repeat.

The same applies to **Location** and **Rotation** locks, including **W** and **4D**. **Keep RIG Overrides** does not protect these locks. The control keeps its rotation mode. If separate locks require splitting a shared **Simple Control**, use **Generate RIG**.

Blender's **Connected** keeps the child's head at the parent's tail. On **META** either setting works: with the same geometry and hierarchy, **Automatic BB Angle**, **BB-Segments** and **Subdivide Bones** give the same result. Turning off the flag keeps the parent. A gap or a branch may prevent the rig from identifying a unique shared joint.

## Keep RIG Overrides

Enable the master checkbox on **META**, then keep only the categories you need. These apply to both operations.

- **Constraints** retains compatible additions and edits, including edits to transferred constraints. For this block it also keeps the system name in **Generated RIG**, chain and link **Influence** and edited collision radii. Without protection, rebuilding restores the block name and default dynamics settings. Animation keys are not deleted. **Generate RIG** also preserves drivers on these constraints. Enable **Constraints** on the block that owns the constraint, not the block supplying the driver input. With **Constraints** off, the manual **RIG** driver is not carried over.
- **Bone Shapes** retains widgets, display, colors and manual Bone Collection assignments.
- **Weights** preserves existing **RIG** paint for matching **DEF** groups. Before changing the subdivision layout, back up the paint and turn protection off.

When switching between **META** and **RIG**, the temporary aggregate group lets you paint the total. Unchanged vertices retain their segment weights. Edited totals reuse the existing proportions where possible.

!!! video "Subdivision and preserving weights"
    A video tutorial will be added here.
