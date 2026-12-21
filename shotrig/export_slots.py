# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Named clips on a shared export skeleton and its corrective meshes."""

from contextlib import ExitStack, contextmanager
import re

import bpy
import numpy as np

from . import animation, common, dynamics, export_skin, localization, posing, retarget

CORRECTION = "shot_rig_export_correction"
SOURCE_MESH = "shot_rig_export_mesh"
CLIP_INDEX = "shot_rig_export_clip"
OWNER = "shot_rig_export_owner"
ACTIONS = "shot_rig_export_actions"
OBJECT_PATHS = {"location", "rotation_quaternion", "rotation_euler", "scale"}
UNSAFE_CORRECTION = "Cannot safely identify the corrective shapes. Prepare a new export rig."


def clip_name(rig):
    anim = rig.animation_data
    if not anim or not anim.action:
        return rig.name
    slot = anim.action_slot
    # Blender reuses the last slot label even for a newly keyed Action.
    # A deliberately named single-clip Action (Walk, Jump) takes precedence.
    if (slot and slot.name_display not in {rig.name, "Slot", "Legacy Slot"}
            and (len(anim.action.slots) > 1 or anim.action.name.startswith(rig.name + "Action"))):
        return slot.name_display
    return anim.action.name


def assign_clip(anim, action, slot):
    # Blender does not auto-select a unique slot when the previous Action
    # had a different slot identifier.
    anim.action = action
    if action:
        anim.action_slot = slot


def source_action_poll(rig, action):
    return any(slot.target_id_type == 'OBJECT' for slot in action.slots)


def source_action_changed(rig, _context):
    rig.shot_rig_export_slot = ""


def source_slot_search(rig, _context, _edit_text):
    action = rig.shot_rig_export_action
    return [s.name_display for s in action.slots if s.target_id_type == 'OBJECT'] if action else []


def preview_slot(rig):
    action, name = rig.shot_rig_export_action, rig.shot_rig_export_slot
    if not action:
        if name:
            raise ValueError("Choose an Action before choosing a Slot.")
        return None
    slots = [s for s in action.slots if s.target_id_type == 'OBJECT']
    if name:
        for slot in slots:
            if slot.name_display == name:
                return slot
        raise ValueError("The chosen Slot is missing or incompatible. Select a Slot again.")
    if not slots:
        raise ValueError("The chosen Action has no object Slot.")
    anim = rig.animation_data
    if anim and anim.action == action and anim.action_slot in slots:
        return anim.action_slot
    if len(slots) == 1:
        return slots[0]
    raise ValueError("This Action has several object slots. Choose a Slot.")


def _save_channels(rig, action, slot, restore):
    # Switching back only restores channels keyed by the original Action.
    # Also restore sparse pose, object and custom-property channels.
    seen = set()
    for curve in retarget._playable_curves(action, slot):
        path = curve.data_path
        if path in seen:
            continue
        try:
            value = rig.path_resolve(path)
        except ValueError:
            continue
        if hasattr(value, '__len__') and not isinstance(value, str):
            value = tuple(value)
        custom = re.search(r'\["((?:[^"\\]|\\.)*)"\]$', path)
        if custom:
            owner_path = path[:custom.start()]
            owner = rig.path_resolve(owner_path) if owner_path else rig
            restore.callback(owner.__setitem__, bpy.utils.unescape_identifier(custom[1]), value)
        else:
            owner_path, _, prop = path.rpartition(".")
            owner = rig.path_resolve(owner_path) if owner_path else rig
            if not prop.isidentifier() or owner.is_property_readonly(prop):
                continue
            restore.callback(setattr, owner, prop, value)
        seen.add(path)
    if not seen:
        raise ValueError("The chosen Slot has no playable channels on this RIG.")


