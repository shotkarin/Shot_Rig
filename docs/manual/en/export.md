# FBX export and import

## One clip

Select the generated **RIG** in Object or Pose Mode. Choose **File → Export → Shot_Rig (.fbx)**. Set **Start**, **End** and **Export Scale**. Direct export removes its temporary scene copies. Use [Shot_Retarget](retarget.md) → [Prepare Export Rig](clips.md) for a persistent copy.

The skeleton contains the original **DEF** hierarchy under an unkeyed **Root**. **Root** movement goes into upper **DEF** bones, not a separate root-motion track. Animated movement of the armature object can still produce object tracks. There are no animator controls or extra B-Bone segment bones.

## When does the mesh matter?

| Option | What to expect |
| --- | --- |
| **Include Meshes** off | Bone animation only. No corrective geometry or morph curves. |
| **Include Meshes** on | Copies supported skinned meshes. Check **Info** for skipped bindings, existing Shape Keys or Preserve Volume. |
| **Automatic Mesh Correction** | Off by default. Enable when stretch, **Tweak** edits or curved B-Bones change the silhouette. Generates packed Shape Keys on affected meshes within the sampling budget. This increases file size. |

If you prepare a rig first, choose correction **before** preparing it. Compare the exported model with the source at the most stretched pose. Shape correction improves the mesh, not the joint animation.

## Why does the FBX contain only a skeleton?

**Include Meshes** adds only supported meshes. **Prepare Export Rig** uses the same checks. If **Info** reports **0 mesh copies**, work on a copy of the scene and prepare the rig again. Exporting an existing **EXPORT** rig does not look for meshes on the original **RIG**.

1. Check that the mesh is in the current **View Layer** and has exactly one viewport-enabled **Armature** modifier pointing to the **RIG**. Disabled modifiers do not even appear in the skipped mesh report.
2. Use **Vertex Groups** without a mask. Disable **Preserve Volume**, **Multi Modifier** and **Bone Envelopes**. Compare bent poses with the original, as changing the skinning method can affect the silhouette.
3. Check for **Shape Keys**, object constraints and animation data on the mesh object itself. Even an empty animation data block excludes the mesh. You can apply a constant shape to a mesh copy, but this will not preserve animated shape changes.
4. Other supported viewport modifiers are **Mirror** before **Armature** and **Subdivision Surface** after it. **Automatic Mesh Correction** runs after mesh selection and does not bypass these checks.

## Import check

In Object Mode choose **File → Import → Shot_Rig (.fbx)**. The importer keeps parents, turns off **Connected** on the imported skeleton and uses zero animation offset. Compare the first frame, extreme poses and contacts. Check morph import separately in your destination software.

!!! video "Exporting and checking an FBX"
    A video tutorial will be added here.
