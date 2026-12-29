# Keyboard shortcuts

Press **N** in the 3D Viewport and move the pointer over the relevant sidebar tab. Over the viewport itself, Blender's shortcuts apply. If several **META/RIG** pairs are selected, keep only one selected.

**Ctrl+C and Ctrl+V depend on both the list and the selection.** Hover over the rows in the intended list. The operation uses the *selected* row, not necessarily the row under the pointer. Search and text fields retain text editing shortcuts. The copy and paste buttons **above** a list operate on the whole set.

## Shot_Rig · META

| Keys | Action in Bone Blocks |
| --- | --- |
| **B** | Add blocks to selected **META** bones without their own block. |
| **Ctrl+B** | Do the same using settings from a copied **Bone Block**. Does not overwrite existing blocks or accept a copied collection. |
| **C** | Create a collection inside the selected collection, beside the selected block, or at the top level if nothing is selected. |
| **H** / **Alt+H** | Collapse or expand the selected collection / all collections. If any collection is open, **Alt+H** closes all of them. |
| **Ctrl+↑** / **Ctrl+↓** | Reorder a row among its siblings. |
| **Ctrl+→** / **Ctrl+←** | Move into the collection immediately above / move up a level after the parent collection. |
| **R** | Rename a collection or block. Renaming a bone row also renames its **META** bone and related weight groups. Use **Generate RIG** to update control names. |
| **Alt+A** | Clear the active row and active bone while keeping the selected bones. Clicking blank list space also clears the row. |
| **Ctrl+C** / **Ctrl+V** | Copy a row / paste settings or mirror blocks as described below. |
| **X** | Remove the block from the list. Removing a collection also deletes **its contents**. The **META** bones remain. |
| **Ctrl+X** | Remove only the selected collection, moving its contents up one level. |
| **S** | Last **META** mode (**Edit** or **Pose**) ↔ **RIG** in **Pose**. On the **Shot_Rig** tab, this shortcut does not switch from **Object Mode**. |

When renaming, **Enter**, **Tab** or left-click confirm. **Esc** or right-click cancel. **Ctrl+A**, **Ctrl+C**, **Ctrl+X**, **Ctrl+V**, **Ctrl+Z** and **Ctrl+Shift+Z** edit text. **F2** remains Blender's own command.

## Copying and batch editing

- **Entire set.** Click **Copy Enabled Bone Blocks** above the source **META** list, then **Paste Bone Blocks** on the destination **META**. Enabled blocks and collections, including empty folders, retain their nesting, order, expanded state and icon colors. Disabled folders exclude their entire subtree. Bones and folders are matched by name separately, so pasting again updates matching entries. Missing bones are skipped and listed in **Info**.
- **Regular paste.** Copy a block and select a different existing block that is not its mirror. **Ctrl+V** applies settings while keeping the destination name and collection. For bones without blocks use **Ctrl+B**.
- **Mirror.** On the same **META**, copy a **.L** block and keep it selected or select its **.R** counterpart. **Ctrl+V** creates or updates the opposite block. The opposite bone must already exist. Within the same **META**, paste uses the current source settings, including edits made after **Ctrl+C**.
- **Collection.** To mirror on the same **META**, keep the copied collection selected. A missing required opposite bone stops the paste. A neutral collection without a side does not duplicate complete pairs.
- **Alt while editing.** In **Edit** or **Pose** on **META**, select bones with their own blocks. Hold **Alt** when clicking, dragging or confirming a number. Only applicable settings change. For instance, **Bone Shapes → Scale** requires an assigned shape of the relevant type. Shape object and color choices are not copied this way.

## Shot_Rig · Generated RIG

In Pose Mode, select a controller to mark its system with the selection dot. You can also select a header manually. It stays selected until you pick another controller with a system. Check the dot before moving a block. **Ctrl+↑/↓** changes order and **Ctrl+←/→** changes nesting. **H** hides or shows the selected group's contents and **Alt+H** affects all groups. **Alt+A** clears the header selection. These layout changes do not reparent bones, reorder **META** or affect **Visibility** layers.

## Shot_Retarget · lists

Edit **Orientation Blocks** on **META** in **Edit Mode**, and **Retarget Blocks** on **RIG** in **Pose Mode**. In **Object Mode**, the active armature matters. Both lists are flat. There are no collection commands, **Ctrl+arrow** moves or **Ctrl+B** additions here.

| Keys | Action |
| --- | --- |
| **B** | On the receiving side, add entries for selected **META** bones or **RIG** controls. Existing entries are not duplicated. |
| **R** | Edit the row label. Bone names on both skeletons stay unchanged. |
| **Ctrl+C** / **Ctrl+V** | Copy a row and apply it to another existing row of the same type. The target name adapts for a mirrored bone. |
| **X** | Remove the active mapping. |
| **Alt+A** | Deselect the entry without removing it. |

**Orientation Blocks** transfer the enabled state and **TARGET** bone. **Retarget Blocks** transfer constraint settings, the assigned target and **Bake Channels**. If both lists are visible, the pointer determines which list receives **Ctrl+C** and **Ctrl+V**. Each has its own clipboard.

## Shot_Retarget · switching with S

| Condition | Where S takes you |
| --- | --- |
| No **TARGET** for this workflow | **META** in **Edit** ↔ **RIG** in **Pose**. You can also start in Object Mode. |
| Orientation **TARGET** assigned | **META** ↔ **TARGET** in **Edit**. |
| Motion **TARGET** assigned | **RIG** ↔ **TARGET** in **Pose**. |

When both routes share one **TARGET** in **Object Mode**, orientation is checked first. To choose a side explicitly, click **META** or **RIG** in the panel.

!!! warning "Returning from TARGET can change a mapping"
    Returning to **META** assigns the selected active **TARGET** edit bone to the active row. Returning to **RIG** assigns the active pose bone. To inspect the other skeleton without remapping, press **Alt+A** first and check that no row is active.

[Checking pairs and transferring motion](transfer.md) · [What Only Selected bakes](bake.md)
