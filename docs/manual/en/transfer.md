# Transfer motion from another skeleton

## Source and bone pairs

1. Select the **RIG** that should receive the animation. In **TARGET**, choose the **source** of the motion. This can be an imported **EXPORT** skeleton.
2. Click **Auto Retarget**. Review the bone pairs in **Retarget Blocks** and play back the motion. Fix mismatched names or disable the affected blocks. When transferring from **DEF** bones, check that keys or drivers do not switch the receiving chains out of **FK**.

## Channels and keyframes

1. Check the range and choose **Bake Channels** for each block. For a partial transfer, select the receiving bones on the **RIG** and enable **Only Selected**.
2. Click **Bake Retarget**. This writes keys to the **RIG** and disables the baked blocks. Compare the first frame, contact frames and last frame with the source.

## Bone orientation

Check bone orientation before baking. On **META** in Edit Mode, set the source in **TARGET**, review the pairs in **Orientation Blocks** and use **Normalize Orientation** if the roll needs adjusting. After changing rest bones, run **Generate RIG** and return to the transfer on the **RIG**.

!!! video "Mapping bones and transferring motion"
    A video tutorial will be added here.