@contextmanager
def preview_source(context, rig):
    """Evaluate an explicitly chosen source without editing the working animation."""
    slot = preview_slot(rig)
    if slot is None:
        yield posing.retarget_frame_range(context, rig)
        return
    action = rig.shot_rig_export_action
    if any(action in obj[ACTIONS].values() for obj in context.scene.objects if ACTIONS in obj):
        raise ValueError("Choose a source Action, not a baked EXPORT Action.")
    original = rig.animation_data
    if original and original.use_tweak_mode:
        raise ValueError("Exit NLA Tweak Mode on the RIG first.")
    scene = context.scene
    frame, subframe = scene.frame_current, scene.frame_subframe
    with ExitStack() as restore:
        _save_channels(rig, action, slot, restore)
        restore.callback(scene.frame_set, frame, subframe=subframe)
        restore.callback(dynamics.restart, rig)
        anim = rig.animation_data_create()
        if original is None:
            restore.callback(rig.animation_data_clear)
        else:
            for prop in ("last_slot_identifier", "use_nla", "action_blend_type", "action_influence"):
                restore.callback(setattr, anim, prop, getattr(anim, prop))
            restore.callback(assign_clip, anim, anim.action, anim.action_slot)
        anim.use_nla = False
        anim.action_blend_type = 'REPLACE'
        anim.action_influence = 1.0
        assign_clip(anim, action, slot)
        yield posing.retarget_frame_range(context, rig)


def export_clips(output):
    """Keep inactive Actions alive across save/load without playing NLA strips."""
    if ACTIONS not in output:
        action = output.animation_data.action  # 0.66: all clips lived on one Action.
        clips = [(action, s) for s in action.slots if s.target_id_type == 'OBJECT' and
                 any(f.data_path.startswith("pose.bones[") and f.keyframe_points
                     for f in animation.iter_action_fcurves(action, s))]
        if not clips:
            raise ValueError("The export slot has no bone animation.")
        return clips
    result = []
    for action in output[ACTIONS].values():
        if action is None:
            continue
        if len(action.slots) != 1 or action.slots[0].target_id_type != 'OBJECT':
            raise ValueError("Each export Action must have one object slot.")
        result.append((action, action.slots[0]))
    if not result or len({s.name_display for _, s in result}) != len(result):
        raise ValueError("Export Actions need unique animation names.")
    return result


def active_clip(output):
    anim = output.animation_data
    for action, slot in export_clips(output):
        if action == anim.action and (slot == anim.action_slot or len(action.slots) == 1):
            return action, slot
    raise ValueError("Select an Action belonging to this export rig.")


def _split_legacy_actions(output, undo):
    # Copy first: old files must remain usable if any validation or bake fails.
    clips = export_clips(output)
    if CORRECTION not in output or not clips:
        raise ValueError("Use Add EXPORT first.")
    output[ACTIONS] = {}
    undo.callback(output.__delitem__, ACTIONS)
    for i, (action, slot) in enumerate(clips):
        copy = action.copy()
        undo.callback(bpy.data.actions.remove, copy)
        copy.name = slot.name_display
        copy.use_fake_user = False
        for other in list(copy.slots):
            if other.name_display != slot.name_display:
                copy.slots.remove(other)
        output[ACTIONS][str(i)] = copy


def prepared(obj):
    return bool(obj and obj.type == "ARMATURE" and obj.name.startswith("EXPORT-")
                and any(OWNER in c for c in obj.users_collection)
                and obj.animation_data and (ACTIONS in obj or
                    (obj.animation_data.action and obj.animation_data.action_slot)))


def target_poll(rig, obj):
    owner = rig.get(common.PAIR_UID_KEY) or rig.name
    return (prepared(obj) and obj != rig and common.id_data_is_editable(obj)
            and any(c.get(OWNER) == owner for c in obj.users_collection))


def target_for(context, rig):
    selected = rig.shot_rig_export_target
    if selected:
        if selected.name not in context.scene.objects or not target_poll(rig, selected):
            raise ValueError("Select an export rig belonging to this RIG.")
        return selected
    targets = [obj for obj in context.scene.objects if target_poll(rig, obj)]
    if not targets:
        raise ValueError("Use Add EXPORT first.")
    if len(targets) > 1:
        raise ValueError("Select the export rig that should receive this animation.")
    return targets[0]


