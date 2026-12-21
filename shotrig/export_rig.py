# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bake a separate export skeleton using transforms representable as FBX TRS."""

from contextlib import contextmanager
from dataclasses import dataclass

import bpy
import numpy as np
from mathutils import Matrix

from . import common, dynamics, export_corrections, export_skin, export_slots, localization, mechanics, pairing, posing, retarget, storage, visibility


TRS_TOLERANCE = 2e-6
EXPORT_COLLECTION_OWNER = export_slots.OWNER


@dataclass(frozen=True)
class ExportBone:
    name: str
    parent: str | None
    rest: Matrix
    length: float


@dataclass(frozen=True)
class ExportBatch:
    collection: bpy.types.Collection
    armature: bpy.types.Object
    take_name: str
    meshes: tuple
    shapes: int
    missing_meshes: list
    missing_shapes: list


def export_source(context):
    if context.mode not in {"OBJECT", "POSE"} or mechanics.generation_running():
        return None
    rig = pairing.get_context_armature(context)
    if rig and common.id_data_is_editable(rig) and storage.rig_has_runtime_rules(rig):
        if any(bone.use_deform and bone.name.startswith(common.DEF_PREFIX) for bone in rig.data.bones):
            return rig
    return None


def copy_source_bones(rig):
    included = {bone.name for bone in rig.data.bones if bone.use_deform and bone.name.startswith(common.DEF_PREFIX)}
    if not included:
        raise ValueError("The generated RIG has no deform bones to export.")
    root = rig.data.bones.get(common.ROOT_BONE_NAME)
    if not root:
        raise ValueError("The generated RIG has no Root bone. Run Generate RIG before export.")
    result = {root.name: ExportBone(root.name, None, root.matrix_local.copy(), root.length)}
    for bone in sorted((rig.data.bones[name] for name in included), key=lambda b: (len(b.parent_recursive), b.name)):
        parent = next((p.name for p in bone.parent_recursive if p.name in included), root.name)
        result[bone.name] = ExportBone(bone.name, parent, bone.matrix_local.copy(), bone.length)
    return result


def trs_error(matrix):
    candidate = Matrix.LocRotScale(*matrix.decompose())
    peak = max(1.0, *(abs(matrix[i][j]) for i in range(3) for j in range(3)))
    return max(abs(matrix[i][j] - candidate[i][j]) for i in range(3) for j in range(3)) / peak


def sample_export(rig, context, frames, bones, meshes, corrections):
    basis = {}
    objects = {}
    moving_mirrors = set()
    mirror_meshes = [item for item in meshes if item.mirror_bindings]
    # Root is a static rest transform. Its motion is already in the evaluated
    # DEF matrices. Fit top-level DEF directly in armature space as before.
    deform = [spec for spec in bones.values() if spec.name != common.ROOT_BONE_NAME]
    relatives = {spec.name: spec.rest if spec.parent == common.ROOT_BONE_NAME
                 else bones[spec.parent].rest.inverted() @ spec.rest for spec in deform}
    for index, frame in enumerate(frames):
        context.scene.frame_set(frame)
        depsgraph = context.evaluated_depsgraph_get()
        source = rig.evaluated_get(depsgraph)
        moving_mirrors.update(export_skin.moving_mirror_bindings(mirror_meshes, depsgraph, TRS_TOLERANCE))
        world = source.matrix_world.copy()
        if trs_error(world) > TRS_TOLERANCE:
            raise ValueError("The RIG object itself has shear. Remove the sheared object parent before export.")
        objects[frame] = world
        estimated = {}
        row = {}
        for spec in deform:
            parent = estimated.get(spec.parent)
            relative = relatives[spec.name]
            space = parent @ relative if parent is not None else relative
            # Use the already-fitted parent so the residual never accumulates
            # down the chain. Root motion is evaluated on the top-level DEF.
            row[spec.name] = posing.export_bone_channels(space.inverted() @ source.pose.bones[spec.name].matrix)
            estimated[spec.name] = space @ Matrix.LocRotScale(*row[spec.name])
        basis[frame] = row
        export_skin.sample_shapes(meshes, depsgraph)
        export_corrections.capture_reference(corrections, depsgraph, index)
    return basis, objects, moving_mirrors


