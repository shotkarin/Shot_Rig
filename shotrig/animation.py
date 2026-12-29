# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig animation."""

import bpy
import math
from itertools import chain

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

def rig_animation_channels(rig):
    """Only slots actually assigned to this rig, including nested NLA strips."""
    ad = rig.animation_data if rig else None
    if not ad:
        return
    def clips(strips):
        for strip in strips:
            if strip.type == "META":
                yield from clips(strip.strips)
            elif strip.type == "CLIP":
                yield strip

    seen = set()
    strips = (strip for track in ad.nla_tracks for strip in clips(track.strips))
    for owner in chain((ad,), strips):
        action, slot = owner.action, owner.action_slot
        if not action or not slot or (action, slot.handle) in seen:
            continue
        seen.add((action, slot.handle))
        for bag in iter_action_channelbags(action, slot):
            for curve in bag.fcurves:
                if curve.keyframe_points or curve.sampled_points or curve.modifiers:
                    yield action, slot, curve


def snapshot_animated_pose(rig):
    """Keep local channels, not evaluated matrices with constraints applied."""
    if not next(rig_animation_channels(rig), None):
        return None
    transforms = {}
    for bone in _m_operators.generated_control_pose_bones(rig):
        mode = bone.rotation_mode
        rotation = ("rotation_quaternion" if mode == "QUATERNION" else
                    "rotation_axis_angle" if mode == "AXIS_ANGLE" else "rotation_euler")
        transforms[bone.name] = (mode, rotation, tuple(getattr(bone, rotation)),
                                 tuple(bone.location), tuple(bone.scale))
    switches = {}
    for key in rig.keys():
        if not _m_posing.is_shot_rig_system_property_key(key):
            continue
        value = rig[key]
        if key.startswith("shot_rig_parent_") and _m_visibility.parent_switch_property_uses_legacy_indices(rig, key):
            value /= rig.id_properties_ui(key).as_dict()["max"]
        switches[key] = value
    return transforms, switches


def legacy_fk_motion(rig):
    """Pre-0.78.5 rigs could suppress keyed FK translations or scale."""
    if not rig or not any("shot_rig_connected_fk" in bone for bone in rig.data.bones):
        return False
    return any(curve.data_path.startswith('pose.bones["FK-')
               and curve.data_path.endswith((".location", ".scale"))
               for _, _, curve in rig_animation_channels(rig))


def restore_animated_pose(context, rig, saved):
    if saved is None:
        return
    transforms, switches = saved
    for name, (mode, rotation, angles, location, scale) in transforms.items():
        bone = rig.pose.bones.get(name)
        if bone:
            bone.rotation_mode = mode
            setattr(bone, rotation, angles)
            bone.location = location
            bone.scale = scale
    for key, value in switches.items():
        if key in rig:
            rig[key] = type(rig[key])(value)
    rig.update_tag()
    context.view_layer.update()
    _m_visibility.update_ik_fk_collection_visibility(rig)


def missing_animation_targets(rig):
    """Check the final RNA paths after migrations and constraint restoration."""
    missing = set()
    checked = {}
    for action, slot, curve in rig_animation_channels(rig):
        path = curve.data_path
        if path not in checked:
            try:
                value = rig.path_resolve(path)
                checked[path] = len(value) if hasattr(value, "__len__") else 1
            except (ValueError, KeyError, AttributeError, TypeError):
                checked[path] = 0
        if curve.array_index >= checked[path]:
            missing.add(f"{action.name} / {slot.identifier}: {path}")
    return sorted(missing)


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

def hips_source(meta):
    """Only a single top-level Hips can supply motion for the entire rig."""
    if not meta or not meta.animation_data or not meta.animation_data.action:
        return None
    for name in ("Hips", "mixamorig:Hips"):
        bone = meta.data.bones.get(name)
        if bone and not bone.parent and not any(
                other.name != name and not other.parent for other in meta.data.bones):
            return name
    return None