def bound_meshes(scene, output):
    return tuple(obj for obj in scene.objects if obj.type == "MESH" and
                 any(m.type == "ARMATURE" and m.object == output for m in obj.modifiers))


def slot_range(action, slot):
    ranges = [fc.range() for fc in animation.iter_action_fcurves(action, slot)
              if fc.data_path.startswith("pose.bones[") and fc.keyframe_points]
    if not ranges:
        raise ValueError("The export slot has no bone animation.")
    return int(min(r[0] for r in ranges)), int(max(r[1] for r in ranges))


def object_motion(action, slot):
    return any(fc.data_path in OBJECT_PATHS for fc in animation.iter_action_fcurves(action, slot))


def check_target(output, bones):
    anim = output.animation_data
    if anim.use_tweak_mode:
        raise ValueError("Exit NLA Tweak Mode on the export rig first.")
    for action, slot in export_clips(output):
        if ACTIONS not in output:
            continue  # Old shared Actions are copied, not edited.
        strips = sum(s.action == action for t in anim.nla_tracks for s in t.strips)
        expected = 1 + int(action == anim.action) + int(action.use_fake_user) + strips
        if action.library or action.users > expected:
            raise ValueError("Choose an editable export Action used by one rig.")
    if len(output.data.bones) != len(bones):
        raise ValueError("Skeleton changed. Use Add EXPORT again.")
    for name, spec in bones.items():
        bone = output.data.bones.get(name)
        if (not bone or (bone.parent.name if bone.parent else None) != spec.parent
                or abs(bone.length - spec.length) > 1e-5
                or not np.allclose(bone.matrix_local, spec.rest, atol=1e-5, rtol=1e-6)):
            raise ValueError("Skeleton changed. Use Add EXPORT again.")


def _copy_curve(curve, owner, path, undo):
    data = owner.animation_data
    new = data.action.fcurve_ensure_for_datablock(
        owner, path, index=curve.array_index, group_name=curve.group.name if curve.group else "")
    bag = next(animation.iter_action_channelbags(data.action, data.action_slot))
    undo.callback(bag.fcurves.remove, new)
    points = curve.keyframe_points
    coords = np.empty(len(points) * 2, dtype=np.float32)
    points.foreach_get("co", coords)
    new.keyframe_points.add(len(points))
    new.keyframe_points.foreach_set("co", coords)
    for p in new.keyframe_points:
        p.interpolation = 'LINEAR'
    new.update()


def _restore_static_placement(output, source, undo):
    """Unkeyed channels keep the last evaluated value when switching slots.

    Only a mix of moving and stationary clips needs a single reset sample.
    Never key an armature shared exclusively by stationary clips.
    """
    anim = output.animation_data
    active = anim.action, anim.action_slot
    clips = export_clips(output)
    static = [(a, s) for a, s in clips if not object_motion(a, s)]
    if not static or len(static) == len(clips):
        return
    try:
        for action, slot in static:
            owner = source if (action, slot) == active else output
            assign_clip(anim, action, slot)
            first, _ = slot_range(action, slot)
            bag = next(animation.iter_action_channelbags(action, slot))
            for path in ("location", "rotation_quaternion", "scale"):
                for i, value in enumerate(getattr(owner, path)):
                    fc = action.fcurve_ensure_for_datablock(output, path, index=i, group_name="Object")
                    undo.callback(bag.fcurves.remove, fc)
                    fc.keyframe_points.insert(first, value)
    finally:
        assign_clip(anim, *active)


