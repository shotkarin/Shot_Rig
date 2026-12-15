# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig animation."""

import bpy
import math

def iter_action_channelbags(action, slot):
    if not action or not slot:
        return
    for layer in action.layers:
        for strip in layer.strips:
            if strip.type != "KEYFRAME":
                continue
            for channelbag in strip.channelbags:
                if channelbag.slot_handle == slot.handle:
                    yield channelbag

def iter_action_fcurves(action, slot=None):
    if not action:
        return

    legacy_fcurves = getattr(action, "fcurves", None)
    if legacy_fcurves is not None:
        for fcurve in legacy_fcurves:
            yield fcurve
        return

    layers = getattr(action, "layers", None)
    if layers is None:
        return

    slot_handle = getattr(slot, "handle", None) if slot else None
    for layer in layers:
        for strip in layer.strips:
            if strip.type != "KEYFRAME":
                continue
            for channelbag in strip.channelbags:
                if slot_handle is not None and channelbag.slot_handle != slot_handle:
                    continue
                for fcurve in channelbag.fcurves:
                    yield fcurve

def iter_action_fcurve_collections(action, slot=None):
    if not action:
        return

    legacy_fcurves = getattr(action, "fcurves", None)
    if legacy_fcurves is not None:
        yield legacy_fcurves
        return

    layers = getattr(action, "layers", None)
    if layers is None:
        return

    slot_handle = getattr(slot, "handle", None) if slot else None
    for layer in layers:
        for strip in layer.strips:
            if strip.type != "KEYFRAME":
                continue
            for channelbag in strip.channelbags:
                if slot_handle is not None and channelbag.slot_handle != slot_handle:
                    continue
                yield channelbag.fcurves

def animation_target_name(spec, target_controller_by_source):
    if spec["is_target"]:
        return target_controller_by_source.get(
            spec["source_name"],
            f"{_m_common.CTRL_PREFIX}{spec['name']}",
        )
    if spec.get("use_mch_only"):
        return f"{_m_common.MCH_PREFIX}{spec['name']}"
    if spec["use_fk"]:
        return _m_common.generated_bone_name(_m_common.FK_PREFIX, spec["name"])
    if spec["use_ik"]:
        return f"{_m_common.IK_PREFIX}{spec['name']}"
    if spec.get("use_spline_ik"):
        return f"{_m_common.SPL_PREFIX}{spec['name']}"
    return f"{_m_common.ORG_PREFIX}{spec['name']}"

def clear_generated_rig_action(rig_obj):
    animation_data = rig_obj.animation_data
    action = animation_data.action if animation_data else None
    if not action or not action.get("shot_rig_animation_copy"):
        return

    if animation_data.use_tweak_mode:
        animation_data.use_tweak_mode = False
    try:
        animation_data.action = None
    except AttributeError:
        return
    if action.users == 0:
        bpy.data.actions.remove(action)

def animation_bake_frames(action, slot, source_names):
    frames = set()
    minimum = math.inf
    maximum = -math.inf
    for channelbag in iter_action_channelbags(action, slot):
        for fcurve in channelbag.fcurves:
            match = _m_weights.POSE_BONE_PATH_PATTERN.search(fcurve.data_path)
            if match is None:
                continue
            source_name = match.group(1).replace(r"\"", '"').replace(r"\\", "\\")
            if source_name not in source_names:
                continue
            path_suffix = fcurve.data_path[match.end():].lstrip(".")
            property_name = path_suffix.split("[", 1)[0].split(".", 1)[0]
            if property_name not in _m_weights.POSE_BONE_TRANSFORM_PROPERTIES:
                continue
            for point in fcurve.keyframe_points:
                frame = float(point.co.x)
                frames.add(frame)
                minimum = min(minimum, frame)
                maximum = max(maximum, frame)

    if minimum == math.inf:
        return []
    frames.update(
        float(frame)
        for frame in range(math.floor(minimum), math.ceil(maximum) + 1)
    )
    return sorted(frames)

