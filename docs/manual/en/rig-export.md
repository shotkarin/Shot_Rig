# Prepare for export

Select the working **RIG** and open **Shot_Retarget → EXPORT Preview** below **RIG Controls Bake**. **Add EXPORT** creates a copy in the scene, not a file on disk. Check the animations on the copy, select it and choose **File → Export → Shot_Rig (.fbx)**. Direct export from **RIG** does not need a preview.

## Choose a destination

- **Add EXPORT** creates a new skeleton with the first animation and copies of supported meshes. Existing previews are left intact.
- **Add Animation to EXPORT** adds motion to the skeleton in the left **EXPORT** field. Leave it empty to find a single matching skeleton automatically. If there are several, choose one. An animation with the same name and its corrective shapes are replaced without confirmation.

## Choose the animation

Both buttons read **Action** and **Slot** to the right of **EXPORT**. You do not need to switch the working **RIG** to another animation.

| Action | Slot | Result |
| --- | --- | --- |
| Empty | Empty | Current **RIG** motion, including enabled **NLA** tracks, even if the active slot has no keys. |
| Selected | Empty | The active slot on the **RIG** if this is its current Action. Otherwise the only object slot is used. If several are possible, select one manually. |
| Selected | Selected | Only that slot of the chosen Action, without the working rig's **NLA** tracks. |

Choosing an **Action** excludes **NLA** even when the slot is chosen automatically. Changing or clearing **Action** resets **Slot**. A missing, renamed or incompatible slot stops the operation without replacing an animation. Clear **Action** to return to the current **RIG** motion.

## Choose the range

Set **Start** and **End** in [RIG Controls Bake](bake.md). The refresh icon next to **End** copies the current **RIG** range once. To follow the selected **Slot**, enable **Sync Length**: its range appears next to **EXPORT Preview**. **Only Selected** does not limit export.

## Skeleton and animations

The **EXPORT-** preview and FBX contain only **DEF** bones. **Root** stays on the working **RIG**. Its motion is baked into the top **DEF** of each chain, not a separate root-motion track. If the destination requires a single root, make sure all chains share a **DEF** ancestor.

For older previews with **Root**, run **Add EXPORT** on the working **RIG** again and use **Add Animation to EXPORT** for the remaining animations. The old copy is not modified.

[Multiple animations on one skeleton](clips.md) · [FBX export and import](export.md)

!!! video "Preparing the export skeleton"
    A video tutorial will be added here.