def _add_clip_selector(output, undo):
    # Slot handles are large integers; driver variables lose precision on
    # adjacent handles. Key a small stable index instead, only for morph rigs.
    anim = output.animation_data
    active = anim.action, anim.action_slot
    path = f'["{CLIP_INDEX}"]'
    if CLIP_INDEX not in output:
        output[CLIP_INDEX] = 0
        undo.callback(output.__delitem__, CLIP_INDEX)
    used = set()
    for action, slot in export_clips(output):
        if (action, slot) == active:
            continue
        curve = next((f for f in animation.iter_action_fcurves(action, slot) if f.data_path == path), None)
        if curve:
            used.add(int(curve.keyframe_points[0].co.y))
        else:
            assign_clip(anim, action, slot)
            curve = action.fcurve_ensure_for_datablock(output, path, group_name="Mesh Correctives")
            undo.callback(next(animation.iter_action_channelbags(action, slot)).fcurves.remove, curve)
            curve.keyframe_points.insert(slot_range(action, slot)[0], 0.)
            used.add(0)
    assign_clip(anim, *active)
    index = next(i for i in range(len(used) + 1) if i not in used)
    curve = anim.action.fcurve_ensure_for_datablock(output, path, group_name="Mesh Correctives")
    undo.callback(next(animation.iter_action_channelbags(*active)).fcurves.remove, curve)
    curve.keyframe_points.insert(slot_range(*active)[0], float(index))
    return index


def _gate_shape(output, keys, block, index, undo):
    path = block.path_from_id("mute")
    if keys.animation_data.drivers.find(path):
        return
    driver = keys.driver_add(path).driver
    undo.callback(keys.driver_remove, path)
    var = driver.variables.new()
    var.name = "clip"
    var.type = "SINGLE_PROP"
    var.targets[0].id = output
    var.targets[0].data_path = f'["{CLIP_INDEX}"]'
    driver.expression = f"clip != {index}"


def _pair_meshes(context, output, batch):
    meshes = bound_meshes(context.scene, output)
    targets = {mesh.get(SOURCE_MESH): mesh for mesh in meshes}
    if (batch.missing_shapes or len(meshes) != len(targets)
            or set(targets) != {mesh[SOURCE_MESH] for mesh in batch.meshes}):
        raise ValueError("Export meshes changed. Use Add EXPORT again.")
    pairs = []
    for source in batch.meshes:
        dest = targets[source[SOURCE_MESH]]
        if (dest.data.users != 1 or len(dest.data.vertices) != len(source.data.vertices)
                or not np.allclose(_coordinates(dest.data.vertices), _coordinates(source.data.vertices),
                                   atol=1e-6, rtol=1e-6)):
            raise ValueError("Export meshes changed. Use Add EXPORT again.")
        count = source.get(export_skin.SOURCE_KEYS, 0)
        if count != dest.get(export_skin.SOURCE_KEYS, 0):
            raise ValueError("Export meshes changed. Use Add EXPORT again.")
        if count:
            keys = dest.data.shape_keys
            if not keys or len(keys.key_blocks) <= count:
                raise ValueError("Export meshes changed. Use Add EXPORT again.")
            for a, b in zip(source.data.shape_keys.key_blocks[1:count+1], keys.key_blocks[1:count+1]):
                if a.name != b.name or not np.allclose(_coordinates(a.data), _coordinates(b.data), atol=1e-6, rtol=1e-6):
                    raise ValueError("Export meshes changed. Use Add EXPORT again.")
        pairs.append((source, dest))
    return pairs


def _coordinates(vertices):
    coords = np.empty(len(vertices) * 3, dtype=np.float32)
    vertices.foreach_get("co", coords)
    return coords


def corrective_blocks(mesh):
    keys = mesh.data.shape_keys
    return keys.key_blocks[1 + mesh.get(export_skin.SOURCE_KEYS, 0):] if keys else []


