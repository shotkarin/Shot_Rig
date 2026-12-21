# Exporting multiple animations

One FBX file can contain a model and several animations. Each animation has its own frame range, while the skeleton and meshes are stored only once.

## Frame range

Under [Shot_Retarget](retarget.md) → **RIG Controls Bake**, set the first and last frames in **Start** and **End**. Click the refresh icon next to **End** to fill in the range once. Enable **Sync Length** to update the range when you switch animations.

With **Action** empty in **EXPORT Preview**, the range includes the active Action slot and enabled NLA strips, accounting for scale and repeats. If the slot has no keys, Shot_Rig bakes the motion from the NLA tracks.

## Prepare the animations

1. **First animation.** In [EXPORT Preview](rig-export.md), select an **Action** and, if needed, a **Slot**. Check the frame range. Enable **Automatic Mesh Correction** if needed. Click **Add EXPORT** to create an **EXPORT** skeleton with the first animation and copies of supported meshes.
2. **Additional animations.** Choose another **Action** or **Slot** in the same fields, check its range and click **Add Animation to EXPORT**. Repeat for each animation. If the scene has multiple export skeletons, select the destination in **EXPORT**. New animations use its correction and modifier settings.

!!! warning "Overwrite without confirmation"
    If an animation with the same name already exists, **Add Animation to EXPORT** replaces its animation keys and corrective shapes. Give the new animation a different name to keep both versions.

## Export to FBX

Select the prepared **EXPORT** skeleton and choose **File → Export → Shot_Rig (.fbx)**. Enable **All Export Actions** and **Include Meshes**. To export only the active animation, turn off **All Export Actions**. The bake panel’s **Only Selected** option does not limit export.

Corrective Shape Key names identify the mesh and animation. If a new animation requires additional shapes, export the model again with **Include Meshes** enabled. An animation-only file cannot transfer those shapes.

!!! video "Multiple animations on one skeleton"
    A video tutorial will be added here.
