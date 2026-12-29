# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig posing."""

import bpy
import math
import re
import time
from graphlib import CycleError, TopologicalSorter
from mathutils import Matrix
from mathutils import Quaternion
from mathutils import Vector
from . import common as _m_common
from . import localization as _m_localization

def evaluated_pose_matrices(context, rig_obj, bone_names):
    context.view_layer.update()
    evaluated_rig = rig_obj.evaluated_get(context.evaluated_depsgraph_get())
    return {
        bone_name: evaluated_rig.pose.bones[bone_name].matrix.copy()
        for bone_name in bone_names
        if bone_name in evaluated_rig.pose.bones
    }

def auto_keying_enabled(context):
    return bool(context.scene.tool_settings.use_keyframe_insert_auto)

def keyframe_pose_transform(pose_bone):
    channels = _m_common.ACTIVE_FK_IK_BAKE_CHANNELS
    if channels is None or "LOCATION" in channels:
        pose_bone.keyframe_insert(data_path="location", group=pose_bone.name)
    if channels is None or "ROTATION" in channels:
        if pose_bone.rotation_mode == "QUATERNION":
            pose_bone.keyframe_insert(data_path="rotation_quaternion", group=pose_bone.name)
        elif pose_bone.rotation_mode == "AXIS_ANGLE":
            pose_bone.keyframe_insert(data_path="rotation_axis_angle", group=pose_bone.name)
        else:
            pose_bone.keyframe_insert(data_path="rotation_euler", group=pose_bone.name)
    if channels is None or "SCALE" in channels:
        pose_bone.keyframe_insert(data_path="scale", group=pose_bone.name)

def keyframe_rig_system_property(rig_obj, key):
    rig_obj.keyframe_insert(
        data_path=id_property_data_path(key),
        group=str(key),
    )

def rig_system_channels(rig_obj):
    if rig_obj is None:
        return
    for key in tuple(rig_obj.keys()):
        if is_shot_rig_system_property_key(key):
            if key.startswith(_m_dynamics.INFLUENCE_PREFIXES) and _m_dynamics.is_baked(
                    rig_obj, "TWEAK" if key.startswith(_m_dynamics.tweak_dynamics.PREFIX) else "FK"):
                continue
            yield rig_obj, key
    yield from _m_dynamics.live_bone_factors(rig_obj)

def generated_custom_channels(rig_obj, meta_obj, rules):
    """Animator-facing META properties transferred into the generated UI."""
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return
    seen = set()
    for block_kind, _index, rule in _m_blocks.generated_ui_block_entries(rules):
        if block_kind != "PROPERTIES":
            continue
        pose_bone, property_keys = _m_constraints.custom_property_pose_bone_for_rule(
            rig_obj,
            meta_obj,
            rule,
        )
        if pose_bone is None:
            continue
        for property_name in property_keys:
            identity = (pose_bone.name, property_name)
            if identity in seen:
                continue
            seen.add(identity)
            yield pose_bone, property_name

def insert_ui_keys(channels):
    keyed = 0
    for owner, key in channels:
        try:
            group = str(key) if isinstance(owner, bpy.types.Object) else owner.name
            keyed += int(owner.keyframe_insert(data_path=_m_common.id_property_path(key), group=group))
        except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
            pass
    return keyed

def keyframe_rig_system_properties(rig_obj):
    return insert_ui_keys(rig_system_channels(rig_obj))

def keyframe_generated_custom_properties(rig_obj, meta_obj, rules):
    return insert_ui_keys(generated_custom_channels(rig_obj, meta_obj, rules))

def id_property_data_path(key):
    return f'["{str(key).replace(chr(92), chr(92) + chr(92)).replace(chr(34), chr(92) + chr(34))}"]'

def id_property_key_from_data_path(data_path):
    data_path = str(data_path or "")
    if not data_path.startswith('["') or not data_path.endswith('"]'):
        return ""
    return data_path[2:-2].replace(r"\\", "\\").replace(r"\"", '"')

def is_shot_rig_system_property_key(key):
    return str(key or "").startswith(
        ("shot_rig_ik_fk_", "shot_rig_stretch_", "shot_rig_ik_rotation_", "shot_rig_parent_",
         *_m_dynamics.INFLUENCE_PREFIXES)
    )

def set_fcurve_group_name(fcurve, group_name):
    group = getattr(fcurve, "group", None)
    if group is None:
        return False
    if group.name == group_name:
        return False
    group.name = group_name
    return True

def legacy_system_property_key_pairs(rule):
    pairs = []
    current_ik_fk = _m_visibility.ik_fk_property_key(rule)
    current_stretch = _m_visibility.stretch_property_key(rule)
    current_parent = _m_visibility.parent_switch_property_key(rule)
    for identity in (
        getattr(rule, "bone_uid", ""),
        getattr(rule, "bone_name", ""),
        getattr(rule, "block_label", ""),
        getattr(rule, "rig_chain_name", ""),
    ):
        if not identity:
            continue
        old_ik_fk = _m_visibility.ik_fk_property_key_from_identity(identity)
        old_stretch = (
            f"shot_rig_stretch_"
            f"{re.sub(r'_+', '_', ''.join(character if character.isalnum() else '_' for character in identity)).strip('_') or 'chain'}"
        )
        old_parent = (
            _m_visibility.parent_switch_property_key_from_identity(identity)
            if _m_shapes.rule_supports_switch_parent(rule)
            and getattr(rule, "switch_parent", False)
            else current_parent
        )
        if _m_visibility.rule_uses_system_switch_property(rule) and old_ik_fk != current_ik_fk:
            pairs.append((old_ik_fk, current_ik_fk))
        if _m_visibility.rule_uses_stretch_property(rule) and old_stretch != current_stretch:
            pairs.append((old_stretch, current_stretch))
        if old_parent != current_parent:
            pairs.append((old_parent, current_parent))
    return list(dict.fromkeys(pairs))

def migrate_shot_rig_system_property_channels(rig_obj, rules, *, preserve_unbound=False):
    if rig_obj is None:
        return 0
    migrations = []
    for rule in rules:
        migrations.extend(legacy_system_property_key_pairs(rule))
    valid_keys = set()
    for rule in rules:
        if _m_dynamics.tweak_dynamics.enabled(rule):
            valid_keys.add(_m_dynamics.tweak_dynamics.key(rule))
        if getattr(rule, "fk", False) and getattr(rule, "damped_track", False):
            valid_keys.add(_m_dynamics.influence_key(rule))
        if _m_visibility.rule_uses_system_switch_property(rule):
            valid_keys.add(_m_visibility.ik_fk_property_key(rule))
        if _m_visibility.rule_uses_stretch_property(rule):
            valid_keys.add(_m_visibility.stretch_property_key(rule))
            valid_keys.add(_m_visibility.ik_rotation_property_key(rule))
        if _m_shapes.rule_supports_switch_parent(rule) and getattr(
            rule, "switch_parent", False
        ):
            valid_keys.add(_m_visibility.parent_switch_property_key(rule))

    # A display label may match another chain's real key. Never migrate
    # or delete a channel still bound to a generated system.
    migrations = [(old, new) for old, new in migrations if old not in valid_keys]
    changed = 0
    for old_key, new_key in migrations:
        if old_key in rig_obj and new_key not in rig_obj:
            if str(new_key).startswith("shot_rig_stretch_"):
                _m_common.set_id_property(rig_obj, new_key, bool(rig_obj.get(old_key, False)))
            elif str(new_key).startswith("shot_rig_parent_"):
                _m_common.set_id_property(
                    rig_obj,
                    new_key,
                    int(round(float(rig_obj.get(old_key, 0)))),
                )
            else:
                _m_common.set_factor_id_property(rig_obj, new_key, rig_obj.get(old_key, 0.0))
            changed += 1
        if old_key in rig_obj:
            _m_common.delete_id_property(rig_obj, old_key)
            changed += 1
    for key in tuple(rig_obj.keys()):
        if is_shot_rig_system_property_key(key) and key not in valid_keys:
            if _m_common.delete_id_property(rig_obj, key):
                changed += 1

    animation_data = rig_obj.animation_data
    action = animation_data.action if animation_data else None
    slot = animation_data.action_slot if animation_data else None
    if action and slot:
        path_pairs = [
            (id_property_data_path(old_key), id_property_data_path(new_key))
            for old_key, new_key in migrations
        ]
        normalized_paths = {
            id_property_data_path(_m_visibility.ik_fk_property_key(rule)): _m_visibility.ik_fk_property_key(rule)
            for rule in rules
            if _m_visibility.rule_uses_system_switch_property(rule)
        }
        normalized_paths.update(
            {
                id_property_data_path(_m_visibility.stretch_property_key(rule)): _m_visibility.stretch_property_key(rule)
                for rule in rules
                if _m_visibility.rule_uses_stretch_property(rule)
            }
        )
        normalized_paths.update(
            {
                id_property_data_path(_m_visibility.parent_switch_property_key(rule)):
                    _m_visibility.parent_switch_property_key(rule)
                for rule in rules
                if _m_shapes.rule_supports_switch_parent(rule)
                and getattr(rule, "switch_parent", False)
            }
        )
        for fcurves in _m_animation.iter_action_fcurve_collections(action, slot):
            for fcurve in list(fcurves):
                for (old_key, new_key), (old_path, new_path) in zip(
                    migrations,
                    path_pairs,
                ):
                    if fcurve.data_path == old_path:
                        fcurve.data_path = new_path
                        if set_fcurve_group_name(fcurve, new_key):
                            changed += 1
                        changed += 1
                        break
                    group = getattr(fcurve, "group", None)
                    if group and group.name == old_key:
                        if set_fcurve_group_name(fcurve, new_key):
                            changed += 1
                        break
                normalized_key = normalized_paths.get(fcurve.data_path)
                if normalized_key and set_fcurve_group_name(fcurve, normalized_key):
                    changed += 1
                property_key = id_property_key_from_data_path(fcurve.data_path)
                if (
                    not preserve_unbound and is_shot_rig_system_property_key(property_key)
                    and property_key not in valid_keys
                ):
                    fcurves.remove(fcurve)
                    changed += 1
    return changed

def iter_ik_bake_solvers(rig_obj):
    bones = rig_obj.pose.bones
    for bone in bones:
        if not bone.name.startswith(_m_common.IK_PREFIX):
            continue
        for constraint in bone.constraints:
            if constraint.type != "IK" or constraint.target != rig_obj or not constraint.chain_count:
                continue
            goal = bones.get(constraint.subtarget)
            if goal and goal.name.startswith(_m_common.IK_PREFIX):
                yield bone, constraint, goal


def ik_bake_control_names(rig_obj):
    """Find real IK controls, excluding generated stand-ins without an IK solver."""
    bones = rig_obj.pose.bones
    result = set()
    solver_bones = set()
    for bone, constraint, goal in iter_ik_bake_solvers(rig_obj):
        result.add(ik_snap_control(rig_obj, goal).name)
        solver_bones.add(goal.name)
        if constraint.pole_target == rig_obj and constraint.pole_subtarget in bones:
            result.add(constraint.pole_subtarget)
        root = bone
        solver_bones.add(root.name)
        for _ in range(constraint.chain_count - 1):
            if not root.parent or not root.parent.name.startswith(_m_common.IK_PREFIX):
                break
            root = root.parent
            solver_bones.add(root.name)
        parent = _m_common.ik_parent_bone_name(root.name.removeprefix(_m_common.IK_PREFIX))
        if parent in bones:
            result.add(parent)
    if result:
        result.update(bone.name for bone in bones if bone.name.startswith(_m_common.IK_PREFIX)
                      and bone.name not in solver_bones
                      and any(c.name.startswith("IK-") for c in bone.bone.collections))
    return result


def control_bake_prefixes(control_group):
    tweak_prefixes = (_m_common.TWEAK_START_PREFIX, _m_common.TWEAK_END_PREFIX, _m_common.TWEAK_MERGED_PREFIX)
    bb_prefixes = (_m_common.BBSH_PREFIX, _m_common.BBEH_PREFIX)
    return {
        "TGT": _m_common.SIMPLE_CONTROL_PREFIXES,
        "TWEAK": tweak_prefixes,
        "BB": bb_prefixes,
        "TWEAK_BB": tweak_prefixes + bb_prefixes,
        "FK": (_m_common.FK_PREFIX,),
        "SPL": (_m_common.SPL_PREFIX,),
    }.get(control_group, ())


def control_bake_group_exists(rig_obj, control_group):
    if control_group == "IK":
        # A sidebar redraw only needs to know that a solver exists; resolve
        # the controller and its parent mechanism when the user clicks Bake.
        return any(iter_ik_bake_solvers(rig_obj))
    if control_group == "TGT":
        return bool(control_group_pose_bones(rig_obj, control_group))
    prefixes = control_bake_prefixes(control_group)
    return any(bone.name.startswith(prefixes) for bone in rig_obj.data.bones)


def control_group_pose_bones(rig_obj, control_group):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return []
    if control_group == "IK":
        return [rig_obj.pose.bones[name] for name in sorted(ik_bake_control_names(rig_obj))]
    prefixes = control_bake_prefixes(control_group)
    if not prefixes:
        return []
    poles = {
        con.pole_subtarget for bone in rig_obj.pose.bones for con in bone.constraints
        if con.type == "IK" and con.pole_target == rig_obj
        and _m_common.is_automatic_pole_name(con.pole_subtarget)
    } if control_group == "TGT" else set()
    return [
        pose_bone
        for pose_bone in rig_obj.pose.bones
        if pose_bone.name.startswith(prefixes) and pose_bone.name not in poles
    ]

def retarget_bake_channels(rig_obj):
    if rig_obj is None:
        return None
    channels = set()
    if getattr(rig_obj, "shot_rig_retarget_bake_location", True):
        channels.add("LOCATION")
    if getattr(rig_obj, "shot_rig_retarget_bake_rotation", True):
        channels.add("ROTATION")
    if getattr(rig_obj, "shot_rig_retarget_bake_scale", False):
        channels.add("SCALE")
    return channels

def retarget_frame_range(context, rig_obj):
    scene = context.scene
    if rig_obj is not None and hasattr(rig_obj, "shot_rig_retarget_frame_start"):
        if getattr(rig_obj, "shot_rig_sync_length", False):
            bounds = _m_retarget.bake_bounds(rig_obj)
            if bounds:
                return bounds
        return (
            rig_obj.shot_rig_retarget_frame_start,
            rig_obj.shot_rig_retarget_frame_end,
        )
    return (
        scene.frame_preview_start if scene.use_preview_range else scene.frame_start,
        scene.frame_preview_end if scene.use_preview_range else scene.frame_end,
    )

def runtime_ik_fk_value(rig_obj, rule):
    key = _m_visibility.ik_fk_property_key(rule)
    if rig_obj is not None and key in rig_obj:
        return _m_common.clamp_factor(rig_obj.get(key, 0.0))
    return _m_common.clamp_factor(getattr(rule, "ik_fk_blend", 0.0))

def system_value_for_rule(rule, system_name):
    if system_name == "FK":
        return 0.0
    if system_name == "IK":
        return (0.5 if rule.spline_ik else 1.0) if rule.fk else 0.0
    if system_name == "SPL":
        return 1.0
    return runtime_ik_fk_value(None, rule)

def rule_supports_system(rule, system_name):
    return (
        (system_name == "FK" and rule.fk)
        or (system_name == "IK" and rule.ik)
        or (system_name == "SPL" and rule.spline_ik)
    )

def default_system_value(rule):
    for system_name in ("FK", "IK", "SPL"):
        if rule_supports_system(rule, system_name):
            return system_value_for_rule(rule, system_name)
    return 0.0

def ik_pole_for_target(rig_obj, end_source):
    """Resolve the actual solver pole, including old names and suffixed names."""
    owner = rig_obj.pose.bones.get(_m_common.IK_PREFIX + end_source)
    if owner is not None:
        for constraint in owner.constraints:
            if constraint.type == "IK" and constraint.pole_target == rig_obj:
                return rig_obj.pose.bones.get(constraint.pole_subtarget)
    return None

def set_ik_fk_value_unkeyed(context, rig_obj, rule, value):
    property_key = _m_visibility.ik_fk_property_key(rule)
    value = _m_common.clamp_factor(value)
    rule.ik_fk_blend = value
    _m_common.set_factor_id_property(rig_obj, property_key, value)
    context.view_layer.update()
    _m_visibility.update_ik_fk_collection_visibility(rig_obj)

def current_chain_system(rig_obj, rule):
    value = runtime_ik_fk_value(rig_obj, rule)
    enabled = [
        system_name
        for system_name in ("FK", "IK", "SPL")
        if rule_supports_system(rule, system_name)
    ]
    for system_name in enabled:
        if abs(value - system_value_for_rule(rule, system_name)) <= 0.0001:
            return system_name
    if len(enabled) == 1:
        return enabled[0]
    return "MIXED"

def set_ik_fk_value(context, rule, value):
    props = _m_common.get_props(context)
    rig_obj = _m_pairing.current_pose_rig(context, props)
    if not rig_obj or rig_obj.type != "ARMATURE":
        return
    property_key = _m_visibility.ik_fk_property_key(rule)
    value = _m_common.clamp_factor(value)
    rule.ik_fk_blend = value
    if not _m_common.set_factor_id_property(rig_obj, property_key, value):
        return
    if auto_keying_enabled(context):
        keyframe_rig_system_property(rig_obj, property_key)
    context.view_layer.update()
    _m_visibility.ensure_runtime_visibility_bone_lists(
        rig_obj,
        props.meta_object,
        props.bone_rules,
    )
    _m_visibility.update_ik_fk_collection_visibility(rig_obj)


