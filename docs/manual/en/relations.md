# Relations

Use **Relations** on the block bone. Its mode is not inherited by each child. One mode is active at a time; rebuild with **Generate RIG**.

| Mode | Scope |
| --- | --- |
| **Hide Children** | Hide descendant controls up to the next independent block. |
| **Only Children** | Hide the block bone's controls, keeping the children available. |
| **Remove Parent** | Detach generated controls of this block bone without detaching its **DEF**. |
| **Switch Parent** | Choose or blend parent spaces during animation. |

When hiding controls, enable **Deform** on the block and **Keep Deform Bones** under **Relations** if that portion must still deform the mesh.

## Why can't I select a parent?

**Parent-1** is read-only when the **META** bone already has a parent. **Parent-2** is always **Root**. Fill every additional field or remove empty ones. Do not select the block bone itself, repeat a parent or pick a bone that has no generated **ORG**. Check whether its collection is disabled.

## Example: an eye target

1. Set the block to **Simple Control** and enable **Switch Parent**.
2. **Parent-1** is the original parent, for example Head. Choose a **META** bone if there is no parent. **Parent-2** is **Root**.
3. **Add Parent** adds another space. Each chosen **META** parent must produce a usable **ORG** bone.
4. **Generate**. On **RIG** use Head to follow the head or **Root** to follow the whole character. The slider blends adjacent spaces. Use the magnet to preserve the visible pose on a switch.

**Switch Direction** reverses the generated controls without reversing the skin hierarchy.

## Shared Parent for independent branches

When two or more parentless **META** bones have the same **Head** position, **Generate RIG** gives them a single **CTRL-…_Parent**. Move or rotate it to pose the branches together, or use their own controls independently. The **META** hierarchy stays unchanged. The first **DEF** of each branch is parented directly to **Root**; subsequent segments stay in their own chain.

Any number of branches can share the joint. The control uses a branch not hidden by **Relations** when possible, preferring a bone without a side marker. If **Deform** is off or a hidden **DEF** is excluded at the start of a branch, the first deforming descendant attaches directly to **Root**.

Head-to-tail contact alone does not merge independent roots. **Remove Parent** opts a branch out. To update the hierarchy, use **Generate RIG**, not **Regenerate RIG**. Save a copy of the scene first if you animated the previous controls: the shared **Parent** may change its name.

!!! video "Switching parents without a jump"
    A video tutorial will be added here.