def make_export_armature(context, output, bones):
    with context.temp_override(object=output, active_object=output):
        bpy.ops.object.mode_set(mode="EDIT")
        try:
            edit_bones = output.data.edit_bones
            for name, spec in bones.items():
                bone = edit_bones.new(name)
                bone.length = spec.length
                bone.matrix = spec.rest
                bone.length = spec.length
                bone.use_deform = name != common.ROOT_BONE_NAME
                bone.use_connect = False
                bone.inherit_scale = "FULL"

            for name, spec in bones.items():
                if spec.parent:
                    edit_bones[name].parent = edit_bones[spec.parent]
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")


def write_export_action(output, action_name, clip, samples, object_samples):
    action = bpy.data.actions.new(action_name)
    anim = output.animation_data_create()
    anim.action = action
    anim.action_slot = action.slots.new("OBJECT", clip)
    first = next(iter(object_samples.values()))
    output.rotation_mode = "QUATERNION"
    output.matrix_world = first
    moving = any(matrix != first for matrix in object_samples.values())
    curves = {}
    last_quaternion = {}

    def store(owner, frame, channels):
        identity = owner.name if owner != output else None
        location, rotation, scale = channels
        previous = last_quaternion.get(identity)
        if previous is not None and rotation.dot(previous) < 0:
            rotation.negate()
        last_quaternion[identity] = rotation
        owner.rotation_mode = "QUATERNION"
        for prop, values in (("location", location), ("rotation_quaternion", rotation), ("scale", scale)):
            path = owner.path_from_id(prop)
            for index, value in enumerate(values):
                curves.setdefault((path, index, identity), []).extend((frame, value))

    for frame, row in samples.items():
        if moving:
            store(output, frame, object_samples[frame].decompose())
        for name, channels in row.items():
            store(output.pose.bones[name], frame, channels)

    for (path, index, group), coords in curves.items():
        curve = action.fcurve_ensure_for_datablock(output, path, index=index, group_name=group or "Object")
        curve.keyframe_points.add(len(coords) // 2)
        curve.keyframe_points.foreach_set("co", coords)
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"
        curve.update()


def export_name(rig):
    return f"EXPORT-{pairing.get_base_name(rig.name)}"


def export_collection(scene, rig):
    owner = rig.get(common.PAIR_UID_KEY) or rig.name
    pending = list(scene.collection.children)
    while pending:
        collection = pending.pop()
        if collection.get(EXPORT_COLLECTION_OWNER) == owner:
            return collection
        pending.extend(collection.children)
    collection = bpy.data.collections.new(export_name(rig))
    collection[EXPORT_COLLECTION_OWNER] = owner
    scene.collection.children.link(collection)
    return collection


@contextmanager
def preserve_export_state(context, *, scene_range=False):
    scene = context.scene
    frame, subframe = scene.frame_current, scene.frame_subframe
    old_start, old_end = scene.frame_start, scene.frame_end
    active, mode = context.view_layer.objects.active, context.mode
    selection = tuple(context.selected_objects)
    try:
        yield
    finally:
        if scene_range:
            scene.frame_end = max(old_end, scene.frame_start)
            scene.frame_start = old_start
            scene.frame_end = old_end
        if active != context.view_layer.objects.active or set(selection) != set(context.selected_objects):
            visibility.switch_to_object_mode(context)
            for obj in tuple(context.selected_objects):
                obj.select_set(False)
            for obj in selection:
                obj.select_set(True)
            context.view_layer.objects.active = active
        if active and mode == "POSE" and context.mode != "POSE":
            bpy.ops.object.mode_set(mode="POSE")
        scene.frame_set(frame, subframe=subframe)


def discard_export_collection(collection):
    actions = set()
    for obj in list(collection.objects):
        data = obj.data
        keys = getattr(data, "shape_keys", None)
        for owner in (obj, keys):
            if owner and owner.animation_data and owner.animation_data.action:
                actions.add(owner.animation_data.action)
        bpy.data.objects.remove(obj, do_unlink=True)
        if data and not data.users:
            (bpy.data.armatures if isinstance(data, bpy.types.Armature) else bpy.data.meshes).remove(data)
    bpy.data.collections.remove(collection)
    for action in actions:
        if not action.users:
            bpy.data.actions.remove(action)


def prepare_export_rig(context, rig, start, end, *, correct_mesh=False, include_meshes=True, persistent=True,
                       apply_modifiers=False):
    if start > end:
        raise ValueError("Bake frame range is invalid.")
    scene = context.scene
    source_label = export_slots.clip_name(rig)
    collection = bpy.data.collections.new(".Shot_Rig_Export_Work")
    scene.collection.children.link(collection)
    try:
        with preserve_export_state(context):
            bones = copy_source_bones(rig)
            frames = range(start, end + 1)
            dynamics.restart(rig)
            scene.frame_set(start)
            meshes, skipped_meshes = export_skin.prepare_meshes(
                context, rig, collection, bones, apply_modifiers) if include_meshes else ([], [])
            with export_corrections.capture_meshes(meshes, len(frames), correct_mesh) as (captures, skipped_shapes):
                samples, object_samples, moving_mirrors = sample_export(
                    rig, context, frames, bones, meshes, captures)
                visibility.switch_to_object_mode(context)
                name = export_name(rig)
                armature = bpy.data.armatures.new(f"{name}_Data")
                output = bpy.data.objects.new(name, armature)
                collection.objects.link(output)
                visibility.select_active(context, output)
                make_export_armature(context, output, bones)
                write_export_action(output, source_label if persistent else ".Shot_Rig_Bake",
                                    source_label, samples, object_samples)
                bound = export_skin.bind_prepared_meshes(meshes, output, moving_mirrors, skipped_meshes, frames)
                for item in bound:
                    item.copy[export_slots.SOURCE_MESH] = item.source.name
                shape_count = export_corrections.bake_corrective_shapes(
                    context, output, frames, bound, captures, skipped_shapes, source_label,
                )
        destination = collection
        if persistent:
            # Keep the same static parent as FBX without drawing a control
            # that cannot be animated on this preview.
            output.data.bones[common.ROOT_BONE_NAME].hide = True
            output[export_slots.CORRECTION] = correct_mesh
            output.shot_rig_apply_modifiers = apply_modifiers
            output.shot_rig_preserve_modifier_settings = rig.shot_rig_preserve_modifier_settings
            output[export_slots.ACTIONS] = {"0": output.animation_data.action}
            destination = export_collection(scene, rig)
            for obj in tuple(collection.objects):
                destination.objects.link(obj)
            bpy.data.collections.remove(collection)
        return ExportBatch(destination, output, source_label, tuple(item.copy for item in bound),
                           shape_count, skipped_meshes, skipped_shapes)
    except Exception:
        discard_export_collection(collection)
        raise


def export_details(result, correct_mesh):
    details = []
    if correct_mesh:
        details.append(f"Corrective shape keys: {result.shapes}.")
    elif any(m.get(export_skin.LINEARIZED) for m in result.meshes):
        details.append("Preserve Volume converted to linear skinning. Enable Automatic Mesh Correction for closer deformation.")
    if any(mod.type == "MULTIRES" and mod.show_viewport for mesh in result.meshes for mod in mesh.modifiers):
        details.append("Multires sculpt data is not transferred. Enable Apply Modifiers to bake viewport detail.")
    for name, reason in result.missing_meshes:
        details.append(f"Skipped mesh {name}: {reason}")
    if result.missing_shapes:
        details.append(f"Mesh corrections not baked: {', '.join(result.missing_shapes)}.")
    return "".join(f"\nDetails: {line}" for line in details)


class SHOTRIG_OT_prepare_export_rig(bpy.types.Operator):
    bl_idname = "shot_rig.prepare_export_rig"
    bl_label = "Create Preview"
    bl_translation_context = localization.CONTEXT
    bl_description = "Preview the baked DEF animation and meshes in the scene without writing an FBX file"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return export_source(context) is not None

    def execute(self, context):
        rig = export_source(context)
        start, end = posing.retarget_frame_range(context, rig)
        try:
            correction = rig.shot_rig_export_shape_corrections
            result = prepare_export_rig(context, rig, start, end, correct_mesh=correction,
                                        apply_modifiers=rig.shot_rig_apply_modifiers)
        except (RuntimeError, ValueError, np.linalg.LinAlgError) as error:
            message = f"Export rig could not be prepared: {error}"
            common.set_status(context, message, True)
            retarget.set_retarget_status(rig, message, True)
            return {"CANCELLED"}
        output = result.armature
        rig.shot_rig_export_target = output
        bones, meshes = len(output.data.bones), len(result.meshes)
        message = f"Prepared export rig {output.name}: frames {start}-{end}, {bones} bones, {meshes} mesh copies."
        message += export_details(result, correction)
        if result.missing_meshes or result.missing_shapes:
            common.set_status(context, message, severity="WARNING")
        else:
            common.set_status(context, message)
        retarget.set_retarget_status(rig, message)
        return {"FINISHED"}