def spec_hierarchy_depth(spec, spec_by_source):
    depth = 0
    parent_name = spec.get("parent")
    visited = set()
    while parent_name and parent_name not in visited:
        visited.add(parent_name)
        parent_spec = spec_by_source.get(parent_name)
        if parent_spec is None:
            break
        depth += 1
        parent_name = parent_spec.get("parent")
    return depth

def bake_switched_meta_animation(
    meta_obj,
    rig_obj,
    source_action,
    source_slot,
    specs,
    bone_map,
):
    switched_specs = [
        spec
        for spec in specs
        if (
            spec.get("copy_animation")
            and spec.get("switch_direction")
            and spec["source_name"] in bone_map
        )
    ]
    if not switched_specs:
        return 0

    frames = animation_bake_frames(
        source_action,
        source_slot,
        {spec["source_name"] for spec in switched_specs},
    )
    if not frames:
        return 0

    spec_by_source = {
        spec["source_name"]: spec
        for spec in specs
    }
    switched_specs.sort(
        key=lambda spec: spec_hierarchy_depth(
            spec,
            spec_by_source,
        )
    )
    scene = bpy.context.scene
    original_frame = scene.frame_current
    original_subframe = scene.frame_subframe
    keyed_bones = set()

    try:
        for frame in frames:
            integer_frame = math.floor(frame)
            scene.frame_set(
                integer_frame,
                subframe=frame - integer_frame,
            )
            depsgraph = bpy.context.evaluated_depsgraph_get()
            evaluated_meta = meta_obj.evaluated_get(depsgraph)

            for spec in switched_specs:
                source_name = spec["source_name"]
                target_name = bone_map[source_name]
                source_pose = evaluated_meta.pose.bones.get(source_name)
                source_rest = meta_obj.data.bones.get(source_name)
                target_pose = rig_obj.pose.bones.get(target_name)
                target_rest = rig_obj.data.bones.get(target_name)
                if (
                    source_pose is None
                    or source_rest is None
                    or target_pose is None
                    or target_rest is None
                ):
                    continue

                pose_delta = (
                    source_pose.matrix
                    @ source_rest.matrix_local.inverted_safe()
                )
                target_pose.matrix = (
                    pose_delta
                    @ target_rest.matrix_local
                )
                target_pose.rotation_mode = "QUATERNION"
                target_pose.keyframe_insert(
                    data_path="location",
                    frame=frame,
                    group=target_name,
                )
                target_pose.keyframe_insert(
                    data_path="rotation_quaternion",
                    frame=frame,
                    group=target_name,
                )
                target_pose.keyframe_insert(
                    data_path="scale",
                    frame=frame,
                    group=target_name,
                )
                keyed_bones.add(target_name)
                bpy.context.view_layer.update()
    finally:
        scene.frame_set(original_frame, subframe=original_subframe)

    animation_data = rig_obj.animation_data
    action = animation_data.action if animation_data else None
    slot = animation_data.action_slot if animation_data else None
    if action and slot:
        for channelbag in iter_action_channelbags(action, slot):
            for fcurve in channelbag.fcurves:
                match = _m_weights.POSE_BONE_PATH_PATTERN.search(fcurve.data_path)
                if match is None:
                    continue
                bone_name = match.group(1).replace(r"\"", '"').replace(r"\\", "\\")
                if bone_name not in keyed_bones:
                    continue
                for point in fcurve.keyframe_points:
                    point.interpolation = "LINEAR"

    return len(keyed_bones)

