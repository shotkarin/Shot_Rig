# Prepare for export

Select the working **RIG** and open **Shot_Retarget → Export Preview** below **RIG Controls Bake**. **Create Preview** creates a copy in the scene, not a file on disk. Check the animations on the copy, select it and choose **File → Export → Shot_Rig (.fbx)**. Direct export from **RIG** does not need a preview.

## Choose the range

Set **Start** and **End** in [RIG Controls Bake](bake.md) or click **Now**. Export preparation includes the evaluated motion from **NLA** tracks even if the active slot has no keys. **Only Selected** does not limit export.

## Skeleton and animations

The **EXPORT-** preview and FBX contain only **DEF** bones. **Root** stays on the working **RIG**. Its motion is baked into the top **DEF** of each chain, not a separate root-motion track. If the destination requires a single root, make sure all chains share a **DEF** ancestor.

For older previews with **Root**, run **Create Preview** on the working **RIG** again and use **Add Animation** for the remaining animations. The old copy is not modified.

**Create Preview** creates a separate **EXPORT** skeleton with the first animation. To add another animation, select a different Action on the working **RIG**, check **Export RIG** and click **Add Animation**. An animation with the same name and its corrective shapes are replaced without confirmation.

[Multiple animations on one skeleton](clips.md) · [FBX export and import](export.md)

!!! video "Preparing the export skeleton"
    A video tutorial will be added here.