def _append_shapes(output, pairs, undo):
    if not any(corrective_blocks(src) or corrective_blocks(dst) for src, dst in pairs):
        return
    multi = len(export_clips(output)) > 1
    index = _add_clip_selector(output, undo) if multi else None
    used = {b.name.casefold() for _, mesh in pairs if mesh.data.shape_keys
            for b in list(mesh.data.shape_keys.key_blocks)[1:]}
    for source, mesh in pairs:
        keys = mesh.data.shape_keys
        if keys and multi:
            for block in corrective_blocks(mesh):
                if block.name.startswith("SRC-"):
                    _gate_shape(output, keys, block, 0, undo)
        source_keys = source.data.shape_keys
        if not corrective_blocks(source):
            continue
        if not keys:
            mesh.shape_key_add(name="Basis", from_mix=False)
            keys = mesh.data.shape_keys
            undo.callback(mesh.shape_key_clear)
        if not keys.animation_data or not keys.animation_data.action:
            anim = keys.animation_data_create()
            anim.action = bpy.data.actions.new(f"{output.name} - {mesh.name} - Correctives")
            undo.callback(bpy.data.actions.remove, anim.action)
        data = source_keys.animation_data
        curves = {c.data_path: c for c in animation.iter_action_fcurves(data.action, data.action_slot)}
        for src in corrective_blocks(source):
            if src.name.casefold() in used:
                raise ValueError("Corrective shape name conflict. Use a shorter animation name.")
            used.add(src.name.casefold())
            block = mesh.shape_key_add(name=src.name, from_mix=False)
            undo.callback(mesh.shape_key_remove, block)
            block.data.foreach_set("co", _coordinates(src.data))
            _copy_curve(curves[src.path_from_id("value")], keys, block.path_from_id("value"), undo)
            if multi:
                _gate_shape(output, keys, block, index, undo)


def _stage_replacement(output, slot, pairs, undo):
    """Free existing paths without deleting the slot, its handle or other clips.

    The old curves and shapes remain recoverable until all transfers succeed.
    Blender updates the value curve and mute driver when a shape is renamed.
    """
    action = output.animation_data.action
    path = f'["{CLIP_INDEX}"]'
    clips = export_clips(output)
    multi = len(clips) > 1
    retired_curves, retired_shapes = [], []
    index = None
    for bag in animation.iter_action_channelbags(action, slot):
        for curve in list(bag.fcurves):
            if curve.data_path == path:
                if len(curve.keyframe_points) != 1:
                    raise ValueError(UNSAFE_CORRECTION)
                index = int(curve.keyframe_points[0].co.y)
            undo.callback(setattr, curve, "data_path", curve.data_path)
            curve.data_path = f'[".shot_rig_replacing_{len(retired_curves)}"]'
            retired_curves.append((bag, curve))

    # Older exports can share index zero between several clips with no shapes.
    # Never retire a driven key if another slot can also enable it.
    other_indices = {int(fc.keyframe_points[0].co.y) for a, other in clips if a != action
                     for fc in animation.iter_action_fcurves(a, other)
                     if fc.data_path == path and fc.keyframe_points}
    for _, mesh in pairs:
        keys = mesh.data.shape_keys
        if not corrective_blocks(mesh):
            continue
        data = keys.animation_data
        if (not data or not data.action or data.action.library or not data.action_slot
                or data.action.users - int(data.action.use_fake_user) > 1):
            raise ValueError(UNSAFE_CORRECTION)
        values = {fc.data_path: (bag, fc)
                  for bag in animation.iter_action_channelbags(data.action, data.action_slot)
                  for fc in bag.fcurves}
        for block in corrective_blocks(mesh):
            if not block.name.startswith("SRC-"):
                continue
            driver = data.drivers.find(block.path_from_id("mute"))
            if multi:
                # The selector, not a possibly truncated animation name, owns the key.
                if not driver or index is None:
                    raise ValueError(UNSAFE_CORRECTION)
                var = driver.driver.variables.get("clip")
                if not var or var.targets[0].id != output or var.targets[0].data_path != path:
                    raise ValueError(UNSAFE_CORRECTION)
                if driver.driver.expression != f"clip != {index}":
                    if driver.driver.expression not in {f"clip != {i}" for i in other_indices}:
                        raise ValueError(UNSAFE_CORRECTION)
                    continue
                if index in other_indices:
                    raise ValueError(UNSAFE_CORRECTION)
            pair = values.get(block.path_from_id("value"))
            if not pair or not pair[1].group or pair[1].group.name != "Mesh Correctives":
                raise ValueError(UNSAFE_CORRECTION)
            retired_curves.append(pair)
            undo.callback(setattr, block, "name", block.name)
            block.name = ".Shot_Rig_Replaced"
            retired_shapes.append((mesh, block))
    return retired_curves, retired_shapes


