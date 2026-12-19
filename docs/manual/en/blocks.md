# Bone Blocks

Select the first bone of a chain on **META** and click **+** beside **Bone Blocks**. Select the bone row to open its [block settings](parameters.md). A chain that shares the same settings only needs one block.

## Where a block ends

A block covers its own bone and descendants up to the next enabled block in the **META** hierarchy. For example, enable **FK** and **IK** at the thigh. The shin inherits both systems. Add a separate **FK** block at the foot if it only needs **FK**. Do not add a block on the shin if it should stay in the thigh chain.

- Uncheck the foot **bone row**. The foot inherits the thigh settings again. Without an enabled ancestor there is nothing to inherit.
- Disable the **Collection Block** containing the foot block. This excludes the block and stops inheritance from the thigh at that boundary. An enabled block farther down the skeleton outside that collection starts its own chain.
- Collapse the collection with the triangle. This only changes the list display, not generation.

!!! note "Exception: Switch Direction"
    In a chain A → B → C, a block with **Switch Direction** on C can also cover B and A if they have no settings yet. The upward search stops at an enabled block or a bone excluded by a collection. It does not replace settings already inherited.

## Row icons

<img class="block-icons" src="img/block-icons.png" width="758" height="43" alt="Left: checkbox, triangle, collection, bone. Right: mirror, shapes, constraints, relations, weights.">

Numbers are for reference only. Only applicable icons appear on the right, so identify them by shape, not position.

| Icon | Meaning |
| --- | --- |
| <span class="bb-icon bb-enable" aria-hidden="true"></span>1 · Checkbox | The row's own enabled state. If a checked row is dimmed, check its parent collections. |
| <span class="bb-icon bb-fold" aria-hidden="true"></span>2 · Triangle | Right means collapsed, down means expanded. |
| <span class="bb-icon bb-folder" aria-hidden="true"></span>3 · Box | **Collection Block**. Its color identifies the group, not the controls. |
| <span class="bb-icon bb-bone" aria-hidden="true"></span>4 · Bone | **Bone Block**. The row name is linked to the **META** bone. |
| <span class="bb-icon bb-mirror" aria-hidden="true"></span>5 · Two halves | The opposite block has matching mirrored settings. This is a comparison, not live synchronization. |
| <span class="bb-icon bb-shapes" aria-hidden="true"></span>6 · Triangle with vertices | **Bone Shapes** — preserve widgets, colors and bone collection assignments. |
| <span class="bb-icon bb-constraints" aria-hidden="true"></span>7 · Bone with bracket | **Constraints** — preserve constraints, system name and dynamics overrides on **RIG**. |
| <span class="bb-icon bb-relations" aria-hidden="true"></span>8 · Linked squares | **Relations** — preserve a compatible manual **IK** target parent. |
| <span class="bb-icon bb-weights" aria-hidden="true"></span>9 · Grid of squares | **Weights** — preserve weights on **RIG** for matching **DEF** groups. |

Icons **6–9** reflect the **Keep RIG Overrides** checkboxes. They do not mean you have already edited the **RIG**. The weight icon does not indicate whether subdivision weight distribution is enabled.

## Organizing the list

The **Collection Block** field above the list sets the destination for new entries. Vertical arrows reorder siblings. Horizontal arrows change nesting. Right-click to move a row to the top or bottom or change a collection color. Moving rows does not reparent bones.

Search includes collapsed branches. Try `Spine.*`. Filtering hides indentation and sorting only changes the view. Clear the filter to see the hierarchy again.

[Creating, mirroring and editing with Alt](shortcuts.md) · [Block settings and bone shapes](parameters.md) · [Preserving edits on rebuild](deform.md)

!!! video "Inheritance and mirrored blocks"
    A video tutorial will be added here.