def copy_meta_animation_to_rig(
    meta_obj,
    rig_obj,
    specs,
    target_controller_by_source,
):
    _m_common.delete_id_property(rig_obj, "shot_rig_animation_warning")

    animation_data = meta_obj.animation_data
    source_action = animation_data.action if animation_data else None
    source_slot = animation_data.action_slot if animation_data else None
    if source_action is None or source_slot is None:
        clear_generated_rig_action(rig_obj)
        return 0

    bone_map = {
        spec["source_name"]: animation_target_name(
            spec,
            target_controller_by_source,
        )
        for spec in specs
        if spec["copy_animation"]
    }
    source_specs = {
        spec["source_name"]: spec
        for spec in specs
        if spec["copy_animation"]
    }
    if not bone_map:
        clear_generated_rig_action(rig_obj)
        return 0

    copied_action = source_action.copy()
    copied_action.name = f"{rig_obj.name}_{source_action.name}"
    copied_action["shot_rig_animation_copy"] = True
    copied_action["shot_rig_source_action"] = source_action.name
    copied_slot = next(
        (
            slot
            for slot in copied_action.slots
            if slot.identifier == source_slot.identifier
        ),
        None,
    )
    if copied_slot is None:
        bpy.data.actions.remove(copied_action)
        return 0

    switched_source_names = {
        source_name
        for source_name, spec in source_specs.items()
        if spec.get("switch_direction")
    }
    copied_curves = 0
    for channelbag in iter_action_channelbags(copied_action, copied_slot):
        for fcurve in list(channelbag.fcurves):
            match = _m_weights.POSE_BONE_PATH_PATTERN.search(fcurve.data_path)
            if match is None:
                continue

            source_name = match.group(1).replace(r"\"", '"').replace(r"\\", "\\")
            destination_name = bone_map.get(source_name)
            if not destination_name:
                channelbag.fcurves.remove(fcurve)
                continue

            path_suffix = fcurve.data_path[match.end():].lstrip(".")
            property_name = path_suffix.split("[", 1)[0].split(".", 1)[0]
            if property_name in _m_weights.POSE_BONE_TRANSFORM_PROPERTIES:
                source_spec = source_specs[source_name]
                if source_name in switched_source_names:
                    channelbag.fcurves.remove(fcurve)
                    continue
                is_root_bone = source_spec.get("parent") is None
                allowed_properties = {
                    "rotation_euler",
                    "rotation_quaternion",
                    "rotation_axis_angle",
                }
                if is_root_bone:
                    allowed_properties.add("location")
                if property_name not in allowed_properties:
                    channelbag.fcurves.remove(fcurve)
                    continue

            escaped_name = bpy.utils.escape_identifier(destination_name)
            fcurve.data_path = (
                fcurve.data_path[:match.start()]
                + f'pose.bones["{escaped_name}"]'
                + fcurve.data_path[match.end():]
            )
            if fcurve.group and fcurve.group.name == source_name:
                fcurve.group.name = destination_name
            copied_curves += 1

    previous_action = None
    rig_animation = rig_obj.animation_data_create()
    if rig_animation.use_tweak_mode:
        rig_animation.use_tweak_mode = False
    if rig_animation.action:
        previous_action = rig_animation.action
    try:
        rig_animation.action = copied_action
        rig_animation.action_slot = copied_slot
    except (AttributeError, RuntimeError, TypeError, ValueError) as error:
        if copied_action.users == 0:
            bpy.data.actions.remove(copied_action)
        _m_common.set_id_property(
            rig_obj,
            "shot_rig_animation_warning",
            "Animation was not copied because Blender could not replace the "
            f"RIG Action: {error}"
        )
        return 0

    _m_common.delete_id_property(rig_obj, "shot_rig_animation_warning")

    baked_bones = bake_switched_meta_animation(
        meta_obj,
        rig_obj,
        source_action,
        source_slot,
        specs,
        bone_map,
    )
    if baked_bones:
        _m_common.set_id_property(rig_obj, "shot_rig_baked_animation_bones", baked_bones)
    elif "shot_rig_baked_animation_bones" in rig_obj:
        _m_common.delete_id_property(rig_obj, "shot_rig_baked_animation_bones")

    if (
        previous_action
        and previous_action != copied_action
        and previous_action.users == 0
        and previous_action.get("shot_rig_animation_copy")
    ):
        bpy.data.actions.remove(previous_action)

    return copied_curves


# Runtime dependencies are imported after definitions to break import cycles.
from . import common as _m_common
from . import weights as _m_weights

from .common import bl_info