def meta_bake_targets(rig, specs, bone_map, hips):
    """A reversed pivot can drive both a reversed FK and a forward branch."""
    targets = {}
    for spec in specs:
        source = spec["source_name"]
        if source not in bone_map or not (spec.get("switch_direction") or source == hips):
            continue
        control = rig.pose.bones.get(bone_map[source])
        if not control:
            continue
        parent = rig.pose.bones.get(_m_common.generated_bone_name(
            _m_common.CTRL_PREFIX, spec["name"], "_Parent"))
        # A joint shared by independent roots must not inherit just one
        # branch's animation, even when its name matches that branch.
        if parent and not parent.bone.get("shot_rig_shared_root") and (
                spec.get("switch_direction") or parent in control.parent_recursive):
            targets[parent.name] = source
            if parent in control.parent_recursive:
                # The FK inherits the entire delta. Keying it too would double it.
                continue
        targets[control.name] = source
    return targets


def bake_meta_controls(meta, rig, action, slot, targets, hips):
    if not targets:
        return 0
    # A reversed chain can inherit motion from a normally oriented parent
    # whose keys extend beyond the child's own range.
    sources = set(targets.values())
    sources.update(p.name for name in tuple(sources) for p in meta.data.bones[name].parent_recursive)
    frames = animation_bake_frames(action, slot, sources)
    if not frames:
        return 0
    scene = bpy.context.scene
    original = scene.frame_current, scene.frame_subframe
    controls = sorted((rig.pose.bones[n] for n in targets), key=lambda b: len(b.parent_recursive))
    offsets = {b.name: meta.data.bones[targets[b.name]].matrix_local.inverted_safe()
               @ b.bone.matrix_local for b in controls}
    root = rig.pose.bones[_m_common.ROOT_BONE_NAME]
    # Unapplied FBX armatures can be Y-up in local space. Extract travel
    # on the scene ground plane, then convert it to Root's own axes.
    basis = meta.matrix_world.to_3x3()
    root_inverse = (basis @ root.bone.matrix_local.to_3x3()).inverted_safe()
    previous = {}
    origin = None
    travel = []
    try:
        for frame in frames:
            integer = math.floor(frame)
            scene.frame_set(integer, subframe=frame - integer)
            pose = meta.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones
            # Copy sampled matrices before evaluating any changes to the RIG.
            goals = {b.name: pose[targets[b.name]].matrix @ offsets[b.name] for b in controls}
            if hips:
                position = pose[hips].head.copy()
                if origin is None:
                    origin = position.copy()
                delta = basis @ (position - origin)
                delta.z = 0.
                root.location = root_inverse @ delta
                travel.append(root.location.copy())
                bpy.context.view_layer.update()
            for bone in controls:
                bone.rotation_mode = "QUATERNION"
                bone.matrix = goals[bone.name]
                if bone.name in previous:
                    bone.rotation_quaternion.make_compatible(previous[bone.name])
                previous[bone.name] = bone.rotation_quaternion.copy()
                for path in ("location", "rotation_quaternion", "scale"):
                    bone.keyframe_insert(data_path=path, frame=frame, group=bone.name)
                bpy.context.view_layer.update()
        if travel and any(point.length > 1e-6 for point in travel):
            for frame, point in zip(frames, travel):
                root.location = point
                root.keyframe_insert(data_path="location", frame=frame, group=root.name)
        elif travel:
            root.location.zero()
        anim = rig.animation_data
        channels = {b.path_from_id(path) for b in controls
                    for path in ("location", "rotation_quaternion", "scale")}
        if travel:
            channels.add(root.path_from_id("location"))
        for curve in iter_action_fcurves(anim.action, anim.action_slot):
            if curve.data_path in channels:
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"
    finally:
        scene.frame_set(original[0], subframe=original[1])
    return len(controls)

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

    hips = hips_source(meta_obj)
    targets = meta_bake_targets(rig_obj, specs, bone_map, hips)
    baked_sources = set(targets.values())
    if hips not in baked_sources or not meta_obj.shot_rig_hips_to_root:
        hips = None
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
                if source_name in baked_sources:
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

    baked_bones = bake_meta_controls(meta_obj, rig_obj, source_action, source_slot, targets, hips)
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
from . import operators as _m_operators
from . import posing as _m_posing
from . import visibility as _m_visibility
from . import weights as _m_weights

from .common import bl_info