def set_bake_system_value(context, rig_obj, rule, value):
    # Sampling must not keyframe, edit META, or refresh control visibility.
    key = _m_visibility.ik_fk_property_key(rule)
    if not _m_common.set_id_property(rig_obj, key, _m_common.clamp_factor(value), overridable=False):
        raise ValueError(f"Could not set the system for {rule.bone_name}.")
    # Do not tag animation/time: the active Action may key this property.
    rig_obj.update_tag(refresh={"OBJECT", "DATA"})
    context.view_layer.update()

def set_fk_damped_track_muted(rig_obj, chain, muted):
    states = []
    for bone_name in chain:
        org = rig_obj.pose.bones.get(_m_common.ORG_PREFIX + bone_name)
        if org:
            for name in (_m_common.FK_AIM_CONSTRAINT, _m_common.FK_DYNAMICS_CONSTRAINT):
                aim = org.constraints.get(name)
                if aim:
                    states.append((aim, aim.mute))
                    aim.mute = muted
        pose_bone = rig_obj.pose.bones.get(
            _m_common.existing_control_bone_name(rig_obj, _m_common.FK_PREFIX, bone_name)
        )
        if not pose_bone:
            continue
        for constraint in pose_bone.constraints:
            if constraint.type == "DAMPED_TRACK":
                states.append((constraint, constraint.mute))
                constraint.mute = muted
    return states

def restore_constraint_mute_states(states):
    for constraint, was_muted in states:
        constraint.mute = was_muted

def mute_ik_stretch_for_snap(rig_obj, chain, follow_chain=()):
    states = []
    for bone_name in list(chain) + list(follow_chain):
        pose_bone = rig_obj.pose.bones.get(f"{_m_common.IK_PREFIX}{bone_name}")
        if pose_bone is None:
            continue
        driver_fcurve = None
        driver_was_muted = False
        animation_data = rig_obj.animation_data
        if animation_data is not None:
            try:
                driver_fcurve = animation_data.drivers.find(
                    pose_bone.path_from_id("ik_stretch")
                )
            except (AttributeError, TypeError, ValueError):
                driver_fcurve = None
        if driver_fcurve is not None:
            driver_was_muted = driver_fcurve.mute
            driver_fcurve.mute = True
        states.append((pose_bone, pose_bone.ik_stretch, driver_fcurve, driver_was_muted))
        pose_bone.ik_stretch = 0.0
    return states

def restore_ik_stretch_states(states):
    for pose_bone, stretch_value, driver_fcurve, driver_was_muted in states:
        pose_bone.ik_stretch = stretch_value
        if driver_fcurve is not None:
            driver_fcurve.mute = driver_was_muted

def matrix_without_scale(matrix):
    location, rotation, _scale = matrix.decompose()
    return Matrix.LocRotScale(
        location,
        rotation,
        Vector((1.0, 1.0, 1.0)),
    )

def snap_rotation_quaternion(values, mode):
    if mode == "QUATERNION":
        return Quaternion(values)
    return Quaternion(Vector(values[1:]), values[0])


def write_snap_matrix(bone, matrix, *, basis=False, unit_scale=False, internal=False):
    """Write a snap result without touching locked animator channels."""
    attribute = "matrix_basis" if basis else "matrix"
    if internal:
        # The hidden IK solver parent is not an animator control.
        setattr(bone, attribute, matrix)
        if unit_scale:
            bone.scale = (1.0, 1.0, 1.0)
        return

    mode = bone.rotation_mode
    rotation = {
        "QUATERNION": "rotation_quaternion",
        "AXIS_ANGLE": "rotation_axis_angle",
    }.get(mode, "rotation_euler")
    lock_rotation = tuple(bone.lock_rotation)
    four_component = rotation != "rotation_euler" and bone.lock_rotations_4d
    if four_component:
        lock_rotation = (bone.lock_rotation_w, *lock_rotation)
    locks = {
        "location": tuple(bone.lock_location),
        rotation: lock_rotation,
        "scale": tuple(bone.lock_scale),
    }
    before = {channel: tuple(getattr(bone, channel))
              for channel, mask in locks.items() if any(mask)}
    setattr(bone, attribute, matrix)
    if unit_scale:
        bone.scale = (1.0, 1.0, 1.0)
    for channel, old in before.items():
        mask = locks[channel]
        current = getattr(bone, channel)
        if channel == rotation and rotation != "rotation_euler" and not four_component and not all(mask):
            # With 4D locks off, Blender treats XYZ as angular axes, not
            # individual quaternion or axis-angle components.
            old_euler = snap_rotation_quaternion(old, mode).to_euler("XYZ")
            new_euler = snap_rotation_quaternion(tuple(current), mode).to_euler("XYZ", old_euler)
            for axis, locked in enumerate(mask):
                if locked:
                    new_euler[axis] = old_euler[axis]
            q = new_euler.to_quaternion()
            setattr(bone, channel, q if mode == "QUATERNION" else (q.angle, *q.axis))
        else:
            for axis, locked in enumerate(mask):
                if locked and current[axis] != old[axis]:
                    current[axis] = old[axis]


def set_pose_location_rotation(pose_bone, matrix, *, internal=False):
    write_snap_matrix(pose_bone, matrix_without_scale(matrix), unit_scale=True, internal=internal)

def restore_pose_bone_matrix_after_parent_switch(
    context,
    rig_obj,
    pose_bone,
    desired_matrix,
    iterations=4,
):
    if (
        rig_obj is None
        or pose_bone is None
        or desired_matrix is None
    ):
        return False
    lock_location = tuple(pose_bone.lock_location)
    lock_rotation = tuple(pose_bone.lock_rotation)
    lock_scale = tuple(pose_bone.lock_scale)
    lock_rotation_w = pose_bone.lock_rotation_w
    try:
        pose_bone.lock_location = (False, False, False)
        pose_bone.lock_rotation = (False, False, False)
        pose_bone.lock_rotation_w = False
        pose_bone.lock_scale = (False, False, False)
        success = False
        # Blender can solve matrix_basis from a desired visual matrix directly.
        # This is notably more reliable for library overrides than iteratively
        # editing the basis underneath an Armature constraint.
        try:
            pose_bone.matrix = desired_matrix
            context.view_layer.update()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            pass
        for _iteration in range(max(1, int(iterations))):
            context.view_layer.update()
            actual = evaluated_pose_matrices(
                context,
                rig_obj,
                (pose_bone.name,),
            ).get(pose_bone.name)
            if actual is None:
                continue
            location_error, rotation_error = pose_matrix_delta(
                actual,
                desired_matrix,
            )
            if (
                location_error <= 0.00001
                and rotation_error <= math.radians(0.01)
            ):
                success = True
                break
            try:
                correction = desired_matrix @ actual.inverted()
            except (ValueError, ZeroDivisionError):
                return False
            rest_matrix = pose_bone.bone.matrix_local.copy()
            unconstrained_matrix = (
                rest_matrix @ pose_bone.matrix_basis.copy()
            )
            pose_bone.matrix_basis = (
                rest_matrix.inverted()
                @ correction
                @ unconstrained_matrix
            )
        if not success:
            context.view_layer.update()
            actual = evaluated_pose_matrices(
                context,
                rig_obj,
                (pose_bone.name,),
            ).get(pose_bone.name)
            if actual is not None:
                location_error, rotation_error = pose_matrix_delta(
                    actual,
                    desired_matrix,
                )
                success = (
                    location_error <= 0.00001
                    and rotation_error <= math.radians(0.01)
                )
        return success
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return False
    finally:
        pose_bone.lock_location = lock_location
        pose_bone.lock_rotation = lock_rotation
        pose_bone.lock_rotation_w = lock_rotation_w
        pose_bone.lock_scale = lock_scale

def pose_matrix_delta(source_matrix, target_matrix):
    source_location, source_rotation, _source_scale = source_matrix.decompose()
    target_location, target_rotation, _target_scale = target_matrix.decompose()
    location_error = (source_location - target_location).length
    rotation_delta = source_rotation.rotation_difference(target_rotation)
    rotation_error = abs(rotation_delta.angle)
    if rotation_error > math.pi:
        rotation_error = (math.pi * 2.0) - rotation_error
    return location_error, rotation_error

def pose_bone_visual_delta(source_matrix, target_matrix, bone_length):
    source_head = source_matrix.translation
    target_head = target_matrix.translation
    source_tail = source_matrix @ Vector((0.0, bone_length, 0.0))
    target_tail = target_matrix @ Vector((0.0, bone_length, 0.0))
    location_error = max(
        (source_head - target_head).length,
        (source_tail - target_tail).length,
    )

    _location_delta, rotation_error = pose_matrix_delta(
        source_matrix,
        target_matrix,
    )
    return location_error, rotation_error

def snap_pose_error(context, rig_obj, desired_matrices):
    if not desired_matrices:
        return 0.0, 0.0, 1.0
    current_matrices = evaluated_pose_matrices(
        context,
        rig_obj,
        tuple(desired_matrices.keys()),
    )
    max_location_error = 0.0
    max_rotation_error = 0.0
    reference_points = []
    total_length = 0.0
    for bone_name, desired_matrix in desired_matrices.items():
        current_matrix = current_matrices.get(bone_name)
        if current_matrix is None:
            continue
        pose_bone = rig_obj.pose.bones.get(bone_name)
        # The sampled pose matrices already contain any IK/FK stretch.
        bone_length = pose_bone.bone.length if pose_bone else 0.0
        reference_points.append(desired_matrix.translation.copy())
        reference_points.append(desired_matrix @ Vector((0.0, bone_length, 0.0)))
        total_length += bone_length
        location_error, rotation_error = pose_bone_visual_delta(
            current_matrix,
            desired_matrix,
            bone_length,
        )
        max_location_error = max(max_location_error, location_error)
        max_rotation_error = max(max_rotation_error, rotation_error)
    reference_size = total_length
    if reference_points:
        min_point = Vector(
            (
                min(point.x for point in reference_points),
                min(point.y for point in reference_points),
                min(point.z for point in reference_points),
            )
        )
        max_point = Vector(
            (
                max(point.x for point in reference_points),
                max(point.y for point in reference_points),
                max(point.z for point in reference_points),
            )
        )
        reference_size = max(reference_size, (max_point - min_point).length)
    return max_location_error, max_rotation_error, max(reference_size, 0.01)

def snap_accuracy_percent(location_error, rotation_error, reference_size=1.0):
    reference_size = max(float(reference_size or 0.0), 0.01)
    location_score = location_error / reference_size
    rotation_score = rotation_error / math.pi
    error_score = max(location_score, rotation_score)
    return max(0.0, min(100.0, 100.0 * (1.0 - min(1.0, error_score))))

def snap_has_residual_error(location_error, rotation_error, reference_size=1.0):
    reference_size = max(float(reference_size or 0.0), 0.01)
    return (
        location_error / reference_size > 0.10
        or rotation_error > math.radians(10.0)
    )

def snap_has_residual_notice(location_error, rotation_error, reference_size=1.0):
    reference_size = max(float(reference_size or 0.0), 0.01)
    return (
        location_error / reference_size > 0.01
        or rotation_error > math.radians(1.0)
    )

def snap_result_message(
    source_system,
    target_system,
    block_name,
    location_error,
    rotation_error,
    reference_size,
):
    severe = snap_has_residual_error(
        location_error,
        rotation_error,
        reference_size,
    )
    notice = snap_has_residual_notice(
        location_error,
        rotation_error,
        reference_size,
    )
    if severe:
        severity = "ERROR"
        result = "large pose difference"
    elif notice:
        severity = "WARNING"
        result = "pose difference"
    else:
        severity = "INFO"
        result = "snap completed"
    lines = [
        f"Result: {source_system} → {target_system} ({block_name}): {result}.",
        f"Details: Pose match: {snap_accuracy_percent(location_error, rotation_error, reference_size):.1f}%.",
    ]
    if notice:
        lines.append("Action: For a closer match, unlock the relevant transform channels if the rig allows it.")
    return "\n".join(lines), severity

def org_segment_names_for_source(rig_obj, source_name):
    stored_names = _m_weights.rig_org_segment_map(rig_obj).get(source_name, ())
    existing_names = [
        name for name in stored_names
        if name in rig_obj.pose.bones
    ]
    if existing_names:
        return existing_names
    fallback = _m_common.generated_bone_name(_m_common.ORG_PREFIX, source_name)
    if fallback not in rig_obj.pose.bones:
        return []
    expected_count = max(
        1,
        len(_m_weights.rig_deform_segment_map(rig_obj).get(source_name, ())),
    )
    inferred_names = [fallback]
    current_bone = rig_obj.data.bones.get(fallback)
    while current_bone is not None and len(inferred_names) < expected_count:
        children = list(current_bone.children)
        # New rigs interleave ORG and MCH; old files may still contain a
        # direct connected ORG chain. Support both when metadata is absent.
        children.extend(grandchild for child in current_bone.children
                        if child.name.startswith(_m_common.MCH_PREFIX)
                        for grandchild in child.children)
        connected_children = [
            child
            for child in children
            if child.use_connect and child.name.startswith(_m_common.ORG_PREFIX)
        ]
        if len(connected_children) != 1:
            break
        current_bone = connected_children[0]
        inferred_names.append(current_bone.name)
    return inferred_names

def org_segment_names_for_sources(rig_obj, source_names):
    result = []
    for source_name in source_names:
        result.extend(org_segment_names_for_source(rig_obj, source_name))
    return list(dict.fromkeys(result))

def org_source_tail_position(rig_obj, source_name, matrices):
    segment_names = org_segment_names_for_source(rig_obj, source_name)
    if not segment_names:
        return None
    last_name = segment_names[-1]
    matrix = matrices.get(last_name)
    rest_bone = rig_obj.data.bones.get(last_name)
    if matrix is None or rest_bone is None:
        return None
    # The matrix already contains the sampled stretch. PoseBone.length is
    # the current pose length, which would apply that scale a second time.
    return matrix @ Vector((0.0, rest_bone.length, 0.0))

def spline_runtime_control_names(meta_obj, rule):
    root_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule) or rule.bone_name
    control_count = max(2, int(getattr(rule, "spline_control_count", 0)) + 2)
    return [
        _m_common.spline_control_bone_name(root_name, index, control_count)
        for index in range(control_count)
    ]

def sampled_chain_points_from_matrices(rig_obj, chain, org_matrices, count):
    points = []
    segment_names = org_segment_names_for_sources(rig_obj, chain)
    for org_name in segment_names:
        matrix = org_matrices.get(org_name)
        if matrix is None:
            continue
        points.append(matrix.translation.copy())

    if chain:
        tail_position = org_source_tail_position(
            rig_obj,
            chain[-1],
            org_matrices,
        )
        if tail_position is not None:
            points.append(tail_position)

    if not points:
        return []
    if count <= 1 or len(points) == 1:
        return [points[0].copy()]

    distances = [0.0]
    total_length = 0.0
    for index in range(1, len(points)):
        total_length += (points[index] - points[index - 1]).length
        distances.append(total_length)

    if total_length <= 0.000001:
        return [points[0].copy() for _index in range(count)]

    sampled = []
    segment_index = 1
    for sample_index in range(count):
        target_distance = total_length * (sample_index / (count - 1))
        while (
            segment_index < len(distances) - 1
            and distances[segment_index] < target_distance
        ):
            segment_index += 1
        start_distance = distances[segment_index - 1]
        end_distance = distances[segment_index]
        segment_length = max(0.000001, end_distance - start_distance)
        factor = (target_distance - start_distance) / segment_length
        sampled.append(
            points[segment_index - 1].lerp(points[segment_index], factor)
        )
    return sampled

def snap_spline_controls_to_matrices(
    context,
    rig_obj,
    meta_obj,
    rule,
    chain,
    org_matrices,
):
    control_names = spline_runtime_control_names(meta_obj, rule)
    points = sampled_chain_points_from_matrices(
        rig_obj,
        chain,
        org_matrices,
        len(control_names),
    )
    changed_bones = []
    segments = org_segment_names_for_sources(rig_obj, chain)
    if not segments or len(points) != len(control_names):
        return []
    for i, (control_name, point) in enumerate(zip(control_names, points)):
        pose_bone = rig_obj.pose.bones.get(control_name)
        if pose_bone is None:
            continue
        # A Hook rotates the Bezier handles relative to their rest tangent.
        # SPL point bones need not have their Y axis along that tangent.
        matrix = pose_bone.bone.matrix_local.copy()
        if i == 0 or i == len(points) - 1:
            name = segments[0 if i == 0 else -1]
            rest = rig_obj.data.bones[name].matrix_local.col[1].xyz
            desired = org_matrices.get(name, rig_obj.data.bones[name].matrix_local).col[1].xyz
        else:
            before = rig_obj.data.bones.get(control_names[i - 1])
            after = rig_obj.data.bones.get(control_names[i + 1])
            if not before or not after:
                continue
            rest = after.head_local - before.head_local
            desired = points[i + 1] - points[i - 1]
        if rest.length > 1e-8 and desired.length > 1e-8:
            matrix = rest.rotation_difference(desired).to_matrix().to_4x4() @ matrix
        matrix.translation = point
        set_pose_location_rotation(pose_bone, matrix)
        changed_bones.append(pose_bone)
        context.view_layer.update()
    return changed_bones

