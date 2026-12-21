# Prepare for export

Select the working **RIG** and open **Shot_Retarget → Export Preview** below **RIG Controls Bake**. **Create Preview** creates a copy in the scene, not a file on disk. Check the animations on the copy, select it and choose **File → Export → Shot_Rig (.fbx)**. Direct export from **RIG** does not need a preview.

## Choose the range

Set **Start** and **End** in [RIG Controls Bake](bake.md) or click **Now**. Export preparation includes the evaluated motion from **NLA** tracks even if the active slot has no keys. **Only Selected** does not limit export.

## Skeleton and animations

The **EXPORT-** copy mirrors the FBX hierarchy. **Root** is hidden in the viewport but remains the common parent of the top-level **DEF** bones. It has no keys: motion from the working **RIG**'s **Root** is already baked into **DEF** animation.

**Create Preview** creates a separate **EXPORT** skeleton with the first animation. To add another animation, select a different Action on the working **RIG**, check **Export RIG** and click **Add Animation**. An animation with the same name and its corrective shapes are replaced without confirmation.

[Multiple animations on one skeleton](clips.md) · [FBX export and import](export.md)

!!! video "Preparing the export skeleton"
    A video tutorial will be added here.
