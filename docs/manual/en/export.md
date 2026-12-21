# FBX export and import

## One animation

Select the generated **RIG** in Object or Pose Mode. Choose **File → Export → Shot_Rig (.fbx)**. Set **Start**, **End** and **Export Scale**. Direct export removes its temporary scene copies. Use [Shot_Retarget](retarget.md) → [Prepare Export Rig](clips.md) for a persistent copy.

The skeleton contains the original **DEF** hierarchy under an unkeyed **Root**. **Root** movement goes into upper **DEF** bones, not a separate root-motion track. Animated movement of the armature object can still produce object tracks. There are no animator controls or extra B-Bone segment bones.

## When does the mesh matter?

| Option | What to expect |
| --- | --- |
| **Include Meshes** off | Bone animation only. No corrective geometry or morph curves. |
| **Include Meshes** on | Copies supported skinned meshes with relative Shape Keys. |
| **Automatic Mesh Correction** | Off by default. Enable when stretch, **Tweak** edits or curved B-Bones change the silhouette. Generates packed Shape Keys on affected meshes within the sampling budget. This increases file size. |

If you prepare a rig first, choose correction **before** preparing it. Compare the exported model with the source at the most stretched pose. Shape correction improves the mesh, not the joint animation.

## Shape Keys and Preserve Volume

Relative **Shape Keys** transfer even when correction is off. **Shot_Rig** samples their evaluated values for each frame of the export rig's **Action**. A driver controls each shape on the prepared mesh. FBX receives the animation curves. **Add Export Action** reuses the same shapes across animations. Run **Prepare Export Rig** again if you change the set of shapes or their geometry.

Leave **Preserve Volume** enabled on the source. The export copy uses linear skinning. If elbows, knees or twists lose volume, enable **Automatic Mesh Correction**. It compares both deformations with the original shapes active and adds separate **SRC-** correctives.

## What happens to modifiers?

Both options are available in **Shot_Retarget → RIG Export** and in the FBX export dialog with **Include Meshes**. Both default to off.

**Apply Modifiers** changes the geometry of the export copy. Shot_Rig evaluates the base mesh and each relative shape separately without freezing the **Armature** pose. It uses viewport-enabled **Subdivision Surface**, **Smooth** and **Multires** at viewport rather than render levels. More vertices mean more data for skin weights and each shape. For modifiers after **Armature**, enable **Automatic Mesh Correction**: subdividing before and after bending gives different results.

- With this option off, FBX receives the base mesh. An active **Mirror** before **Armature** is always baked to keep both sides. If the stack before **Armature** includes both **Mirror** and another active geometry modifier, enable **Apply Modifiers**.
- **Mirror** after **Armature**, adaptive subdivision and animated modifier settings are unsupported. If applying the stack changes topology between shapes, the mesh is skipped. Check **Info**.
- Choose the mode before **Prepare Export Rig**. **Add Export Action** reuses the prepared mode. To change the geometry, prepare a new **EXPORT** from the original **RIG**.

**Preserve Modifier Settings** embeds modifier order, names and supported settings captured at preparation time in the FBX itself. No sidecar is required. You can toggle this when exporting an existing **EXPORT**. For older copies without a snapshot, run **Prepare Export Rig** again.

**File → Import → Shot_Rig (.fbx)** enables **Restore Modifier Settings** by default. Baked modifiers return disabled in both viewport and render. Enabling them would apply the effect twice. Turn restoration off to inspect the actual FBX geometry. Standard FBX import does not rebuild the Shot_Rig stack.

!!! warning "Multires and linked data"
    Settings do not include sculpt displacements, external object references, drivers or separate vertex group masks. Restored subdivision is limited to four levels and an estimated 500,000 faces. Unbaked **Multires** gets display levels, not the full sculpt history. To transfer visible detail, enable **Multires** in the viewport and **Apply Modifiers**. Keep the original **.blend** for editing.

## Why does the FBX contain only a skeleton?

**Include Meshes** adds only supported meshes. **Prepare Export Rig** uses the same checks. If **Info** reports **0 mesh copies**, work on a copy of the scene and prepare the rig again. Exporting an existing **EXPORT** rig does not look for meshes on the original **RIG**.

1. Check **Info** for each skipped mesh and its reason. The mesh must be in the current **View Layer** with one viewport-enabled **Armature** pointing to the **RIG**. The **Multi Modifier** checkbox alone does not prevent export.
2. Use **Vertex Groups** without a mask on **Armature** and turn off **Bone Envelopes**. Parent the mesh to the **RIG** object or leave it unparented.
3. Check for absolute Shape Keys, object constraints and animated object transforms or modifier settings. Empty animation data and bone channels that do not affect the mesh are ignored.

## Import check

In Object Mode choose **File → Import → Shot_Rig (.fbx)**. The importer keeps parents, turns off **Connected** on the imported skeleton and uses zero animation offset. Compare the first frame, extreme poses and contacts. Check morph import separately in your destination software.

!!! video "Exporting and checking an FBX"
    A video tutorial will be added here.
