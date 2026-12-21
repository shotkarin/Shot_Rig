# Exporting multiple animations

One FBX file can contain a model and several animations. Each animation has its own frame range, while the skeleton and meshes are stored only once.

## Frame range

Under [Shot_Retarget](retarget.md) → **RIG Controls Bake**, set the first and last frames in **Start** and **End**. Click **Now** to fill in the range once. Enable **Sync Length** to update the range when you switch animations.

The range includes the active Action slot and enabled NLA strips, accounting for scale and repeats. If the slot has no keys, Shot_Rig bakes the motion from the NLA tracks.

## Prepare the animations

1. **First animation.** On the working **RIG**, select an Action and check the frame range. Enable **Automatic Mesh Correction** if needed. Click **Prepare Export Rig** to create an **EXPORT** skeleton with the first animation and copies of supported meshes.
2. **Additional animations.** On the same **RIG**, select the next Action, check its range and click **Add Export Action**. Repeat for each animation. If the scene has multiple export skeletons, select the destination in **Export Rig**. New animations use its correction and modifier settings.

!!! warning "Overwrite without confirmation"
    If an animation with the same name already exists, **Add Export Action** replaces its animation keys and corrective shapes. Give the new animation a different name to keep both versions.

## Export to FBX

Select the prepared **EXPORT** skeleton and choose **File → Export → Shot_Rig (.fbx)**. Enable **All Export Actions** and **Include Meshes**. To export only the active animation, turn off **All Export Actions**. The bake panel’s **Only Selected** option does not limit export.

Corrective Shape Key names identify the mesh and animation. If a new animation requires additional shapes, export the model again with **Include Meshes** enabled. An animation-only file cannot transfer those shapes.

!!! video "Multiple animations on one skeleton"
    A video tutorial will be added here.
