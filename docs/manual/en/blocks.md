# Bone Blocks

A block starts at a **META** bone. It drives that bone and descendants up to the next enabled block. For a leg, start **FK** + **IK** at the thigh, then add a separate block at the foot if its settings should differ.

- Disable a **Bone Block** to inherit from the nearest enabled ancestor. Without one there is no inherited setup.
- Disable a **Collection Block** to exclude its nested blocks. Collections organize the list; moving a row does not reparent the skeleton.
- **Collection Block** above the list chooses the destination for new entries. Use the horizontal arrows to nest or lift entries and vertical arrows to reorder. Right-click for first/last and collection colors.
- Search includes collapsed branches. Try `Spine.*`. Sorting changes the view, not generation order.

## Shortcuts over the sidebar

| Key | Action |
| --- | --- |
| B / Ctrl+B | Add blocks to selected **META** bones / use the copied block settings. |
| C | Add a **Collection Block**. |
| R / Alt+A | Rename / deselect a row. |
| Ctrl+C / Ctrl+V | Copy / paste the selected block over its list. Text fields keep normal clipboard behavior. |
| X / Ctrl+X | Remove (including nested entries) / dissolve a collection but keep its contents. |
| S | Switch **META** and **RIG**; over Shot_Retarget, switch **RIG** and **TARGET**. |

## Bone Shapes

Choose a widget **Collection**, object, color theme and **Scale** per control type. **None** keeps the color without a custom object. In **META** Edit or Pose Mode, select bones and hold **Alt** while clicking, dragging or confirming a numeric value to edit compatible blocks together. Check [overrides](deform.md) if a shape does not change.