def ik_snap_parent_candidate(rig_obj, target):
    """Find the free control of a manually parented solver target."""
    parent = target.parent
    if target.bone.use_connect or target.bone.use_deform or not parent:
        return None

    def free_control(bone):
        return (
            bone is not None and not bone.bone.use_deform and not bone.bone.use_connect
            and not any(bone.lock_location) and not any(bone.lock_rotation)
            and not (bone.lock_rotations_4d and bone.lock_rotation_w)
            and not any(not c.mute and c.influence > 0.0 for c in bone.constraints)
        )

    if parent.name.startswith((*_m_common.SIMPLE_CONTROL_PREFIXES, _m_common.MCH_PREFIX)) and free_control(parent):
        return parent
    if not parent.name.startswith(_m_common.MCH_PREFIX):
        # Root and other normal chain anchors are not snap controls.
        return None
    while parent and parent.name.startswith(_m_common.MCH_PREFIX) and not parent.bone.use_deform:
        parent = parent.parent
    if parent and parent.name.startswith(_m_common.SIMPLE_CONTROL_PREFIXES) and free_control(parent):
        return parent
    if not parent or not parent.name.startswith(_m_common.ORG_PREFIX) or parent.bone.use_deform:
        return None

    # An authored mechanism can inherit from an ORG proxy driven entirely
    # by a CTRL. Its roll knobs and the pivot bones are not snap destinations.
    active = [c for c in parent.constraints if not c.mute and c.influence > 0.0]
    if len(active) != 1:
        return None
    copy = active[0]
    if (copy.type != "COPY_TRANSFORMS" or copy.target != rig_obj
            or copy.owner_space != "WORLD" or copy.target_space != "WORLD"
            or copy.mix_mode != "REPLACE" or abs(copy.influence - 1.0) > 1e-6):
        return None
    control = rig_obj.pose.bones.get(copy.subtarget)
    if (free_control(control) and control.name.startswith(_m_common.SIMPLE_CONTROL_PREFIXES)
            and parent not in control.parent_recursive):
        return control
    return None


def ik_snap_control(rig_obj, target):
    """Return a dedicated snap owner, or retain the original IK target."""
    if target is None:
        return None
    control = ik_snap_parent_candidate(rig_obj, target)
    if control is None:
        return target
    found_solver = False
    for bone in rig_obj.pose.bones:
        if not bone.name.startswith(_m_common.IK_PREFIX):
            continue
        for constraint in bone.constraints:
            if constraint.type != "IK" or constraint.target != rig_obj:
                continue
            other = rig_obj.pose.bones.get(constraint.subtarget)
            if other == target:
                found_solver = True
                pole = (
                    rig_obj.pose.bones.get(constraint.pole_subtarget)
                    if constraint.pole_target == rig_obj else None
                )
                if control in bone.parent_recursive or (
                    pole is not None and (control == pole or control in pole.parent_recursive)
                ):
                    return target
            elif other is not None and ik_snap_parent_candidate(rig_obj, other) == control:
                # Moving a common anchor would drag another IK chain.
                return target
    return control if found_solver else target


def align_ik_snap_control(context, rig_obj, target, control, desired_matrix):
    if control == target:
        set_pose_location_rotation(target, desired_matrix)
        context.view_layer.update()
        return True

    # Use the evaluated target-to-control offset, including any current
    # Foot Roll and old target animation. Write only the control's pose.
    desired = matrix_without_scale(desired_matrix)
    original_basis = control.matrix_basis.copy()
    original_scale = control.scale.copy()
    for attempt in range(5):
        matrices = evaluated_pose_matrices(context, rig_obj, (target.name, control.name))
        actual = matrix_without_scale(matrices[target.name])
        distance, angle = pose_matrix_delta(actual, desired)
        # A small orientation error at the ankle propagates to every toe.
        # Quaternion.angle can round it to zero. Refine the actual basis
        # before accepting the usual tolerance on the last attempt.
        if distance <= 1e-5 and angle <= 0.001 and (
                attempt == 4 or all((a - b).length <= 1e-5 for a, b in zip(actual.col, desired.col))):
            return True
        if attempt < 4:
            write_snap_matrix(control, desired @ actual.inverted() @ matrices[control.name])
            control.scale = original_scale
    control.matrix_basis = original_basis
    context.view_layer.update()
    return False


def target_system_pose_bones(context, rig_obj, meta_obj, rule, rules, target_system):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return []
    result = []
    chain = _m_visibility.rule_ik_chain_names(meta_obj, rule, rules)
    followers = ik_follow_chain_names(meta_obj, rule, rules)
    if target_system == "FK":
        for sources in (chain, followers):
            for name in sources:
                pose_bone = snap_control_for_source(rig_obj, _m_common.FK_PREFIX, name)
                if pose_bone:
                    result.append(pose_bone)
            if sources:
                terminal = rig_obj.pose.bones.get(fk_snap_terminal_name(sources[-1]))
                if terminal:
                    result.append(terminal)
    elif target_system == "IK":
        if chain:
            end_name = chain[-1]
            target = rig_obj.pose.bones.get(_m_common.ik_target_bone_name(end_name))
            snap_control = ik_snap_control(rig_obj, target)
            if snap_control:
                result.append(snap_control)
            for pose_bone in (
                rig_obj.pose.bones.get(_m_common.ik_parent_bone_name(chain[0])),
                ik_pole_for_target(rig_obj, end_name),
            ):
                if pose_bone:
                    result.append(pose_bone)
        for bone_name in followers[1:]:
            pose_bone = snap_control_for_source(rig_obj, _m_common.IK_PREFIX, bone_name)
            if pose_bone:
                result.append(pose_bone)
    elif target_system == "SPL":
        for bone_name in spline_runtime_control_names(meta_obj, rule):
            pose_bone = rig_obj.pose.bones.get(bone_name)
            if pose_bone:
                result.append(pose_bone)
        for bone_name in followers:
            pose_bone = snap_control_for_source(rig_obj, _m_common.SPL_PREFIX, bone_name)
            if pose_bone:
                result.append(pose_bone)
    return list(dict.fromkeys(result))

def match_snap_control_matrix(context, rig_obj, pose_bone, desired_matrix, *, fk=False):
    """Compensate active constraints using the evaluated local rotation."""
    set_pose_location_rotation(pose_bone, desired_matrix)
    connected = fk and pose_bone.bone.get(
        "shot_rig_connected_fk", all(pose_bone.lock_location)
    )
    if connected:
        for axis, locked in enumerate(pose_bone.lock_location):
            if not locked:
                pose_bone.location[axis] = 0.0
    four_component = (
        pose_bone.rotation_mode in {"QUATERNION", "AXIS_ANGLE"} and pose_bone.lock_rotations_4d
    )
    if all(pose_bone.lock_rotation) and (not four_component or pose_bone.lock_rotation_w):
        context.view_layer.update()
        return
    restricted = any(pose_bone.lock_rotation) or (four_component and pose_bone.lock_rotation_w) or any(
        not c.mute and c.influence > 0.0 and (not fk or c.type == "LIMIT_ROTATION")
        for c in pose_bone.constraints
    )
    best_error = math.inf
    best_basis = None
    for _iteration in range(16):
        actual = evaluated_pose_matrices(
            context, rig_obj, (pose_bone.name,)
        )[pose_bone.name]
        error = pose_matrix_delta(actual, desired_matrix)[1]
        if restricted:
            if error >= best_error - 1e-6:
                write_snap_matrix(pose_bone, best_basis, basis=True)
                break
            best_error, best_basis = error, pose_bone.matrix_basis.copy()
        if error < 0.0001:
            break
        actual_local = rig_obj.convert_space(
            pose_bone=pose_bone, matrix=actual,
            from_space='POSE', to_space='LOCAL',
        )
        desired_local = rig_obj.convert_space(
            pose_bone=pose_bone, matrix=desired_matrix,
            from_space='POSE', to_space='LOCAL',
        )
        location, rotation, scale = pose_bone.matrix_basis.decompose()
        rotation = (
            desired_local.to_quaternion()
            @ actual_local.to_quaternion().inverted()
            @ rotation
        )
        write_snap_matrix(pose_bone, Matrix.LocRotScale(location, rotation, scale), basis=True)
    else:
        if restricted and best_basis is not None:
            write_snap_matrix(pose_bone, best_basis, basis=True)
    context.view_layer.update()

def export_bone_channels(matrix):
    """Keep both endpoints fixed when fitting an export or reverse bake to TRS."""
    axes = matrix.to_3x3()
    x, y, z = (axis.copy() for axis in axes.col)
    determinant = axes.determinant()
    if determinant == 0.0:
        raise ValueError("A DEF bone has zero scale in the export range.")
    length = y.length
    y /= length
    direction = -1.0 if determinant < 0.0 else 1.0
    fitted_x = (x - y * x.dot(y) + direction * y.cross(z)).normalized()
    fitted_z = fitted_x.cross(y)
    rotation = Matrix((fitted_x, y, fitted_z)).transposed().to_quaternion()
    return matrix.translation, rotation, (x.dot(fitted_x), length, z.dot(fitted_z))


def stretch_local_channels(matrix):
    """Fit local TRS to a pose matrix, preserving the joint and its Y axis."""
    location, rotation, scale = matrix.decompose()
    axes = matrix.to_3x3()
    along_bone = axes.col[1]
    if along_bone.length > 1e-8:
        local_y = rotation @ Vector((0.0, 1.0, 0.0))
        rotation = local_y.rotation_difference(along_bone.normalized()) @ rotation
        projected = rotation.to_matrix().transposed() @ axes
        scale = Vector((projected[0][0], along_bone.length, projected[2][2]))
    return location, rotation, scale


def match_stretched_fk_matrix(context, rig_obj, bone, desired):
    # Inherit Scale can turn a parent's nonuniform stretch into local shear.
    # FK only has TRS channels: prioritize matching a bone's head and tail.
    def local_channels(matrix):
        return stretch_local_channels(rig_obj.convert_space(
            pose_bone=bone, matrix=matrix, from_space="POSE", to_space="LOCAL",
        ))

    wanted_location, wanted_rotation, wanted_scale = local_channels(desired)
    write_snap_matrix(bone, Matrix.LocRotScale(wanted_location, wanted_rotation, wanted_scale), basis=True)
    best_basis = bone.matrix_basis.copy()
    best_error = math.inf
    length = max(bone.bone.length, 1e-5)
    constrained = any(not c.mute and c.influence > 0.0 for c in bone.constraints)
    for _ in range(8):
        actual = evaluated_pose_matrices(context, rig_obj, (bone.name,))[bone.name]
        distance, angle = pose_bone_visual_delta(desired, actual, length)
        error = distance / length + angle * 0.1
        if error >= best_error - 1e-7:
            break
        best_error = error
        best_basis = bone.matrix_basis.copy()
        if distance <= 1e-5 or not constrained:
            break
        actual_location, actual_rotation, actual_scale = local_channels(actual)
        location, rotation, scale = bone.matrix_basis.decompose()
        location += wanted_location - actual_location
        rotation = wanted_rotation @ actual_rotation.inverted() @ rotation
        for axis in range(3):
            if abs(actual_scale[axis]) > 1e-8:
                scale[axis] *= max(0.5, min(2.0, wanted_scale[axis] / actual_scale[axis]))
        write_snap_matrix(bone, Matrix.LocRotScale(location, rotation, scale), basis=True)
    write_snap_matrix(bone, best_basis, basis=True)
    context.view_layer.update()


def snap_control_for_source(rig_obj, prefix, source):
    return rig_obj.pose.bones.get(_m_common.existing_control_bone_name(rig_obj, prefix, source))


def fk_snap_terminal_name(source):
    return _m_common.generated_bone_name(_m_common.FK_PREFIX, source, "_End")


def snap_constraint_inputs(constraint, rig_obj):
    for object_attr, bone_attr in (
        ("target", "subtarget"), ("pole_target", "pole_subtarget"),
        ("space_object", "space_subtarget"),
    ):
        if getattr(constraint, object_attr, None) == rig_obj:
            yield getattr(constraint, bone_attr, "")
    if constraint.type == "ARMATURE":
        for target in constraint.targets:
            if target.target == rig_obj and target.weight > 0.0:
                yield target.subtarget


def ordered_snap_followers(rig_obj, prefix, sources):
    """Resolve parent and constraint dependencies in the destination system."""
    controls = {name: bone for name in sources
                if (bone := snap_control_for_source(rig_obj, prefix, name)) is not None}
    aliases = {bone.name: name for name, bone in controls.items()}
    for name in controls:
        for org in org_segment_names_for_source(rig_obj, name):
            aliases[org] = name

    def upstream(bone):
        while bone is not None:
            if bone.name in aliases:
                return aliases[bone.name]
            bone = bone.parent
        return None

    graph = {}
    for name, bone in controls.items():
        parents = {upstream(bone.parent)}
        for constraint in bone.constraints:
            if constraint.mute or constraint.influence <= 0.0:
                continue
            parents.update(upstream(rig_obj.pose.bones.get(target))
                           for target in snap_constraint_inputs(constraint, rig_obj))
        graph[name] = parents - {name, None}

    order = TopologicalSorter(graph)
    try:
        order.prepare()
    except CycleError:
        # Process what can be ordered and leave the cyclic remainder to a
        # single best-effort pass. The normal pose error still gets reported.
        pass
    pending = dict(controls)
    while order.is_active():
        ready = order.get_ready()
        for name in ready:
            yield name, pending.pop(name)
        order.done(*ready)
    yield from pending.items()


def shared_snap_controls(rig, rules, followers, system):
    """Only opt-in CTRLs read by both counterparts of the same follower."""
    candidates = {}
    mapping = _m_snap_mapping.for_system(rig, system)
    configured = _m_snap_mapping.links(mapping)
    if not mapping and system.snap_mapping and system.snap_compensate:
        configured = [dict(control=_m_common.generated_bone_name(_m_common.CTRL_PREFIX, link.snap_controller),
                           source="") for link in (system, *system.snap_links) if not link.snap_source]
    if configured:
        for link in configured:
            bone = rig.pose.bones.get(link["control"])
            if bone and (not link["source"] or any(_m_snap_mapping.rotation_links(bone, rig, link["source"]))):
                candidates[bone.name] = bone
    else:
        reserved = {link["control"] for item in _m_snap_mapping.state(rig).get("plan", {}).values()
                    for link in _m_snap_mapping.links(item)}
        for rule in rules:
            if not (rule.enabled and rule.target and rule.snap_shared_rotation and not rule.is_collection_block):
                continue
            for prefix in _m_common.SIMPLE_CONTROL_PREFIXES:
                bone = snap_control_for_source(rig, prefix, rule.bone_name)
                if bone:
                    if bone.name not in reserved:
                        candidates[bone.name] = bone
                    break
    if not candidates:
        return {}

    def inputs(prefix, source):
        bone = snap_control_for_source(rig, prefix, source)
        return _m_snap_mapping.local_inputs(bone, rig) & candidates.keys()

    result = {}
    for source in followers[1:]:
        for name in inputs(_m_common.FK_PREFIX, source) & inputs(_m_common.IK_PREFIX, source):
            result.setdefault(candidates[name], set()).add(source)
    return result


def _local_rotation(rig, bone):
    return rig.convert_space(pose_bone=bone, matrix=bone.matrix,
                             from_space="POSE", to_space="LOCAL").to_quaternion()


def _write_rotation(bone, rotation):
    # Use the same axis locks as normal snaps, but never decompose the
    # animator's location or signed scale back into their channels.
    location, scale = bone.location.copy(), bone.scale.copy()
    write_snap_matrix(bone, rotation.to_matrix().to_4x4(), basis=True)
    bone.location, bone.scale = location, scale


def _match_shared_rotations(context, rig, shared, desired):
    """Invert the *current* evaluated contribution, never a cached Roll angle."""
    preferred = set()
    for bone, sources in shared.items():
        path = {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
            bone.rotation_mode, "rotation_euler")
        original = getattr(bone, path).copy() if path == "rotation_euler" else tuple(getattr(bone, path))
        # A previous FK value plus the newly active IK contribution may
        # already be clamped by Limit Rotation. Sample the neutral input
        # instead of trying to infer the contribution from that clipped sum.
        _write_rotation(bone, Quaternion())
        context.view_layer.update()
        previous = math.inf
        for _ in range(12):
            delta = desired[bone] @ _local_rotation(rig, bone).inverted()
            error = Vector(delta[1:]).length
            if error < 1e-6 or error >= previous:
                break
            previous = error
            _write_rotation(bone, delta @ bone.matrix_basis.to_quaternion())
            context.view_layer.update()
        residual = desired[bone] @ _local_rotation(rig, bone).inverted()
        if Vector(residual[1:]).length > 1e-5:
            # Locked axes, non-invertible constraints: use ordinary visual fit.
            setattr(bone, path, original)
            context.view_layer.update()
            continue
        if path == "rotation_euler":
            # A local limit with min == max hides the input completely.
            # Keep its authored channel if doing so leaves the match intact.
            solved = bone.rotation_euler.copy()
            candidate = solved.copy()
            candidate.make_compatible(original)
            for con in bone.constraints:
                if (con.type != "LIMIT_ROTATION" or con.mute or con.influence != 1.0
                        or con.owner_space != "LOCAL" or con.euler_order not in {"AUTO", bone.rotation_mode}):
                    continue
                for i, axis in enumerate("xyz"):
                    if (getattr(con, "use_limit_" + axis)
                            and getattr(con, "min_" + axis) == getattr(con, "max_" + axis)):
                        candidate[i] = original[i]
            if tuple(candidate) != tuple(solved):
                bone.rotation_euler = candidate
                context.view_layer.update()
                if Vector((desired[bone] @ _local_rotation(rig, bone).inverted())[1:]).length > 1e-5:
                    bone.rotation_euler = solved
                    context.view_layer.update()
        preferred.update(sources)
        if auto_keying_enabled(context):
            bone.keyframe_insert(data_path=path, group=bone.name)
    return preferred