def bake_export_action(context, rig, output, start, end):
    from . import export_rig
    name = clip_name(rig)
    check_target(output, export_rig.copy_source_bones(rig))
    correction = bool(output.get(CORRECTION, False))
    with_meshes = correction or any(m.get(export_skin.SOURCE_KEYS) for m in bound_meshes(context.scene, output))
    batch = export_rig.prepare_export_rig(context, rig, start, end, correct_mesh=correction,
                                          apply_modifiers=output.shot_rig_apply_modifiers,
                                          include_meshes=with_meshes, persistent=False)
    try:
        pairs = _pair_meshes(context, output, batch) if with_meshes else []
        src = batch.armature.animation_data
        anim = output.animation_data
        with ExitStack() as undo:
            if ACTIONS not in output:
                _split_legacy_actions(output, undo)
            clips = export_clips(output)
            match = next(((a, s) for a, s in clips if s.name_display == name), None)
            retired_curves, retired_shapes = [], []
            if match:
                action, slot = match
            else:
                action = bpy.data.actions.new(name)
                undo.callback(bpy.data.actions.remove, action)
                slot = action.slots.new("OBJECT", name)
                library = output[ACTIONS]
                key = str(max(map(int, library.keys()), default=-1) + 1)
                library[key] = action
                undo.callback(library.__delitem__, key)
            undo.callback(assign_clip, anim, anim.action, anim.action_slot)
            assign_clip(anim, action, slot)
            if match:
                retired_curves, retired_shapes = _stage_replacement(output, slot, pairs, undo)
            for curve in animation.iter_action_fcurves(src.action, src.action_slot):
                _copy_curve(curve, output, curve.data_path, undo)
            _restore_static_placement(output, batch.armature, undo)
            _append_shapes(output, pairs, undo)
            undo.pop_all()
        for bag, curve in retired_curves:
            bag.fcurves.remove(curve)
        for mesh, block in retired_shapes:
            mesh.shape_key_remove(block)
        if match and len(clips) == 1 and not object_motion(src.action, src.action_slot):
            output.matrix_world = batch.armature.matrix_world
        action.update_tag()
        output.update_tag()
        context.view_layer.update()
        return name, bool(match)
    finally:
        export_rig.discard_export_collection(batch.collection)


class SHOTRIG_OT_add_export_action(bpy.types.Operator):
    bl_idname = "shot_rig.add_export_action"
    bl_label = "Add Animation to EXPORT"
    bl_translation_context = localization.CONTEXT
    bl_description = "Add the selected Action or current RIG animation to EXPORT. Matching animations and corrective shapes are replaced without confirmation"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        from .export_rig import export_source
        return export_source(context) is not None

    def execute(self, context):
        from .export_rig import export_source
        rig = export_source(context)
        try:
            output = target_for(context, rig)
            with preview_source(context, rig) as bounds:
                clip, updated = bake_export_action(context, rig, output, *bounds)
        except (ValueError, RuntimeError, TypeError, KeyError, np.linalg.LinAlgError) as error:
            message = f"Export Action was not baked: {error}"
            common.set_status(context, message, True)
            retarget.set_retarget_status(rig, message, True)
            return {"CANCELLED"}
        rig.shot_rig_export_target = output
        message = (f"Updated export Action {clip} on {output.name}." if updated
                   else f"Added export Action {clip} to {output.name}.")
        common.set_status(context, message)
        retarget.set_retarget_status(rig, message)
        return {"FINISHED"}
