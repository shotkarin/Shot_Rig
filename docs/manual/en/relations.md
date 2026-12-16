# Relations

Use **Relations** on the block bone. Its mode is not inherited by each child. One mode is active at a time; rebuild with **Generate RIG**.

| Mode | Scope |
| --- | --- |
| **Hide Children** | Hide descendant controls up to the next independent block. |
| **Only Children** | Hide the block bone's controls, keeping the children available. |
| **Remove Parent** | Detach generated controls of this block bone without detaching its **DEF**. |
| **Switch Parent** | Choose or blend parent spaces during animation. |

When hiding controls, enable **Deform** on the block and **Keep Deform Bones** under **Relations** if that portion must still deform the mesh.

## Example: an eye target

1. Set the block to **Simple Control** and enable **Switch Parent**.
2. **Parent-1** is the original parent, for example Head. Choose a **META** bone if there is no parent. **Parent-2** is **Root**.
3. **Add Parent** adds another space. Each chosen **META** parent must produce a usable **ORG** bone.
4. **Generate**. On **RIG** use Head to follow the head or **Root** to follow the whole character. The slider blends adjacent spaces. Use the magnet to preserve the visible pose on a switch.

**Switch Direction** reverses generated control direction, not skin hierarchy. Meeting endpoints can share a parent control, as at a reversed pelvis and spine. Separate parentless branches alone do not require a shared control.