def _matched_individual_rotation(context, rig, control, source, prefix, matrix):
    """Prefer the original local offset only if it reproduces the visual pose."""
    other = _m_common.IK_PREFIX if prefix == _m_common.FK_PREFIX else _m_common.FK_PREFIX
    counterpart = snap_control_for_source(rig, other, source)
    if not counterpart:
        return False
    if (control.rotation_mode == counterpart.rotation_mode
            and control.rotation_mode not in {"QUATERNION", "AXIS_ANGLE"}):
        for i, locked in enumerate(control.lock_rotation):
            if not locked:
                control.rotation_euler[i] = counterpart.rotation_euler[i]
    else:
        _write_rotation(control, counterpart.matrix_basis.to_quaternion())
    context.view_layer.update()
    # A rigid solver can stop short of its goal. The follower's control
    # then has an offset even when its actual output is already exact.
    output = rig.pose.bones.get(_m_common.generated_bone_name(_m_common.ORG_PREFIX, source))
    return any(all((a - b).length < 1e-5 for a, b in zip(bone.matrix.col, matrix.col))
               for bone in (output, control) if bone)


def snap_follow_controls(context, rig_obj, prefix, sources, org_matrices, *, preferred=()):
    changed = []
    for source, control in ordered_snap_followers(rig_obj, prefix, sources):
        matrix = org_matrices.get(_m_common.generated_bone_name(_m_common.ORG_PREFIX, source))
        if matrix is None:
            continue
        if source in preferred and _matched_individual_rotation(context, rig_obj, control, source, prefix, matrix):
            changed.append(control)
            continue
        if any(not c.mute and c.influence > 0.0 for c in control.constraints):
            match_snap_control_matrix(context, rig_obj, control, matrix)
        else:
            set_pose_location_rotation(control, matrix)
            context.view_layer.update()
        changed.append(control)
    return changed


def spline_fk_matrix(rig_obj, source, fk, matrices, first):
    # One straight FK bone represents the entire curved span, not just
    # its first ORG subdivision. Preserve the two joints and the twist.
    tail = org_source_tail_position(rig_obj, source, matrices)
    if tail is None or fk.bone.length < 1e-8:
        return first
    chord = tail - first.translation
    axis = first.col[1].xyz
    if min(chord.length, axis.length) < 1e-8:
        return first
    result = axis.rotation_difference(chord).to_matrix().to_4x4() @ first
    result.translation = first.translation
    result.col[1].xyz = chord / fk.bone.length
    return result


def mixed_fk_joint_matrices(rig, chain, matrices):
    """Keep the shared Tweak joint, not the gap between blended ORG transforms."""
    result = matrices.copy()
    for parent, source in zip(chain, chain[1:]):
        point = rig.pose.bones.get(_m_common.TWEAK_MERGED_PREFIX + source)
        offset = point.constraints.get("FK Joint Offset") if point else None
        name = _m_common.ORG_PREFIX + source
        if not offset or offset.mute or name not in matrices or not point.parent:
            continue
        fk = rig.pose.bones.get(offset.subtarget)
        upstream = matrices.get(point.parent.name)
        joint = org_source_tail_position(rig, parent, matrices)
        if not fk or upstream is None or joint is None:
            continue
        # A manual FK translation contributes only its original share. The
        # Tweak's own animated channels stay on the Tweak, never on FK.
        basis = upstream.to_3x3() @ point.parent.bone.matrix_local.to_3x3().inverted()
        first = matrices[name].copy()
        first.translation = joint + (basis @ fk.bone.matrix_local.to_3x3() @ fk.location) * offset.influence
        result[name] = spline_fk_matrix(rig, source, fk, matrices, first)
    return result


def snap_fk_chain_to_matrices(context, rig_obj, chain, org_matrices, *, transfer_stretch=False,
                              followers=False, from_spline=False, preferred=()):
    mute_states = set_fk_damped_track_muted(rig_obj, chain, True)
    changed_bones = []
    try:
        context.view_layer.update()
        controls = (ordered_snap_followers(rig_obj, _m_common.FK_PREFIX, chain) if followers else
                    ((name, snap_control_for_source(rig_obj, _m_common.FK_PREFIX, name)) for name in chain))
        for bone_name, fk in controls:
            org_name = f"{_m_common.ORG_PREFIX}{bone_name}"
            if fk and org_name in org_matrices:
                if bone_name in preferred and _matched_individual_rotation(
                        context, rig_obj, fk, bone_name, _m_common.FK_PREFIX, org_matrices[org_name]):
                    changed_bones.append(fk)
                    continue
                if transfer_stretch:
                    desired = org_matrices[org_name]
                    if from_spline:
                        desired = spline_fk_matrix(rig_obj, bone_name, fk, org_matrices, desired)
                    match_stretched_fk_matrix(context, rig_obj, fk, desired)
                else:
                    match_snap_control_matrix(context, rig_obj, fk, org_matrices[org_name], fk=True)
                changed_bones.append(fk)
                context.view_layer.update()

        end_name = chain[-1]
        terminal = rig_obj.pose.bones.get(fk_snap_terminal_name(end_name))
        end_segment_names = org_segment_names_for_source(
            rig_obj,
            end_name,
        )
        end_segment_name = (
            end_segment_names[-1]
            if end_segment_names
            else ""
        )
        end_matrix = org_matrices.get(end_segment_name)
        end_position = org_source_tail_position(rig_obj, end_name, org_matrices)
        if terminal and end_matrix is not None and end_position is not None:
            terminal_matrix = matrix_without_scale(end_matrix)
            terminal_matrix.translation = end_position
            set_pose_location_rotation(terminal, terminal_matrix)
            changed_bones.append(terminal)
            context.view_layer.update()
    finally:
        restore_constraint_mute_states(mute_states)
        context.view_layer.update()

    return changed_bones

def ik_follow_chain_names(meta_obj, rule, rules):
    runtime_follow = _m_storage.runtime_names_from_string(
        getattr(rule, "runtime_follow_chain", "")
    )
    if not meta_obj or meta_obj.type != "ARMATURE":
        return runtime_follow

    chain = _m_visibility.rule_ik_chain_names(meta_obj, rule, rules)
    if not chain:
        return runtime_follow

    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    direct_rules = {
        candidate.bone_name: candidate
        for candidate in rules
        if candidate.enabled and candidate.bone_name
    }
    end_bone = meta_obj.data.bones.get(chain[-1]) if meta_obj else None
    if end_bone is None:
        return runtime_follow

    result = []
    for child in end_bone.children:
        follow_rule = direct_rules.get(child.name)
        if (
            not follow_rule
            or not follow_rule.fk
            or follow_rule.ik
            or follow_rule.spline_ik
            or follow_rule.target
        ):
            continue

        pending = [child]
        while pending:
            bone = pending.pop(0)
            bone_rule = rule_map.get(bone.name)
            if (
                not bone_rule
                or not bone_rule.fk
                or bone_rule.ik
                or bone_rule.spline_ik
                or bone_rule.target
            ):
                continue
            result.append(bone.name)
            pending.extend(bone.children)
    return result or runtime_follow

def stretch_follow_chain_names(meta_obj, rule, rules):
    runtime_follow = _m_storage.runtime_names_from_string(
        getattr(rule, "runtime_follow_chain", "")
    )
    chain = _m_visibility.rule_ik_chain_names(meta_obj, rule, rules)
    if not chain or not meta_obj:
        return runtime_follow

    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    end_bone = meta_obj.data.bones.get(chain[-1])
    if end_bone is None:
        return runtime_follow

    result = []
    pending = list(end_bone.children)
    while pending:
        bone = pending.pop(0)
        bone_rule = rule_map.get(bone.name)
        if not bone_rule or bone_rule.ik:
            continue
        if bone_rule.target or bone_rule.fk:
            result.append(bone.name)
            pending.extend(bone.children)
    return result or runtime_follow

def calculate_pole_position(
    chain_matrices,
    chain_bones,
    fallback_position,
    end_position=None,
):
    if len(chain_bones) < 2:
        return fallback_position

    start = chain_matrices[chain_bones[0].name].translation.copy()
    if end_position is None:
        end_matrix = chain_matrices[chain_bones[-1].name]
        end = end_matrix @ Vector((0.0, chain_bones[-1].length, 0.0))
    else:
        end = end_position.copy()
    middle_bone = chain_bones[len(chain_bones) // 2]
    middle = chain_matrices[middle_bone.name].translation.copy()
    chain_vector = end - start
    if chain_vector.length_squared <= 0.000001:
        return fallback_position

    projected = start + chain_vector * (
        (middle - start).dot(chain_vector) / chain_vector.length_squared
    )
    pole_direction = middle - projected
    if pole_direction.length_squared <= 0.000001:
        pole_direction = fallback_position - projected
    if pole_direction.length_squared <= 0.000001:
        pole_direction = Vector((0.0, 0.0, 1.0))
    current_distance = (fallback_position - middle).length
    if current_distance <= 0.000001:
        current_distance = max(chain_vector.length * 0.5, 0.1)
    return middle + pole_direction.normalized() * current_distance

def rotation_difference(matrix_a, matrix_b):
    dot = abs(matrix_a.to_quaternion().dot(matrix_b.to_quaternion()))
    return 2.0 * math.acos(max(-1.0, min(1.0, dot)))

def perpendicular_vector(vector):
    helper = (
        Vector((1.0, 0.0, 0.0))
        if abs(vector.x) < abs(vector.y)
        else Vector((0.0, 1.0, 0.0))
    )
    return vector.cross(helper)

def match_ik_pole_to_matrix(
    context,
    rig_obj,
    chain,
    pole_bone,
    desired_first_matrix,
):
    if (len(chain) < 2 or pole_bone is None or desired_first_matrix is None
            or all(pole_bone.lock_location)):
        return False

    first_name = f"{_m_common.IK_PREFIX}{chain[0]}"
    last_name = f"{_m_common.IK_PREFIX}{chain[-1]}"
    matrices = evaluated_pose_matrices(
        context,
        rig_obj,
        (first_name, last_name),
    )
    first_matrix = matrices.get(first_name)
    last_matrix = matrices.get(last_name)
    last_bone = rig_obj.pose.bones.get(last_name)
    if first_matrix is None or last_matrix is None or last_bone is None:
        return False

    start = first_matrix.translation
    end = last_matrix @ Vector((0.0, last_bone.length, 0.0))
    chain_axis = end - start
    if chain_axis.length_squared <= 0.000001:
        return False

    chain_length = sum(
        rig_obj.pose.bones[f"{_m_common.IK_PREFIX}{bone_name}"].length
        for bone_name in chain
        if f"{_m_common.IK_PREFIX}{bone_name}" in rig_obj.pose.bones
    )
    radial = pole_bone.matrix.translation - (start + chain_axis * 0.5)
    radial -= chain_axis * (
        radial.dot(chain_axis) / chain_axis.length_squared
    )
    distance = radial.length
    if distance <= 0.000001:
        distance = max(chain_length, chain_axis.length * 0.5, 0.1)

    reference_vector = radial.copy()
    if reference_vector.length_squared <= 0.000001:
        reference_vector = perpendicular_vector(chain_axis)
    if reference_vector.length_squared <= 0.000001:
        return False
    reference_vector.normalize()
    reference_vector *= distance

    axis = chain_axis.normalized()

    def set_pole_at_angle(angle):
        vector = Matrix.Rotation(angle, 3, axis) @ reference_vector
        matrix = pole_bone.matrix.copy()
        matrix.translation = start + chain_axis * 0.5 + vector
        write_snap_matrix(pole_bone, matrix)
        context.view_layer.update()

    def evaluate(angle):
        set_pole_at_angle(angle)
        actual = evaluated_pose_matrices(
            context,
            rig_obj,
            (first_name,),
        ).get(first_name)
        if actual is None:
            return math.pi
        return rotation_difference(actual, desired_first_matrix)

    # The reference vector comes from the FK bend plane. Searching a full
    # circle can find an equivalent twisted solution behind the joint.
    max_offset = math.radians(85.0)
    sample_count = 17
    step = (2.0 * max_offset) / (sample_count - 1)
    best_angle = 0.0
    best_error = math.inf
    for sample_index in range(sample_count):
        angle = -max_offset + sample_index * step
        error = evaluate(angle)
        if error < best_error:
            best_angle = angle
            best_error = error

    for _iteration in range(6):
        step *= 0.5
        candidates = (
            max(-max_offset, best_angle - step),
            best_angle,
            min(max_offset, best_angle + step),
        )
        for angle in candidates:
            error = evaluate(angle)
            if error < best_error:
                best_angle = angle
                best_error = error

    set_pole_at_angle(best_angle)
    return True

def ik_snap_bend_data(rig_obj, chain, desired_matrices):
    if len(chain) < 2:
        return None
    first_name = f"{_m_common.ORG_PREFIX}{chain[0]}"
    first_matrix = desired_matrices.get(first_name)
    end = org_source_tail_position(
        rig_obj,
        chain[-1],
        desired_matrices,
    )
    if first_matrix is None or end is None:
        return None

    start = first_matrix.translation.copy()
    axis = end - start
    if axis.length_squared <= 0.000001:
        return None

    best_index = None
    desired_bend = None
    best_length = 0.0
    for index in range(1, len(chain)):
        matrix = desired_matrices.get(f"{_m_common.ORG_PREFIX}{chain[index]}")
        if matrix is None:
            continue
        joint = matrix.translation
        projected = start + axis * (
            (joint - start).dot(axis) / axis.length_squared
        )
        bend = joint - projected
        if bend.length_squared > best_length:
            best_index = index
            desired_bend = bend
            best_length = bend.length_squared
    if (
        best_index is None
        or desired_bend is None
        or desired_bend.length_squared <= 0.000001
    ):
        return None
    return start, axis, best_index, desired_bend

def ik_snap_bend_error(context, rig_obj, chain, desired_matrices):
    bend_data = ik_snap_bend_data(rig_obj, chain, desired_matrices)
    if bend_data is None:
        return None
    start, axis, bend_index, desired_bend = bend_data
    ik_name = f"{_m_common.IK_PREFIX}{chain[bend_index]}"
    actual_matrix = evaluated_pose_matrices(
        context,
        rig_obj,
        (ik_name,),
    ).get(ik_name)
    if actual_matrix is None:
        return None
    actual_joint = actual_matrix.translation
    projected = start + axis * (
        (actual_joint - start).dot(axis) / axis.length_squared
    )
    actual_bend = actual_joint - projected
    if actual_bend.length_squared <= 0.000001:
        return None
    return _m_mechanics.signed_angle_around_axis(
        actual_bend,
        desired_bend,
        axis,
    )

def correct_ik_bend_plane(
    context,
    rig_obj,
    chain,
    desired_matrices,
    pole_bone=None,
):
    bend_data = ik_snap_bend_data(rig_obj, chain, desired_matrices)
    if bend_data is None:
        return None
    start, axis, _bend_index, _desired_bend = bend_data
    axis_normalized = axis.normalized()
    controller = (
        pole_bone
        if pole_bone is not None
        else rig_obj.pose.bones.get(_m_common.ik_parent_bone_name(chain[0]))
    )
    if controller is None:
        return None

    def apply_delta(angle):
        if pole_bone is not None:
            location = pole_bone.matrix.translation.copy()
            projected = start + axis * (
                (location - start).dot(axis) / axis.length_squared
            )
            radial = location - projected
            if radial.length_squared <= 0.000001:
                return False
            matrix = pole_bone.matrix.copy()
            matrix.translation = (
                projected
                + Matrix.Rotation(angle, 3, axis_normalized) @ radial
            )
            write_snap_matrix(pole_bone, matrix)
        else:
            controller.matrix_basis = (
                controller.matrix_basis
                @ Matrix.Rotation(angle, 4, "Y")
            )
        context.view_layer.update()
        return True

    changed = False
    for _iteration in range(4):
        error = ik_snap_bend_error(
            context,
            rig_obj,
            chain,
            desired_matrices,
        )
        if error is None or abs(error) <= math.radians(0.05):
            break
        delta = max(
            -math.radians(90.0),
            min(math.radians(90.0), error),
        )
        original_matrix = (
            pole_bone.matrix.copy()
            if pole_bone is not None
            else controller.matrix_basis.copy()
        )
        if not apply_delta(delta):
            break
        corrected_error = ik_snap_bend_error(
            context,
            rig_obj,
            chain,
            desired_matrices,
        )
        if (
            corrected_error is not None
            and abs(corrected_error) > abs(error)
        ):
            if pole_bone is not None:
                pole_bone.matrix = original_matrix
            else:
                controller.matrix_basis = original_matrix
            context.view_layer.update()
            if not apply_delta(-delta):
                break
        changed = True
    return controller if changed else None

def correct_ik_root_twist(
    context,
    rig_obj,
    chain,
    desired_matrices,
    ik_constraint=None,
):
    if not chain:
        return None
    parent = rig_obj.pose.bones.get(_m_common.ik_parent_bone_name(chain[0]))
    ik_name = f"{_m_common.IK_PREFIX}{chain[0]}"
    desired_matrix = desired_matrices.get(f"{_m_common.ORG_PREFIX}{chain[0]}")
    if parent is None or desired_matrix is None:
        return None

    def rotation_error():
        actual_matrix = evaluated_pose_matrices(
            context,
            rig_obj,
            (ik_name,),
        ).get(ik_name)
        if actual_matrix is None:
            return None
        axis = desired_matrix.to_3x3() @ Vector((0.0, 1.0, 0.0))
        actual_x = actual_matrix.to_3x3() @ Vector((1.0, 0.0, 0.0))
        desired_x = desired_matrix.to_3x3() @ Vector((1.0, 0.0, 0.0))
        actual_x -= axis * (actual_x.dot(axis) / axis.length_squared)
        desired_x -= axis * (desired_x.dot(axis) / axis.length_squared)
        if (
            actual_x.length_squared <= 0.000001
            or desired_x.length_squared <= 0.000001
        ):
            return None
        return _m_mechanics.signed_angle_around_axis(actual_x, desired_x, axis)

    changed = False
    for _iteration in range(3):
        error = rotation_error()
        if error is None or abs(error) <= math.radians(0.05):
            break
        original_value = (
            ik_constraint.pole_angle
            if ik_constraint is not None
            else parent.matrix_basis.copy()
        )
        if ik_constraint is not None:
            ik_constraint.pole_angle += error
        else:
            parent.matrix_basis = (
                parent.matrix_basis
                @ Matrix.Rotation(error, 4, "Y")
            )
        context.view_layer.update()
        corrected_error = rotation_error()
        if (
            corrected_error is not None
            and abs(corrected_error) > abs(error)
        ):
            if ik_constraint is not None:
                ik_constraint.pole_angle = original_value
            else:
                parent.matrix_basis = original_value
            context.view_layer.update()
            if ik_constraint is not None:
                ik_constraint.pole_angle -= error
            else:
                parent.matrix_basis = (
                    parent.matrix_basis
                    @ Matrix.Rotation(-error, 4, "Y")
                )
            context.view_layer.update()
        changed = True
    if not changed:
        return None
    return ik_constraint if ik_constraint is not None else parent

def draw_bone_color_property(layout, _context, rule, shape_type):
    layout.prop(rule, f"{shape_type}_shape_color", text="")

class SHOTRIG_UL_bone_rules(bpy.types.UIList):
    def filter_items(self, context, data, property_name):
        rules = getattr(data, property_name)
        meta = _m_common.get_props(context).meta_object
        cache = _m_pairing.bone_list_draw_cache(meta, rules) if meta else {}
        matches = _m_common.list_name_matcher(self)
        alphabetical = self.use_filter_sort_alpha
        row_info = {}
        children = {}
        folder_ids = {item.collection_uid for item in rules if item.is_collection_block}
        for index, item in enumerate(rules):
            parent = item.parent_collection_uid if item.parent_collection_uid in folder_ids else ""
            children.setdefault(parent, []).append(index)
        if alphabetical:
            names = [(item.collection_title if item.is_collection_block else item.list_block_name).casefold()
                     for item in rules]
            for siblings in children.values():
                siblings.sort(key=names.__getitem__)
        order = []
        flags = [0] * len(rules)
        visited = set()

        def visit(parent, visible, depth=0, enabled=True):
            for index in children.get(parent, ()):
                if index in visited:
                    continue
                visited.add(index)
                order.append(index)
                item = rules[index]
                row_info[index] = (depth, enabled)
                flags[index] = self.bitflag_filter_item if visible else 0
                if item.is_collection_block:
                    visit(item.collection_uid, visible and item.collection_expanded,
                          depth + 1, enabled and item.local_enabled)

        visit("", True)
        cache["row_info"] = row_info
        for index in range(len(rules)):
            if index not in visited:
                order.append(index)
                flags[index] = self.bitflag_filter_item
        if matches:
            # Search the complete tree without writing the user's fold state.
            for index, item in enumerate(rules):
                hit = (matches(item.collection_title) if item.is_collection_block
                       else matches(item.block_label, item.bone_name))
                flags[index] = self.bitflag_filter_item if hit else 0
            if alphabetical:
                order.sort(key=names.__getitem__)
        new_order = [0] * len(rules)
        for position, index in enumerate(order):
            new_order[index] = position
        return flags, new_order

    def draw_item(
        self,
        context,
        layout,
        _data,
        item,
        _icon,
        _active_data,
        _active_property,
        _index,
    ):
        layout.context_pointer_set("shot_rig_bone_block_row", item)
        if self.layout_type in {"DEFAULT", "COMPACT"}:
            row = layout.row(align=True)
            props = _m_common.get_props(context)
            cache = _m_common.BONE_LIST_DRAW_CACHE.get(props.meta_object.as_pointer(), {}) if props.meta_object else {}
            info = cache.get("row_info", {}).get(_index)
            if info is None:
                ancestors = _m_blocks.collection_block_ancestors(item, props.bone_rules)
                info = (len(ancestors), all(folder.local_enabled for folder in ancestors))
            depth, inherited_enabled = info
            for _ancestor in range(0 if self.filter_name else depth):
                row.label(text="", icon="BLANK1")
            effective_enabled = item.local_enabled and inherited_enabled
            # Never dim the checkbox with its content: changing a layout's
            # active state affects earlier buttons in that layout as well.
            checkbox = row.row(align=True)
            # A native Bool button supports drag-painting adjacent toggles.
            # An operator button commits one target on click/release instead.
            checkbox.operator_context = "INVOKE_DEFAULT"
            toggle = checkbox.operator("shot_rig.set_block_enabled", text="", emboss=False,
                                       icon="CHECKBOX_HLT" if item.local_enabled else "CHECKBOX_DEHLT")
            toggle.owner_name = props.meta_object.name if props.meta_object else ""
            toggle.uid = item.collection_uid if item.is_collection_block else item.bone_uid
            toggle.index = _index
            toggle.folder = item.is_collection_block
            toggle.value = not item.local_enabled
            content = row.row(align=True)
            content.active = effective_enabled
            if item.is_collection_block:
                fold_cell = content.row(align=True)
                fold_cell.operator_context = "INVOKE_DEFAULT"
                fold = fold_cell.operator("shot_rig.set_collection_expanded", text="", emboss=False,
                         icon="TRIA_DOWN" if item.collection_expanded else "TRIA_RIGHT")
                fold.owner_name = props.meta_object.name if props.meta_object else ""
                fold.uid, fold.value = item.collection_uid, not item.collection_expanded
                content.label(text="", **_m_shapes.block_icon(item, "OUTLINER_COLLECTION"))
                _m_shortcuts.draw_inline_rename_field(content, context, item, "collection_title")
                return
            content.label(text="", **_m_shapes.block_icon(item, "BONE_DATA"))
            _m_shortcuts.draw_inline_rename_field(content, context, item, "list_block_name")
            # Blender may construct a different Python UIList wrapper per row.
            matches = cache.get("matches", {})
            key = item.bone_uid or item.bone_name
            if effective_enabled and key not in matches:
                matches[key] = _m_pairing.bone_rule_has_matching_mirror(item, props.meta_object, props.bone_rules,
                    draw_cache=cache.get("settings"))
            if effective_enabled and matches.get(key, False):
                content.label(text="", icon="MOD_MIRROR")
            if _m_rules.keeps_rig_override(item, "shapes"):
                content.label(text="", icon="MESH_DATA")
            if _m_rules.keeps_rig_override(item, "constraints"):
                content.label(text="", icon="CONSTRAINT_BONE")
            if item.ik and item.snap_mapping:
                content.label(text="", icon="CON_CHILDOF")
            if _m_rules.keeps_rig_override(item, "weights"):
                content.label(text="", icon="GROUP_VERTEX")
        else:
            layout.label(text="", icon="BONE_DATA")

def draw_active_bone_rule(layout, context, props, rule):
    if rule.is_collection_block:
        return
    editor_bone = _m_block_editing.bone_block_editor_target(context, props, rule)

    def field(layout, name, **kwargs):
        _m_block_editing.draw_bone_block_editor(layout, rule, editor_bone, name, **kwargs)

    def flag(layout, name, **kwargs):
        # Native checkboxes keep the same alignment with one or many bones selected.
        field(layout, name, **kwargs)

    def dynamics_options(layout, prefix):
        for suffix in ("_stiffness", "_damping", "_gravity", "_fields"):
            field(layout, prefix + suffix, slider=True)
        if getattr(rule, prefix + "_fields"):
            row = layout.row(align=True)
            name = prefix + "_field_collection"
            group = getattr(rule, name)
            row.alert = bool(group and not bpy.data.collections.get(group))
            _m_block_editing.draw_collision_collection(row, rule, editor_bone, name)
        flag(layout, prefix + "_collision")
        if getattr(rule, prefix + "_collision"):
            collection_row = layout.row(align=True)
            name = prefix + "_collection"
            group = getattr(rule, name)
            collection = bpy.data.collections.get(group)
            collection_row.alert = bool(group) and (not collection or not any(
                obj.type == "MESH" for obj in collection.all_objects))
            _m_block_editing.draw_collision_collection(collection_row, rule, editor_bone, name)
            field(layout, prefix + "_radius")

    box = layout.box()
    settings = box.column(align=True)
    detail_split = 0.42

    deform_row = settings.row(align=True)
    deform_split = deform_row.split(factor=detail_split, align=True)
    flag(deform_split, "deform")
    if rule.deform:
        deform_details = deform_split.column(align=True)
        bbone_row = deform_details.row(align=True)
        field(
            bbone_row,
            "bbone_segments",
            text="BB-Segments",
        )
        if rule.bbone_segments > 1:
            flag(bbone_row, "smooth_bb_angle")
        subdivide_row = deform_details.row(align=True)
        field(
            subdivide_row,
            "subdivide",
            text="Subdivide Bones",
        )
        if rule.subdivide > 0:
            flag(subdivide_row, "subdivide_weights", text="Weights")

    relations_row = settings.row(align=True)
    relations_split = relations_row.split(factor=detail_split, align=True)
    flag(relations_split, "relations")
    if rule.relations:
        relations_details = relations_split.column(align=True)
        modes = relations_details.row(align=True)
        visibility_details = modes.column(align=True)
        flag(visibility_details, "hide_children")
        flag(visibility_details, "hide_parent")
        parent_mode_details = modes.column(align=True)
        flag(parent_mode_details, "remove_parent")
        flag(parent_mode_details, "switch_parent")
        if rule.deform and (rule.hide_parent or rule.hide_children):
            flag(relations_details, "keep_deform_bones")

    if rule.relations and rule.switch_parent:
        _m_shapes.switch_parent_display_names(
            props.meta_object,
            rule,
        )
        parent_details = relations_details.column(align=True)
        source_bone = _m_shapes.resolve_rule_bone(props.meta_object, rule)
        original_row = parent_details.row(align=True)
        original_row.enabled = not (
            source_bone is not None
            and source_bone.parent is not None
        )
        original_row.prop_search(
            rule,
            "switch_parent_primary_name",
            props.meta_object.data,
            "bones",
            text="Parent-1",
        )
        root_row = parent_details.row(align=True)
        root_row.enabled = False
        root_row.prop(
            rule,
            "switch_parent_root_display",
            text="Parent-2",
        )
        rule_index = props.active_rule_index
        for parent_index, option in enumerate(rule.switch_parents):
            parent_row = parent_details.row(align=True)
            parent_row.prop_search(
                option,
                "bone_name",
                props.meta_object.data,
                "bones",
                text=f"Parent-{parent_index + 3}",
            )
            remove_parent = parent_row.operator(
                "shot_rig.remove_switch_parent",
                text="",
                icon="X",
            )
            remove_parent.rule_index = rule_index
            remove_parent.parent_index = parent_index
        add_parent = parent_details.operator(
            "shot_rig.add_switch_parent",
            text="Add Parent",
            icon="ADD",
        )
        add_parent.rule_index = rule_index

    flag(settings, "switch_direction")

    tweak_split = settings.row(align=True).split(factor=detail_split, align=True)
    flag(tweak_split, "tweak")
    if rule.tweak:
        details = tweak_split.column(align=True)
        flag(details, "tweak_dynamics")
        if rule.tweak_dynamics:
            dynamics_options(details, "tweak")

    target_row = settings.row(align=True)
    target_row.enabled = not (
        rule.fk
        or rule.ik
        or rule.spline_ik
    )
    target_split = target_row.split(factor=detail_split, align=True)
    flag(target_split, "target")

    fk_row = settings.row(align=True)
    fk_row.enabled = not rule.target
    fk_split = fk_row.split(factor=detail_split, align=True)
    flag(fk_split, "fk")
    if rule.fk:
        fk_details = fk_split.column(align=True)
        flag(fk_details, "damped_track")
        if rule.damped_track:
            dynamics_options(fk_details, "dynamics")

    ik_row = settings.row(align=True)
    ik_row.enabled = not rule.target
    ik_split = ik_row.split(factor=detail_split, align=True)
    flag(ik_split, "ik")
    if rule.ik:
        flag(ik_split, "snap_mapping")
        if rule.snap_mapping:
            mapping = settings.box().column(align=True)
            _m_block_editing.draw_snap_reference(mapping, rule, editor_bone, "snap_parent", props.meta_object)
            if rule.fk:
                header = mapping.row(align=True)
                flag(header, "snap_compensate")
                if rule.snap_compensate:
                    idx = next(i for i, block in enumerate(props.bone_rules) if block == rule)
                    header.operator("shot_rig.snap_link", text="", icon="ADD").rule_index = idx
                    for field_name in ("snap_controller", "snap_source"):
                        _m_block_editing.draw_snap_reference(mapping, rule, editor_bone, field_name, props.meta_object)
                    for i, link in enumerate(rule.snap_links):
                        row = mapping.row(align=True)
                        fields = row.column(align=True)
                        for field_name in ("snap_controller", "snap_source"):
                            _m_block_editing.draw_snap_reference(fields, link, None, field_name, props.meta_object)
                        op = row.operator("shot_rig.snap_link", text="", icon="X")
                        op.rule_index, op.remove_index = idx, i

    spl_row = settings.row(align=True)
    spl_row.enabled = not rule.target
    spl_split = spl_row.split(factor=detail_split, align=True)
    flag(spl_split, "spline_ik")
    if rule.spline_ik:
        field(
            spl_split,
            "spline_control_count",
            text=(
                "No Middle"
                if rule.spline_control_count == 0
                else "Middle Controls"
            ),
        )

    region_width = getattr(context.region, "width", 800)
    compact = region_width < 460 * context.preferences.system.ui_scale
    if compact:
        # Keep the long label readable without shifting the details column.
        flag(settings, "keep_rig_overrides")
    else:
        keep_split = settings.row(align=True).split(factor=detail_split, align=True)
        flag(keep_split, "keep_rig_overrides")
    if rule.keep_rig_overrides:
        if compact:
            keep_split = settings.row(align=True).split(factor=detail_split, align=True)
            keep_split.label(text="")
        keep_options = keep_split.column(align=True)
        for option in _m_rules.KEEP_RIG_OPTIONS:
            if option != "relations":
                flag(keep_options, "keep_rig_" + option)

    box.separator()
    shapes_box = box.box()
    shapes_title = shapes_box.row(align=True)
    shapes_title.prop(
        rule,
        "shapes_collapsed",
        text="",
        icon=(
            "RIGHTARROW"
            if rule.shapes_collapsed
            else "DOWNARROW_HLT"
        ),
        emboss=False,
    )
    shapes_title.label(text="Bone Shapes")

    if rule.shapes_collapsed:
        return
    # This is a display filter only. Hidden shape settings must survive
    # toggles, storage, copy/mirror and regeneration.
    shape_rows = tuple(
        (kind, label) for kind, label in _m_common.BONE_SHAPE_LABELS
        if _m_blocks.bone_shape_is_enabled(rule, kind)
    )
    if not shape_rows:
        return
    shapes_box.prop(rule, "shape_collection")
    if rule.shape_collection == "__NONE__":
        return

    for shape_type, label in shape_rows:
        shape_box = shapes_box.box()
        shape_row = shape_box.row(align=True)
        shape_split = shape_row.split(
            factor=0.16,
            align=True,
        )
        shape_split.label(text=label, text_ctxt=_m_localization.CONTEXT)
        shape_fields = shape_split.grid_flow(
            columns=2 if compact else 3,
            even_columns=True,
            even_rows=True,
            align=True,
        )
        shape_fields.prop(
            rule,
            f"{shape_type}_shape_object",
            text="",
        )
        draw_bone_color_property(
            shape_fields,
            context,
            rule,
            shape_type,
        )
        if _m_blocks.bone_shape_scale_is_available(rule, shape_type):
            scale = (shape_box if compact else shape_fields).row(align=True)
            field(scale, f"{shape_type}_shape_uniform_scale", text="Scale")
        elif not compact:
            shape_fields.label(text="")

        if getattr(rule, f"{shape_type}_shape_color") == "CUSTOM":
            color_row = shape_box.row(align=True)
            color_row.prop(
                rule,
                f"{shape_type}_shape_color_normal",
                text="Regular",
            )
            color_row.prop(
                rule,
                f"{shape_type}_shape_color_select",
                text="Select",
            )
            color_row.prop(
                rule,
                f"{shape_type}_shape_color_active",
                text="Active",
            )

def _reuse_matching_ik(context, rig, rule, chain, followers, desired, shared, *, baking=False):
    """Try the existing IK controls before fitting an ambiguous goal/pole."""
    key = _m_visibility.ik_fk_property_key(rule)
    if (not _m_common.id_data_is_editable(rig) or key not in rig
            or current_chain_system(rig, rule) != "FK"
            or not rig.pose.bones.get(_m_common.ik_target_bone_name(chain[-1]))):
        return False
    # The first follower (e.g. the foot) is driven by the goal itself.
    # Independent followers like toes must not force a new pole solution.
    core = []
    for source in (*chain, *followers[:1]):
        names = org_segment_names_for_source(rig, source)
        if not names or any(name not in desired for name in names):
            return False
        core.extend(names)

    original = rig[key]
    ik_value = system_value_for_rule(rule, "IK")
    rotations = {bone: _local_rotation(rig, bone) for bone in shared}
    restore = None
    try:
        # Evaluate the real destination, including stretch and IK Rotation.
        # The probe must not key the switch or change selection/visibility.
        set_bake_system_value(context, rig, rule, ik_value)
        actual = evaluated_pose_matrices(context, rig, desired)
        if current_chain_system(rig, rule) != "IK" or actual.keys() != desired.keys():
            return False

        def matches(name):
            # Compare the full basis (including twist, scale and shear) as
            # well as translation. A rounded 100% in Info is not sufficient.
            return all((a - b).length <= 1e-5
                       for a, b in zip(actual[name].col, desired[name].col))

        if not all(matches(name) for name in core):
            # A mapped foot can rotate without the knee moving. Try just
            # its master against the live solver before moving the pole.
            target = rig.pose.bones[_m_common.ik_target_bone_name(chain[-1])]
            if not (followers and target.parent
                    and target.parent.name == _m_snap_mapping.for_system(rig, rule).get("parent")):
                return False
            foot = _m_common.generated_bone_name(_m_common.ORG_PREFIX, followers[0])
            if foot not in desired:
                return False
            control = ik_snap_control(rig, target)
            if control == target:
                return False
            from .system_bake import control_channels
            restore = control_channels(control)
            if not align_ik_snap_control(context, rig, target, control, desired[foot]):
                return False
            actual = evaluated_pose_matrices(context, rig, desired)
            if not matches(foot) and not rig.get(_m_visibility.stretch_property_key(rule), False):
                # Without stretch the solver's endpoint can differ slightly
                # from the IK goal. Correct the measured positional residual
                # and still require a match of the entire solved chain.
                corrected = desired[foot].copy()
                corrected.translation = target.head + (desired[foot].translation - actual[foot].translation)
                if not align_ik_snap_control(context, rig, target, control, corrected):
                    return False
                actual = evaluated_pose_matrices(context, rig, desired)
            if not all(matches(name) for name in core):
                return False
            restore = None
        fit_followers = any(not matches(name) for name in desired.keys() - set(core))
    finally:
        if restore:
            for path, values in restore.items():
                setattr(control, path, values)
        set_bake_system_value(context, rig, rule, original)

    if baking:
        set_bake_system_value(context, rig, rule, ik_value)
    else:
        set_ik_fk_value(context, rule, ik_value)
    preferred = _match_shared_rotations(context, rig, shared, rotations)
    if fit_followers or preferred:
        snap_follow_controls(context, rig, _m_common.IK_PREFIX, followers[1:], desired, preferred=preferred)
    if baking:
        return True
    if auto_keying_enabled(context):
        props = _m_common.get_props(context)
        for bone in target_system_pose_bones(
            context, rig, props.meta_object, rule, props.bone_rules, "IK",
        ):
            keyframe_pose_transform(bone)
    message, severity = snap_result_message(
        "FK", "IK", rule.rig_chain_name or rule.bone_name,
        *snap_pose_error(context, rig, desired),
    )
    _m_common.set_status(context, message, severity == "ERROR", severity=severity)
    return True


class SHOTRIG_OT_snap_ik_fk(bpy.types.Operator):
    bl_idname = "shot_rig.snap_ik_fk"
    bl_label = "Snap IK/FK"
    bl_description = "Switch between FK and IK while matching the current visible pose."
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    direction: bpy.props.EnumProperty(
        items=(
            ("IK_TO_FK", "IK to FK", ""),
            ("FK_TO_IK", "FK to IK", ""),
        )
    )
    source_system: bpy.props.StringProperty(default="")
    target_system: bpy.props.StringProperty(default="")

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        return (
            context.mode == "POSE"
            and (
                props.rig_object == context.object
                or _m_storage.rig_has_runtime_rules(context.object)
            )
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            _m_common.set_status(context, "IK/FK block was not found.", True)
            return {"CANCELLED"}

        rule = props.bone_rules[self.rule_index]
        chain = _m_visibility.rule_ik_chain_names(props.meta_object, rule, props.bone_rules)
        rig_obj = _m_pairing.current_pose_rig(context, props)
        if rig_obj is None or rig_obj.type != "ARMATURE":
            _m_common.set_status(context, "Runtime RIG was not found.", True)
            return {"CANCELLED"}
        if not chain:
            _m_common.set_status(context, f"IK chain for {rule.bone_name} is empty.", True)
            return {"CANCELLED"}

        follow_chain = ik_follow_chain_names(
            props.meta_object,
            rule,
            props.bone_rules,
        )
        org_names = org_segment_names_for_sources(
            rig_obj,
            list(chain) + list(follow_chain),
        )
        org_matrices = evaluated_pose_matrices(context, rig_obj, org_names)
        source_label = self.source_system or (
            "IK" if self.direction == "IK_TO_FK" else "FK"
        )
        target_label = self.target_system or (
            "FK" if self.direction == "IK_TO_FK" else "IK"
        )
        shared = (shared_snap_controls(rig_obj, props.bone_rules, follow_chain, rule)
                  if {source_label, target_label} == {"FK", "IK"} else {})
        if (self.direction == "FK_TO_IK" and source_label == "FK" and target_label == "IK"
                and _reuse_matching_ik(context, rig_obj, rule, chain, follow_chain, org_matrices, shared)):
            return {"FINISHED"}
        matched_fk = (*chain, *follow_chain) if self.direction == "IK_TO_FK" else ()
        with _m_dynamics.match_fk_pose(rig_obj, matched_fk):
            result = self.match_pose(context, rig_obj, rule, chain, follow_chain, org_matrices,
                                     self.direction, source_label, target_label, shared=shared)
        return {"CANCELLED"} if result is None else {"FINISHED"}

    @staticmethod
    def match_pose(context, rig_obj, rule, chain, follow_chain, org_matrices,
                   direction, source_label, target_label, *, baking=False, shared=None):
        """Match one pre-evaluated pose. Baking provides its own sample and keys."""
        def switch(value):
            if baking:
                set_bake_system_value(context, rig_obj, rule, value)
            else:
                set_ik_fk_value(context, rule, value)

        org_names = tuple(org_matrices)
        shared = shared or {}
        rotations = {bone: _local_rotation(rig_obj, bone) for bone in shared}
        successor_name = follow_chain[0] if follow_chain else ""
        changed = []

        if direction == "IK_TO_FK" and source_label == "MIXED":
            org_matrices = mixed_fk_joint_matrices(rig_obj, chain, org_matrices)
        from_spline = direction == "IK_TO_FK" and source_label == "SPL"
        transfer_stretch = from_spline or (
            direction == "IK_TO_FK"
            and (baking or (source_label == "IK" and rig_obj.get(_m_visibility.stretch_property_key(rule), False)))
            and any(
                abs(org_matrices[name].to_3x3().col[1].length - 1.0) > 1e-4
                for name in org_segment_names_for_sources(rig_obj, chain)
                if name in org_matrices
            )
        )
        # Bake fits the real destination solver, not a temporary rigid IK
        # solve. Toggling stretch drivers can also re-evaluate the source Action.
        stretch_states = [] if baking or transfer_stretch else mute_ik_stretch_for_snap(
            rig_obj,
            chain,
            follow_chain,
        )
        context.view_layer.update()
        if direction == "IK_TO_FK":
            try:
                if transfer_stretch or baking:
                    # Work in the final FK hierarchy. A following control can
                    # be parented to an ORG that changes as systems switch.
                    switch(0.0)
                changed_bones = snap_fk_chain_to_matrices(
                    context,
                    rig_obj,
                    chain,
                    org_matrices,
                    transfer_stretch=transfer_stretch,
                    from_spline=from_spline,
                )
                if not (transfer_stretch or baking):
                    switch(0.0)
                if follow_chain:
                    preferred = _match_shared_rotations(context, rig_obj, shared, rotations)
                    changed_bones.extend(
                        snap_fk_chain_to_matrices(
                            context,
                            rig_obj,
                            follow_chain,
                            org_matrices,
                            transfer_stretch=transfer_stretch,
                            followers=True,
                            preferred=preferred,
                        )
                    )
                changed = changed_bones
                if baking:
                    return changed
                location_error, rotation_error, reference_size = snap_pose_error(
                    context,
                    rig_obj,
                    {
                        bone_name: org_matrices[bone_name]
                        for bone_name in org_names
                        if bone_name in org_matrices
                    },
                )
                if auto_keying_enabled(context):
                    for pose_bone in changed_bones:
                        keyframe_pose_transform(pose_bone)
                message, snap_severity = snap_result_message(
                    source_label,
                    target_label,
                    rule.rig_chain_name or rule.bone_name,
                    location_error,
                    rotation_error,
                    reference_size,
                )
                _m_common.set_status(
                    context,
                    message,
                    snap_severity == "ERROR",
                    severity=snap_severity,
                )
            finally:
                restore_ik_stretch_states(stretch_states)
                context.view_layer.update()
        else:
            try:
                if baking:
                    switch(system_value_for_rule(rule, "IK"))
                end_name = chain[-1]
                end_org_name = f"{_m_common.ORG_PREFIX}{end_name}"
                target = rig_obj.pose.bones.get(_m_common.ik_target_bone_name(end_name))
                successor_org_name = (
                    f"{_m_common.ORG_PREFIX}{successor_name}"
                    if successor_name
                    else ""
                )
                target_matrix = None
                if target and successor_org_name in org_matrices:
                    target_matrix = org_matrices[successor_org_name]
                elif target and end_org_name in org_matrices:
                    end_segment_names = org_segment_names_for_source(
                        rig_obj,
                        end_name,
                    )
                    end_segment_name = (
                        end_segment_names[-1]
                        if end_segment_names
                        else end_org_name
                    )
                    target_matrix = org_matrices[end_segment_name].copy()
                    end_position = org_source_tail_position(
                        rig_obj,
                        end_name,
                        org_matrices,
                    )
                    if end_position is not None:
                        target_matrix.translation = end_position
                if target_matrix is not None:
                    snap_control = ik_snap_control(rig_obj, target)
                    if not align_ik_snap_control(context, rig_obj, target, snap_control, target_matrix):
                        _m_common.set_status(
                            context, "The IK target could not be matched through its parent control.", True,
                        )
                        return None
                    changed.append(snap_control)
                    if auto_keying_enabled(context):
                        keyframe_pose_transform(snap_control)
                elif baking:
                    return None

                pole = ik_pole_for_target(rig_obj, end_name)
                org_chain = [
                    rig_obj.pose.bones.get(f"{_m_common.ORG_PREFIX}{bone_name}")
                    for bone_name in chain
                ]
                org_chain = [bone for bone in org_chain if bone]
                if pole and len(org_chain) == len(chain):
                    chain_end_position = org_source_tail_position(
                        rig_obj,
                        chain[-1],
                        org_matrices,
                    )
                    pole_matrix = pole.matrix.copy()
                    pole_matrix.translation = calculate_pole_position(
                        org_matrices,
                        org_chain,
                        pole.head.copy(),
                        chain_end_position,
                    )
                    write_snap_matrix(pole, pole_matrix)
                    context.view_layer.update()

                parent = rig_obj.pose.bones.get(
                    _m_common.ik_parent_bone_name(chain[0])
                )
                root_org_matrix = org_matrices.get(
                    f"{_m_common.ORG_PREFIX}{chain[0]}"
                )
                if parent and root_org_matrix is not None:
                    if pole:
                        parent_matrix = parent.matrix.copy()
                        parent_matrix.translation = root_org_matrix.translation
                        parent.matrix = parent_matrix
                    else:
                        set_pose_location_rotation(parent, root_org_matrix, internal=True)
                    context.view_layer.update()

                changed_bend_control = None
                changed_twist_control = None
                if pole:
                    match_ik_pole_to_matrix(
                        context,
                        rig_obj,
                        chain,
                        pole,
                        root_org_matrix,
                    )
                    changed_bend_control = pole
                else:
                    for _snap_iteration in range(4):
                        changed_bend_control = (
                            correct_ik_bend_plane(
                                context,
                                rig_obj,
                                chain,
                                org_matrices,
                            )
                            or changed_bend_control
                        )
                        changed_twist_control = (
                            correct_ik_root_twist(
                                context,
                                rig_obj,
                                chain,
                                org_matrices,
                            )
                            or changed_twist_control
                        )
                if auto_keying_enabled(context):
                    if pole:
                        keyframe_pose_transform(pole)
                    if parent:
                        keyframe_pose_transform(parent)
                    if changed_twist_control:
                        keyframe_pose_transform(changed_twist_control)
                    elif changed_bend_control:
                        keyframe_pose_transform(changed_bend_control)

                if not baking:
                    switch(system_value_for_rule(rule, "IK"))
                if not baking and parent and root_org_matrix is not None:
                    if pole:
                        parent_matrix = parent.matrix.copy()
                        parent_matrix.translation = root_org_matrix.translation
                        parent.matrix = parent_matrix
                    else:
                        set_pose_location_rotation(parent, root_org_matrix, internal=True)
                    context.view_layer.update()
                if stretch_states:
                    restore_ik_stretch_states(stretch_states)
                    stretch_states = []
                    context.view_layer.update()
                # Followers can read the evaluated ORG of a sibling control.
                # Fit them only after the actual destination system is active.
                preferred = _match_shared_rotations(context, rig_obj, shared, rotations)
                changed_follow_bones = snap_follow_controls(
                    context, rig_obj, _m_common.IK_PREFIX, follow_chain[1:], org_matrices,
                    preferred=preferred,
                )
                changed.extend(bone for bone in (pole, parent, changed_bend_control, changed_twist_control) if bone)
                changed.extend(changed_follow_bones)
                if baking:
                    return changed
                location_error, rotation_error, reference_size = snap_pose_error(
                    context,
                    rig_obj,
                    {
                        bone_name: org_matrices[bone_name]
                        for bone_name in org_names
                        if bone_name in org_matrices
                    },
                )
                if auto_keying_enabled(context):
                    for pose_bone in changed_follow_bones:
                        keyframe_pose_transform(pose_bone)
                message, snap_severity = snap_result_message(
                    source_label,
                    target_label,
                    rule.rig_chain_name or rule.bone_name,
                    location_error,
                    rotation_error,
                    reference_size,
                )
                _m_common.set_status(
                    context,
                    message,
                    snap_severity == "ERROR",
                    severity=snap_severity,
                )
            finally:
                restore_ik_stretch_states(stretch_states)
                context.view_layer.update()

        context.view_layer.update()
        return changed

class SHOTRIG_OT_set_chain_system(bpy.types.Operator):
    bl_idname = "shot_rig.set_chain_system"
    bl_label = "Set Chain System"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    system: bpy.props.EnumProperty(
        translation_context=_m_localization.CONTEXT,
        items=(
            ("FK", "FK", ""),
            ("IK", "IK", ""),
            ("SPL", "SPL", ""),
        )
    )

    @classmethod
    def description(cls, _context, properties):
        message = {
            "FK": "Switch to forward kinematics: pose the chain by rotating the individual controls",
            "IK": "Switch to inverse kinematics: pose the chain by moving its target",
            "SPL": "Switch to spline IK: pose the chain with curve controls",
        }.get(properties.system, "Switch the active kinematics system for this chain")
        return _m_localization.tooltip(message)

    @classmethod
    def poll(cls, context):
        props = getattr(getattr(context, "scene", None), "shot_rig_props", None)
        if props is None:
            return False
        rig_obj = _m_pairing.current_pose_rig(context, props)
        return (
            context.mode == "POSE"
            and rig_obj is not None
            and context.object == rig_obj
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            _m_common.set_status(context, "Chain block was not found.", True)
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        if self.system == "FK" and not rule.fk:
            return {"CANCELLED"}
        if self.system == "IK" and not rule.ik:
            return {"CANCELLED"}
        if self.system == "SPL" and not rule.spline_ik:
            return {"CANCELLED"}
        value = system_value_for_rule(rule, self.system)
        set_ik_fk_value(context, rule, value)
        _m_common.set_status(
            context,
            f"{rule.rig_chain_name or rule.bone_name}: switched to {self.system}.",
            False,
        )
        return {"FINISHED"}

class SHOTRIG_OT_set_parent_switch(bpy.types.Operator):
    bl_idname = "shot_rig.set_parent_switch"
    bl_label = "Set Parent"
    bl_description = (
        "Switch the active parent without matching the visible pose; "
        "use the magnet button when the control must stay in place"
    )
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    parent_index: bpy.props.IntProperty()

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        rig_obj = _m_pairing.current_pose_rig(context, props)
        return (
            context.mode in {"OBJECT", "POSE"}
            and rig_obj is not None
            and context.object == rig_obj
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            _m_common.set_status(
                context,
                (
                    "Problem: Parent was not switched.\n"
                    "Context: The target Bone Block was not found.\n"
                    "Action: Regenerate the RIG and try again."
                ),
                True,
            )
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        rig_obj = _m_pairing.current_pose_rig(context, props)
        if rig_obj is None or rig_obj.type != "ARMATURE":
            _m_common.set_status(
                context,
                (
                    "Problem: Parent was not switched.\n"
                    f"Context: Target Bone Block: {rule.bone_name}.\n"
                    "Action: Open the generated RIG in Pose Mode."
                ),
                True,
            )
            return {"CANCELLED"}
        parent_names = _m_shapes.switch_parent_display_names(
            props.meta_object,
            rule,
        )
        if not 0 <= self.parent_index < len(parent_names):
            return {"CANCELLED"}
        current_value = _m_visibility.parent_switch_normalized_value(
            rig_obj,
            _m_visibility.parent_switch_property_key(rule),
            len(parent_names),
        )
        target_value = _m_visibility.parent_switch_value_for_index(
            self.parent_index,
            len(parent_names),
        )
        if abs(current_value - target_value) <= 0.000001:
            _m_common.set_status(
                context,
                (
                    f"Result: Parent remains {parent_names[self.parent_index]}.\n"
                    f"Context: Bone Block: {rule.bone_name}; "
                    "the selected parent was already active.\n"
                    "Action: No action required."
                ),
                False,
            )
            return {"FINISHED"}
        property_key = _m_visibility.parent_switch_property_key(rule)
        if not _m_visibility.set_parent_switch_id_property(
            rig_obj,
            property_key,
            target_value,
            len(parent_names),
        ):
            _m_common.set_status(
                context,
                "Problem: Parent property is read-only.\n"
                f"Context: Bone Block: {rule.bone_name}; linked RIG has no editable override.\n"
                "Action: Create a Library Override for the RIG object.",
                True,
            )
            return {"CANCELLED"}
        _m_visibility.update_parent_switch_constraints(rig_obj)
        context.view_layer.update()
        if auto_keying_enabled(context):
            keyframe_rig_system_property(rig_obj, property_key)
        _m_common.set_status(
            context,
            (
                f"Result: Parent switched to {parent_names[self.parent_index]}.\n"
                f"Context: Bone Block: {rule.bone_name}; visual pose was not matched.\n"
                "Action: Use the magnet button when the control must stay in place."
            ),
            False,
        )
        return {"FINISHED"}

class SHOTRIG_OT_snap_parent_switch(bpy.types.Operator):
    bl_idname = "shot_rig.snap_parent_switch"
    bl_label = "Snap Parent"
    bl_description = "Switch parent while preserving the current visible control pose"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    parent_index: bpy.props.IntProperty()

    @classmethod
    def poll(cls, context):
        return SHOTRIG_OT_snap_ik_fk.poll(context)

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            _m_common.set_status(context, "Parent Switch block was not found.", True)
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        rig_obj = _m_pairing.current_pose_rig(context, props)
        parent_names = _m_shapes.switch_parent_display_names(props.meta_object, rule)
        if (
            rig_obj is None
            or rig_obj.type != "ARMATURE"
            or not 0 <= self.parent_index < len(parent_names)
        ):
            return {"CANCELLED"}
        property_key = _m_visibility.parent_switch_property_key(rule)
        current_value = _m_visibility.parent_switch_normalized_value(
            rig_obj,
            property_key,
            len(parent_names),
        )
        target_value = _m_visibility.parent_switch_value_for_index(
            self.parent_index,
            len(parent_names),
        )
        if abs(current_value - target_value) <= 0.000001:
            _m_common.set_status(
                context,
                f"Result: Parent remains {parent_names[self.parent_index]}.\n"
                f"Context: Bone Block: {rule.bone_name}.\n"
                "Action: No snap was required.",
            )
            return {"FINISHED"}
        control_pose_bone = rig_obj.pose.bones.get(
            _m_rules.switch_parent_control_bone_name(props.meta_object, rule, rig_obj)
        )
        if control_pose_bone is None:
            _m_common.set_status(
                context,
                "Problem: Parent was not snapped.\n"
                f"Context: Control for Bone Block {rule.bone_name} is missing.\n"
                "Action: Regenerate the RIG and try again.",
                True,
            )
            return {"CANCELLED"}
        preserved_matrix = evaluated_pose_matrices(
            context,
            rig_obj,
            (control_pose_bone.name,),
        ).get(control_pose_bone.name)
        preserved_basis = control_pose_bone.matrix_basis.copy()
        if not _m_visibility.set_parent_switch_id_property(
            rig_obj,
            property_key,
            target_value,
            len(parent_names),
        ):
            _m_common.set_status(
                context,
                "Problem: Parent property is read-only.\n"
                f"Context: Bone Block: {rule.bone_name}; linked RIG has no editable override.\n"
                "Action: Create a Library Override for the RIG object.",
                True,
            )
            return {"CANCELLED"}
        _m_visibility.update_parent_switch_constraints(rig_obj)
        context.view_layer.update()
        position_preserved = restore_pose_bone_matrix_after_parent_switch(
            context,
            rig_obj,
            control_pose_bone,
            preserved_matrix,
        )
        if not position_preserved:
            _m_visibility.set_parent_switch_id_property(
                rig_obj,
                property_key,
                current_value,
                len(parent_names),
            )
            _m_visibility.update_parent_switch_constraints(rig_obj)
            control_pose_bone.matrix_basis = preserved_basis
            context.view_layer.update()
            _m_common.set_status(
                context,
                "Problem: Parent was not snapped because the visible transform could not be preserved.\n"
                f"Context: Bone Block: {rule.bone_name}.\n"
                "Action: Review the generated constraints; the previous parent was restored.",
                True,
            )
            return {"CANCELLED"}
        if auto_keying_enabled(context):
            keyframe_rig_system_property(rig_obj, property_key)
            keyframe_pose_transform(control_pose_bone)
        context.view_layer.update()
        _m_common.set_status(
            context,
            f"Result: Parent snapped to {parent_names[self.parent_index]}.\n"
            f"Context: Bone Block: {rule.bone_name}; visible pose preserved.\n"
            "Action: No action required.",
        )
        return {"FINISHED"}

class SHOTRIG_OT_snap_chain_system(bpy.types.Operator):
    bl_idname = "shot_rig.snap_chain_system"
    bl_label = "Snap Chain System"
    bl_description = "Switch to the chosen system and match the current pose"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    source_system: bpy.props.EnumProperty(
        translation_context=_m_localization.CONTEXT,
        items=(("FK", "FK", ""), ("IK", "IK", ""), ("SPL", "SPL", ""))
    )
    target_system: bpy.props.EnumProperty(
        translation_context=_m_localization.CONTEXT,
        items=(("FK", "FK", ""), ("IK", "IK", ""), ("SPL", "SPL", ""))
    )

    @classmethod
    def poll(cls, context):
        return SHOTRIG_OT_snap_ik_fk.poll(context)

    def execute(self, context):
        if self.source_system == self.target_system:
            return {"CANCELLED"}
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            _m_common.set_status(context, "Chain block was not found.", True)
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        rig_obj = _m_pairing.current_pose_rig(context, props)
        if rig_obj is None or rig_obj.type != "ARMATURE":
            _m_common.set_status(context, "Runtime RIG was not found.", True)
            return {"CANCELLED"}
        if not rule_supports_system(rule, self.source_system):
            _m_common.set_status(context, f"{self.source_system} system is not enabled for this block.", True)
            return {"CANCELLED"}
        if not rule_supports_system(rule, self.target_system):
            _m_common.set_status(context, f"{self.target_system} system is not enabled for this block.", True)
            return {"CANCELLED"}

        set_ik_fk_value_unkeyed(
            context,
            rig_obj,
            rule,
            system_value_for_rule(rule, self.source_system),
        )
        context.view_layer.update()

        if self.target_system == "FK":
            return bpy.ops.shot_rig.snap_ik_fk(
                rule_index=self.rule_index,
                direction="IK_TO_FK",
                source_system=self.source_system,
                target_system=self.target_system,
            )
        if self.target_system == "IK":
            return bpy.ops.shot_rig.snap_ik_fk(
                rule_index=self.rule_index,
                direction="FK_TO_IK",
                source_system=self.source_system,
                target_system=self.target_system,
            )

        if not rule.spline_ik:
            _m_common.set_status(context, "SPL system is not enabled for this block.", True)
            return {"CANCELLED"}
        chain = _m_visibility.rule_ik_chain_names(props.meta_object, rule, props.bone_rules)
        if not chain:
            _m_common.set_status(context, f"SPL chain for {rule.bone_name} is empty.", True)
            return {"CANCELLED"}

        follow_chain = ik_follow_chain_names(
            props.meta_object,
            rule,
            props.bone_rules,
        )
        org_names = org_segment_names_for_sources(
            rig_obj,
            list(chain) + list(follow_chain),
        )
        org_matrices = evaluated_pose_matrices(context, rig_obj, org_names)
        changed_bones = snap_spline_controls_to_matrices(
            context,
            rig_obj,
            props.meta_object,
            rule,
            chain,
            org_matrices,
        )
        if not changed_bones:
            _m_common.set_status(
                context,
                "SPL controls were not found for this block.",
                True,
            )
            return {"CANCELLED"}
        if auto_keying_enabled(context):
            for pose_bone in changed_bones:
                keyframe_pose_transform(pose_bone)
        set_ik_fk_value(context, rule, 1.0)
        changed_follow_bones = snap_follow_controls(
            context, rig_obj, _m_common.SPL_PREFIX, follow_chain, org_matrices,
        )
        if auto_keying_enabled(context):
            for pose_bone in changed_follow_bones:
                keyframe_pose_transform(pose_bone)
        location_error, rotation_error, reference_size = snap_pose_error(
            context,
            rig_obj,
            {
                bone_name: org_matrices[bone_name]
                for bone_name in org_names
                if bone_name in org_matrices
            },
        )
        message, snap_severity = snap_result_message(
            self.source_system,
            "SPL",
            rule.rig_chain_name or rule.bone_name,
            location_error,
            rotation_error,
            reference_size,
        )
        _m_common.set_status(
            context,
            message,
            snap_severity == "ERROR",
            severity=snap_severity,
        )
        return {"FINISHED"}

class SHOTRIG_OT_key_controls(bpy.types.Operator):
    bl_idname = "shot_rig.key_controls"
    bl_label = "Insert Key"
    bl_description = (
        "Key only Shot_Rig UI properties "
        "(FK/IK/SPL, Dynamics Influence, IK Stretch, IK Rotation, Parent Switch, and Custom Properties)"
    )
    bl_options = {"UNDO"}

    selected_only: bpy.props.BoolProperty(
        name="Selected Only",
        translation_context=_m_localization.CONTEXT,
        default=False,
    )

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        rig_obj = _m_pairing.current_pose_rig(context, props)
        return (
            context.mode == "POSE"
            and rig_obj is not None
            and context.object == rig_obj
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        rig_obj = _m_pairing.current_pose_rig(context, props)
        if rig_obj is None or rig_obj.type != "ARMATURE":
            _m_common.set_status(context, "Runtime RIG was not found.", True)
            return {"CANCELLED"}

        migrated_channels = migrate_shot_rig_system_property_channels(
            rig_obj,
            props.bone_rules,
            preserve_unbound=True,
        )
        keyed_properties = keyframe_rig_system_properties(rig_obj)
        keyed_custom_properties = keyframe_generated_custom_properties(
            rig_obj,
            props.meta_object,
            props.bone_rules,
        )

        message = (
            f"Shot_Rig UI keyed: {keyed_properties} system propert"
            f"{'y' if keyed_properties == 1 else 'ies'} and "
            f"{keyed_custom_properties} Custom Propert"
            f"{'y' if keyed_custom_properties == 1 else 'ies'}."
        )
        if migrated_channels:
            message += f"\nNormalized {migrated_channels} channel(s)."
        _m_common.set_status(context, message, False)
        retarget_owner = _m_retarget.retarget_context_rig(context) or rig_obj
        if retarget_owner:
            _m_retarget.set_retarget_status(retarget_owner, message)
        return {"FINISHED"}

class SHOTRIG_OT_delete_control_keys(bpy.types.Operator):
    bl_idname = "shot_rig.delete_control_keys"
    bl_label = "Delete Key"
    bl_description = "Delete only Shot_Rig UI keys at the current frame in the active Action slot"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return SHOTRIG_OT_key_controls.poll(context)

    def execute(self, context):
        props = _m_common.get_props(context)
        rig = _m_pairing.current_pose_rig(context, props)
        ad = rig.animation_data
        deleted = 0
        if ad and ad.action and ad.action_slot:
            # Do not run channel migration here: that could affect other frames.
            frame = context.scene.frame_current + context.scene.frame_subframe
            for channels in (rig_system_channels(rig),
                             generated_custom_channels(rig, props.meta_object, props.bone_rules)):
                for owner, key in channels:
                    try:
                        deleted += int(owner.keyframe_delete(data_path=_m_common.id_property_path(key), frame=frame))
                    except (KeyError, TypeError, ValueError, RuntimeError):
                        continue
        message = f"Shot_Rig UI properties unkeyed at current frame: {deleted}."
        _m_common.set_status(context, message, False)
        _m_retarget.set_retarget_status(_m_retarget.retarget_context_rig(context) or rig, message)
        return {"FINISHED"}


def object_or_pose_bake_rig(context):
    if context.mode not in {"OBJECT", "POSE"}:
        return None
    props = _m_common.get_props(context)
    rig_obj = _m_pairing.current_pose_rig(context, props)
    if (
        rig_obj is None
        or rig_obj.type != "ARMATURE"
        or context.object != rig_obj
    ):
        return None
    return rig_obj

def sample_managed_control_bake_channels(scene, controls, channel_types, frame_start, frame_end):
    """Keep local offsets where generated Tweak/BB constraints stay active."""
    from . import operators

    adjusters = (_m_common.TWEAK_START_PREFIX, _m_common.TWEAK_END_PREFIX, _m_common.TWEAK_MERGED_PREFIX,
                 _m_common.BBSH_PREFIX, _m_common.BBEH_PREFIX)
    controls = [bone for bone in controls if bone.name.startswith(adjusters)
                and any(operators.constraint_is_shot_rig_managed(bone, c, bone.id_data)
                        for c in bone.constraints)]
    if not controls or not channel_types.intersection({"LOCATION", "ROTATION", "SCALE"}):
        return {}
    original_frame, original_subframe = scene.frame_current, scene.frame_subframe
    samples = {}
    try:
        for frame in range(frame_start, frame_end + 1):
            scene.frame_set(frame)
            rows = {}
            for bone in controls:
                values = {}
                if "LOCATION" in channel_types:
                    values["location"] = tuple(bone.location)
                if "ROTATION" in channel_types:
                    path = ("rotation_quaternion" if bone.rotation_mode == "QUATERNION" else
                            "rotation_axis_angle" if bone.rotation_mode == "AXIS_ANGLE" else "rotation_euler")
                    values[path] = tuple(getattr(bone, path))
                if "SCALE" in channel_types:
                    values["scale"] = tuple(bone.scale)
                rows[bone.name] = values
            samples[frame] = rows
    finally:
        scene.frame_set(original_frame, subframe=original_subframe)
    return samples

def restore_managed_control_bake_channels(scene, rig_obj, samples):
    """Do not bake a generated constraint's result back into its own input."""
    for frame, rows in samples.items():
        scene.frame_set(frame)
        for name, values in rows.items():
            bone = rig_obj.pose.bones.get(name)
            if bone is None:
                continue
            for path, value in values.items():
                setattr(bone, path, value)
                bone.keyframe_insert(data_path=path, group=name)

def _bake_with_dynamics(context, rig, system, operation):
    if not bpy.ops.shot_rig.bake_dynamics.poll():
        _m_retarget.set_retarget_status(rig, "Cannot bake dynamics in the current mode.", True)
        return {"CANCELLED"}
    anim = rig.animation_data_create()
    source, slot = anim.action, anim.action_slot
    fake = source and source.use_fake_user
    # Sample live motion before changing system switches. Conversion
    # copies the frozen Action; FK-only visual baking edits it in place.
    try:
        frozen = _m_dynamics.bake(context, rig, *retarget_frame_range(context, rig), system=system)
    except (ValueError, RuntimeError, TypeError) as error:
        _m_retarget.set_retarget_status(rig, f"Dynamics bake failed: {error}", True)
        return {"CANCELLED"}
    success = False
    try:
        result = operation(context)
        success = "FINISHED" in result
        return result
    finally:
        if not success:
            anim.action = source
            if slot:
                anim.action_slot = slot
            if source and _m_common.id_data_is_editable(source):
                source.use_fake_user = fake
            context.scene.frame_set(context.scene.frame_current, subframe=context.scene.frame_subframe)
        if anim.action != frozen:
            frozen.use_fake_user = False
            if not frozen.users:
                bpy.data.actions.remove(frozen)
        if success and anim.action:
            anim.action.name = _m_common.baked_action_name(source.name if source else rig.name)
            _report_action_change(rig, source)


def _report_action_change(rig, source):
    current = rig.animation_data.action if rig.animation_data else None
    if current and current != source:
        message = rig.shot_rig_retarget_status_message.splitlines()
        message.insert(1, f"Details: {source.name if source else '—'} → {current.name}")
        _m_retarget.set_retarget_status(rig, "\n".join(message))


class SHOTRIG_OT_bake_control_group(bpy.types.Operator):
    bl_idname = "shot_rig.bake_control_group"
    bl_label = "Bake Control Group"
    bl_description = (
        "Visually bake all generated controls of the selected type over the "
        "Retargeting frame range"
    )
    bl_options = {"UNDO"}

    control_group: bpy.props.EnumProperty(
        name="Controls",
        translation_context=_m_localization.CONTEXT,
        items=(
            ("TGT", "CTRL", "Bake all Simple Controls"),
            ("TWEAK", "Tweak", "Bake all Tweak controls"),
            ("BB", "BB", "Bake all B-Bone handle controls"),
            ("TWEAK_BB", "Tweak & BB", "Bake Tweak controls and B-Bone handles including Tweak Dynamics. Only Selected skips dynamics."),
            ("FK", "FK", "Bake the existing FK controls"),
            ("IK", "IK", "Bake the existing IK controls"),
            ("SPL", "SPL", "Bake the existing Spline IK controls"),
        ),
        default="TGT",
    )

    @classmethod
    def description(cls, _context, properties):
        return _m_localization.tooltip({
            "TWEAK_BB": "Bake Tweak controls and B-Bone handles including Tweak Dynamics. Only Selected skips dynamics.",
        }.get(properties.control_group, cls.bl_description))

    @classmethod
    def poll(cls, context):
        return (_m_common.id_data_is_editable(object_or_pose_bake_rig(context))
                and not _m_mechanics.generation_running())

    def execute(self, context):
        rig_obj = object_or_pose_bake_rig(context)
        if rig_obj is None or rig_obj.type != "ARMATURE":
            _m_common.set_status(context, "Runtime RIG was not found.", True)
            return {"CANCELLED"}
        if context.mode == "OBJECT":
            bpy.ops.object.mode_set(mode="POSE")
            try:
                return bpy.ops.shot_rig.bake_control_group(
                    control_group=self.control_group,
                )
            finally:
                if context.object == rig_obj and context.mode == "POSE":
                    bpy.ops.object.mode_set(mode="OBJECT")

        if (self.control_group == "TWEAK_BB" and _m_dynamics.tweak_dynamics.CONFIG in rig_obj
                and not rig_obj.shot_rig_retarget_only_selected and not _m_dynamics.is_baked(rig_obj, "TWEAK")):
            return _bake_with_dynamics(context, rig_obj, "TWEAK", self._bake_group)
        return self._bake_group(context)

    def _bake_group(self, context):
        rig_obj = object_or_pose_bake_rig(context)
        group_label = {"TGT": "CTRL", "TWEAK": "Tweak", "TWEAK_BB": "Tweak & BB"}.get(self.control_group, self.control_group)
        controls = control_group_pose_bones(rig_obj, self.control_group)
        only_selected = bool(
            getattr(rig_obj, "shot_rig_retarget_only_selected", False)
        )
        if only_selected:
            controls = [pose_bone for pose_bone in controls if pose_bone.select]
        if not controls:
            message = (
                f"No selected {group_label} controls are available for bake."
                if only_selected
                else f"No {group_label} controls are available for bake."
            )
            _m_common.set_status(context, message, True)
            _m_retarget.set_retarget_status(rig_obj, message, True)
            return {"CANCELLED"}

        retarget_owner = _m_retarget.retarget_context_rig(context) or rig_obj
        frame_start, frame_end = retarget_frame_range(context, retarget_owner)
        if frame_end < frame_start:
            message = "Bake frame range is invalid."
            _m_common.set_status(context, message, True)
            _m_retarget.set_retarget_status(retarget_owner, message, True)
            return {"CANCELLED"}

        channel_types = retarget_bake_channels(retarget_owner) or set()
        bake_properties = bool(
            getattr(
                retarget_owner,
                "shot_rig_retarget_bake_properties",
                True,
            )
        )
        if bake_properties:
            channel_types.add("PROPS")
        if not channel_types:
            message = "Enable Location, Rotation, Scale, or Custom Properties."
            _m_common.set_status(context, message, True)
            _m_retarget.set_retarget_status(retarget_owner, message, True)
            return {"CANCELLED"}

        scene = context.scene
        original_frame, original_subframe = scene.frame_current, scene.frame_subframe
        selection_states = {
            pose_bone.name: bool(pose_bone.select)
            for pose_bone in rig_obj.pose.bones
        }
        control_names = {pose_bone.name for pose_bone in controls}
        try:
            for pose_bone in rig_obj.pose.bones:
                pose_bone.select = pose_bone.name in control_names
            local_samples = sample_managed_control_bake_channels(
                scene, controls, channel_types, frame_start, frame_end,
            )
            # Feed the exact bone list to NLA even when Tweak & BB is hidden.
            # No generated collection or viewport visibility needs to change.
            with context.temp_override(selected_pose_bones=controls):
                result = bpy.ops.nla.bake(
                    frame_start=frame_start,
                    frame_end=frame_end,
                    step=1,
                    only_selected=True,
                    visual_keying=True,
                    clear_constraints=False,
                    clear_parents=False,
                    use_current_action=True,
                    clean_curves=False,
                    bake_types={"POSE"},
                    channel_types=channel_types,
                )
            if result != {"FINISHED"}:
                raise ValueError("Blender found no keyable controls.")
            restore_managed_control_bake_channels(scene, rig_obj, local_samples)
            keyed_properties = 0
            if bake_properties:
                for frame in range(frame_start, frame_end + 1):
                    scene.frame_set(frame)
                    keyed_properties += keyframe_rig_system_properties(rig_obj)
        except (RuntimeError, TypeError, ValueError) as error:
            message = f"{group_label} bake failed: {error}"
            _m_common.set_status(context, message, True)
            _m_retarget.set_retarget_status(retarget_owner, message, True)
            return {"CANCELLED"}
        finally:
            scene.frame_set(original_frame, subframe=original_subframe)
            for pose_bone in rig_obj.pose.bones:
                pose_bone.select = selection_states.get(pose_bone.name, False)

        message = (
            f"Bake {group_label} completed: {len(controls)} control(s), "
            f"frames {frame_start}-{frame_end}, "
            f"{keyed_properties} system property key(s)."
        )
        _m_common.set_status(context, message, False)
        _m_retarget.set_retarget_status(retarget_owner, message, False)
        return result

class SHOTRIG_OT_bake_current_pose_to_system(bpy.types.Operator):
    bl_idname = "shot_rig.bake_current_pose_to_system"
    bl_label = "Bake Current Pose To"
    bl_description = (
        "Bake the evaluated current animation into FK, IK, or SPL controls "
        "over the Retargeting frame range"
    )
    bl_options = {"UNDO"}

    target_system: bpy.props.EnumProperty(
        name="Target",
        items=(
            ("FK", "FK", "Bake current evaluated pose to FK controls"),
            ("IK", "IK", "Bake current evaluated pose to IK controls"),
            ("SPL", "SPL", "Bake current evaluated pose to SPL controls"),
        ),
        default="IK",
    )
    rule_index: bpy.props.IntProperty(default=-1)
    frame_step: bpy.props.IntProperty(description="Set the number of frames between bake samples.", name="Step", default=1, min=1)

    @classmethod
    def poll(cls, context):
        return (_m_common.id_data_is_editable(object_or_pose_bake_rig(context))
                and not _m_mechanics.generation_running())

    @classmethod
    def description(cls, context, properties):
        if properties.target_system == "FK":
            return _m_localization.tooltip("Bake to FK including FK Dynamics. Tweak Dynamics stays live. Only Selected skips dynamics.")
        return _m_localization.tooltip(cls.bl_description)

    def execute(self, context):
        rig = object_or_pose_bake_rig(context)
        # Simulation is disabled per Action, not per chain. Never freeze
        # unrelated controls for a partial bake or a Tweak-only rig.
        if (self.target_system != "FK" or self.rule_index >= 0 or not rig
                or rig.shot_rig_retarget_only_selected
                or rig.get(_m_dynamics.CONFIG, "[]") == "[]"
                or _m_dynamics.is_baked(rig, "FK")):
            source = rig.animation_data.action if rig and rig.animation_data else None
            result = self._bake_controls(context)
            if rig and "FINISHED" in result:
                _report_action_change(rig, source)
            return result
        return _bake_with_dynamics(context, rig, "FK", self._bake_controls)

    def _bake_controls(self, context):
        from . import system_bake

        props = _m_common.get_props(context)
        rig_obj = object_or_pose_bake_rig(context)
        retarget_owner = _m_retarget.retarget_context_rig(context) or rig_obj

        def finish(message, severity="INFO"):
            failed = severity == "ERROR"
            _m_common.set_status(context, message, failed, severity=severity)
            if retarget_owner:
                _m_retarget.set_retarget_status(retarget_owner, message, failed)
            return {"CANCELLED"} if failed else {"FINISHED"}

        if rig_obj is None:
            return finish("Runtime RIG was not found.", "ERROR")
        if self.rule_index < 0:
            _m_pairing.ensure_runtime_rules_loaded_for_active_rig(context, props)
        if self.rule_index >= 0 and not 0 <= self.rule_index < len(props.bone_rules):
            return finish("Chain block was not found.", "ERROR")
        only_selected = bool(
            getattr(retarget_owner, "shot_rig_retarget_only_selected", False)
        )
        selected = {bone.name for bone in rig_obj.pose.bones if bone.select} if only_selected else None
        plans = system_bake.plan_chains(
            context, rig_obj, props.meta_object, props.bone_rules, self.target_system, self.rule_index, selected,
        )
        if not plans:
            # A rig with just one system still has valid bakeable controls;
            # use the existing visual bake, without creating a switch key.
            if (self.rule_index < 0 and control_group_pose_bones(rig_obj, self.target_system)
                    and not system_bake.plan_chains(
                        context, rig_obj, props.meta_object, props.bone_rules, self.target_system, -1, None,
                    )):
                return bpy.ops.shot_rig.bake_control_group(control_group=self.target_system)
            return finish(
                f"No {'selected ' if only_selected else ''}chain block can bake the current pose to {self.target_system}.",
                "ERROR",
            )
        frame_start, frame_end = retarget_frame_range(context, retarget_owner)
        if frame_end < frame_start:
            return finish("Bake frame range is invalid.", "ERROR")
        bake_channels = retarget_bake_channels(retarget_owner)
        if not bake_channels:
            return finish("Enable Location, Rotation, or Scale for bake.", "ERROR")
        anim = rig_obj.animation_data
        if anim and (anim.use_tweak_mode or (anim.use_nla and any(not track.mute and track.strips for track in anim.nla_tracks))):
            return finish("System bake needs an active Action without contributing NLA strips.", "ERROR")
        if anim:
            switches = {id_property_data_path(_m_visibility.ik_fk_property_key(plan.rule)) for plan in plans}
            if any(not curve.mute and curve.data_path in switches for curve in anim.drivers):
                return finish("A driver controls a system switch. Disable that driver before baking.", "ERROR")

        scene = context.scene
        original_frame, original_subframe = scene.frame_current, scene.frame_subframe
        original_auto_key = scene.tool_settings.use_keyframe_insert_auto
        frames = sorted(set(range(frame_start, frame_end + 1, self.frame_step)) | {frame_end})
        guards = frame_start - 1, frame_end + 1
        extra_keys = set()
        if getattr(retarget_owner, "shot_rig_retarget_bake_properties", True):
            extra_keys = {key for plan in plans for key in (
                _m_visibility.stretch_property_key(plan.rule),
                _m_visibility.ik_rotation_property_key(plan.rule),
                _m_visibility.parent_switch_property_key(plan.rule),
            ) if key in rig_obj}
        try:
            scene.tool_settings.use_keyframe_insert_auto = False
            output, reference, switch_paths, required_scale = system_bake.sample_frames(
                context, rig_obj, props.meta_object, plans, self.target_system,
                frames, guards, bake_channels, extra_keys,
            )
            match, notice = system_bake.write_action(context, rig_obj, self.target_system, output,
                                                      frames, guards, switch_paths, required_scale,
                                                      bake_channels, reference)
        except (RuntimeError, ValueError, TypeError) as error:
            return finish(f"System bake failed: {error}", "ERROR")
        finally:
            scene.tool_settings.use_keyframe_insert_auto = original_auto_key
            scene.frame_set(original_frame, subframe=original_subframe)
            _m_visibility.update_ik_fk_collection_visibility(rig_obj)

        message = (
            f"Bake current pose to {self.target_system} completed: "
            f"{len(plans)} block(s), {len(frames)} frame(s), "
            f"{len(frames) * (len(switch_paths) + len(extra_keys))} system property key(s).\n"
            f"Details: Pose match: {match:.2f}%."
        )
        if notice:
            message += "\nAction: Check transform locks, constraints and the enabled bake channels."
        return finish(message, "WARNING" if notice else "INFO")

class SHOTRIG_OT_toggle_ik_rotation(bpy.types.Operator):
    bl_idname = "shot_rig.toggle_ik_rotation"
    bl_label = "Toggle IK Rotation"
    bl_description = (
        "Follow the IK target's rotation without changing position tracking. The transition can be animated."
    )
    bl_options = {"INTERNAL", "UNDO"}

    rule_index: bpy.props.IntProperty()

    @classmethod
    def poll(cls, context):
        props = getattr(context.scene, "shot_rig_props", None)
        rig = _m_pairing.current_pose_rig(context, props) if props else None
        return context.mode == "POSE" and _m_common.id_data_is_editable(rig) and not _m_mechanics.generation_running()

    def execute(self, context):
        props = _m_common.get_props(context)
        rig = _m_pairing.current_pose_rig(context, props)
        if not 0 <= self.rule_index < len(props.bone_rules):
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        if not _m_visibility.rule_uses_stretch_property(rule):
            return {"CANCELLED"}
        key = _m_visibility.ik_rotation_property_key(rule)
        if key not in rig:
            _m_common.set_status(context, "Use Generate RIG to add IK Rotation to this chain.", True)
            return {"CANCELLED"}
        if not _m_common.set_factor_id_property(rig, key, 0.0 if rig[key] > 0.0 else 1.0):
            return {"CANCELLED"}
        if auto_keying_enabled(context):
            keyframe_rig_system_property(rig, key)
        rig.update_tag()
        context.view_layer.update()
        return {"FINISHED"}

class SHOTRIG_OT_toggle_stretch(bpy.types.Operator):
    bl_idname = "shot_rig.toggle_stretch"
    bl_label = "Toggle IK Stretch"
    bl_translation_context = _m_localization.CONTEXT
    bl_description = _m_common.IK_STRETCH_TIP
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        rig_obj = _m_pairing.current_pose_rig(context, props)
        return context.mode == "POSE" and rig_obj is not None

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            _m_common.set_status(context, "Stretch block was not found.", True)
            return {"CANCELLED"}

        rig_obj = _m_pairing.current_pose_rig(context, props)
        if rig_obj is None or rig_obj.type != "ARMATURE":
            _m_common.set_status(context, "Runtime RIG was not found.", True)
            return {"CANCELLED"}
        if not _m_common.id_data_is_editable(rig_obj):
            _m_common.set_status(
                context,
                (
                    "Stretch was not changed: the linked RIG is read-only. "
                    "Create a Library Override for the RIG, then try again."
                ),
                True,
            )
            return {"CANCELLED"}

        rule = props.bone_rules[self.rule_index]
        current_stretch = _m_visibility.runtime_stretch_value(rig_obj, rule)
        
        previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
        try:
            rule.stretch_ik = not bool(current_stretch)
        finally:
            _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state
        _m_common.PENDING_STRETCH_UPDATES.pop(
            (context.scene.name, rule.bone_uid or rule.bone_name),
            None,
        )

        if not _m_visibility.apply_ik_stretch(context, rule, props):
            _m_common.set_status(
                context,
                (
                    "Stretch could not be applied immediately. "
                    "Switch to Pose Mode on the generated RIG and try again."
                ),
                True,
            )
            return {"CANCELLED"}

        _m_storage.save_runtime_rules_to_rig(
            rig_obj,
            props.bone_rules,
            props.meta_object,
        )
        context.view_layer.update()
        return {"FINISHED"}


# Runtime dependencies are imported after definitions to break import cycles.
from . import animation as _m_animation
from . import block_editing as _m_block_editing
from . import blocks as _m_blocks
from . import collections as _m_collections
from . import constraints as _m_constraints
from . import dynamics as _m_dynamics
from . import mechanics as _m_mechanics
from . import pairing as _m_pairing
from . import retarget as _m_retarget
from . import rig_model as _m_rig_model
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import snap_mapping as _m_snap_mapping
from . import shortcuts as _m_shortcuts
from . import storage as _m_storage
from . import visibility as _m_visibility
from . import weights as _m_weights

from .common import bl_info
