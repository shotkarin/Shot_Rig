# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Copy META constraints and custom properties onto generated controls."""

import bpy
import json

def copy_pose_custom_properties(source_pose_bone, destination_pose_bone):
    copied_keys = []
    for key in _m_mechanics.pose_bone_user_property_keys(source_pose_bone):
        try:
            destination_pose_bone[key] = _m_mechanics.id_property_plain_value(
                source_pose_bone[key]
            )
        except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
            continue
        try:
            ui_data = source_pose_bone.id_properties_ui(key).as_dict()
            destination_pose_bone.id_properties_ui(key).update(
                **{
                    identifier: _m_mechanics.id_property_plain_value(value)
                    for identifier, value in ui_data.items()
                }
            )
        except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
            pass
        _m_common.mark_id_property_overridable(destination_pose_bone, key)
        copied_keys.append(key)
    return copied_keys

def copy_meta_pose_custom_properties(meta_obj, rig_obj, bone_map):
    property_map = {}
    for source_name, destination_name in bone_map.items():
        source_pose_bone = meta_obj.pose.bones.get(source_name)
        destination_pose_bone = rig_obj.pose.bones.get(destination_name)
        if source_pose_bone is None or destination_pose_bone is None:
            continue
        copied_keys = copy_pose_custom_properties(
            source_pose_bone,
            destination_pose_bone,
        )
        if copied_keys:
            property_map[source_name] = {
                "bone": destination_name,
                "keys": copied_keys,
            }
    _m_common.set_id_property(
        rig_obj,
        _m_common.RIG_META_CUSTOM_PROPERTY_MAP_KEY,
        json.dumps(property_map, ensure_ascii=False, sort_keys=True),
    )
    return property_map

def rig_custom_property_map(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return {}
    try:
        payload = json.loads(
            str(rig_obj.get(_m_common.RIG_META_CUSTOM_PROPERTY_MAP_KEY, "{}"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}

def custom_property_pose_bone_for_rule(rig_obj, meta_obj, rule):
    source_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
    entry = rig_custom_property_map(rig_obj).get(source_name, {})
    if not isinstance(entry, dict):
        return None, []
    bone_name = str(entry.get("bone", ""))
    pose_bone = rig_obj.pose.bones.get(bone_name) if bone_name else None
    stored_keys = entry.get("keys", [])
    keys = [
        str(key)
        for key in stored_keys
        if pose_bone is not None and str(key) in pose_bone
        and key not in _m_common.TECHNICAL_POSE_PROPERTY_NAMES
    ]
    return pose_bone, keys

def action_constraint_path_pairs(constraint, source_bone, destination_bone):
    """Return only missing destination channels for this constraint's owner and slot."""
    if (constraint.type != "ACTION" or constraint.use_bone_object_action
            or constraint.action is None or source_bone.name == destination_bone.name):
        return set()
    action, slot = constraint.action, constraint.action_slot
    if slot is None and action.slots:
        return set()
    source_path, destination_path = source_bone.path_from_id(), destination_bone.path_from_id()
    curves = {(curve.data_path, curve.array_index) for curve in _m_animation.iter_action_fcurves(action, slot)}
    return {
        (path, index, destination_path + path[len(source_path):])
        for path, index in curves
        if (path.startswith(source_path + ".") or path.startswith(source_path + "["))
        and (destination_path + path[len(source_path):], index) not in curves
    }

def adapt_constraint_action(source, destination, source_bone, destination_bone):
    paths = action_constraint_path_pairs(source, source_bone, destination_bone)
    if not paths:
        return
    action = source.action.copy()
    action.name = f"{source.action.name} [{destination_bone.name}]"
    if action.asset_data:
        action.asset_clear()
    action.use_fake_user = False
    action[_m_common.CONSTRAINT_ACTION_COPY_KEY] = True
    source_slot = source.action_slot
    copied_slot = next((slot for slot in action.slots if slot.handle == source_slot.handle), None) if source_slot else None
    mapping = {(path, index): target for path, index, target in paths}
    for curve in _m_animation.iter_action_fcurves(action, copied_slot):
        key = (curve.data_path, curve.array_index)
        if key in mapping:
            curve.data_path = mapping[key]
    destination.action = action
    if copied_slot:
        destination.action_slot = copied_slot

def prune_unused_constraint_actions():
    for action in list(bpy.data.actions):
        if action.users == 0 and action.get(_m_common.CONSTRAINT_ACTION_COPY_KEY) and _m_common.id_data_is_editable(action):
            bpy.data.actions.remove(action)

def copy_pose_constraints(
    source_pose_bone,
    destination_pose_bone,
    meta_obj,
    rig_obj,
    controller_kind,
    spec_by_source,
    target_controller_by_source,
    copy_channels=True,
):
    bindings = json.loads(rig_obj.get(_m_common.FAST_CONSTRAINT_BINDINGS_KEY, "{}"))
    binding = [source_pose_bone.name, controller_kind]
    if bindings.get(destination_pose_bone.name) != binding:
        bindings[destination_pose_bone.name] = binding
        _m_common.set_id_property(rig_obj, _m_common.FAST_CONSTRAINT_BINDINGS_KEY, json.dumps(bindings))
    if copy_channels:
        _m_mechanics.copy_pose_transform_settings(source_pose_bone, destination_pose_bone)

    for source_constraint in source_pose_bone.constraints:
        destination = destination_pose_bone.constraints.new(type=source_constraint.type)
        for prop in source_constraint.bl_rna.properties:
            identifier = prop.identifier
            if (
                identifier in {
                    "rna_type",
                    "type",
                    "name",
                    "target",
                    "pole_target",
                    "subtarget",
                    "pole_subtarget",
                    "targets",
                }
                or prop.is_readonly
            ):
                continue
            try:
                setattr(
                    destination,
                    identifier,
                    getattr(source_constraint, identifier),
                )
            except (AttributeError, TypeError, ValueError):
                continue

        for target_attr, subtarget_attr in (
            ("target", "subtarget"),
            ("pole_target", "pole_subtarget"),
        ):
            if not hasattr(source_constraint, target_attr):
                continue
            source_target = getattr(source_constraint, target_attr, None)
            source_subtarget = getattr(
                source_constraint,
                subtarget_attr,
                "",
            )
            target_obj, subtarget = _m_mechanics.remapped_constraint_target(
                source_target,
                source_subtarget,
                controller_kind,
                meta_obj,
                rig_obj,
                spec_by_source,
                target_controller_by_source,
            )
            try:
                setattr(destination, target_attr, target_obj)
                if hasattr(destination, subtarget_attr):
                    setattr(destination, subtarget_attr, subtarget)
            except (AttributeError, TypeError, ValueError):
                continue
        _m_mechanics.copy_armature_constraint_targets(
            source_constraint,
            destination,
            controller_kind,
            meta_obj,
            rig_obj,
            spec_by_source,
            target_controller_by_source,
        )
        _m_mechanics.copy_constraint_space_properties(source_constraint, destination)
        adapt_constraint_action(source_constraint, destination, source_pose_bone, destination_pose_bone)
        destination.name = source_constraint.name
        try:
            constraint_map = json.loads(
                str(rig_obj.get(_m_common.RIG_META_CONSTRAINT_MAP_KEY, "{}"))
            )
        except (TypeError, ValueError, json.JSONDecodeError):
            constraint_map = {}
        if not isinstance(constraint_map, dict):
            constraint_map = {}
        destination_entries = constraint_map.setdefault(
            destination_pose_bone.name,
            [],
        )
        signature = [destination.name, destination.type]
        if signature not in destination_entries:
            destination_entries.append(signature)
        _m_common.set_id_property(
            rig_obj,
            _m_common.RIG_META_CONSTRAINT_MAP_KEY,
            json.dumps(constraint_map, ensure_ascii=False, sort_keys=True),
        )

def adapt_cross_block_transform_constraints(meta_obj, rig_obj, rule_map, *, keep_manual=False):
    """Make META corrective transforms read the evaluated FK/IK/SPL result."""
    bindings = json.loads(rig_obj.get(_m_common.FAST_CONSTRAINT_BINDINGS_KEY, "{}"))
    managed = json.loads(rig_obj.get(_m_common.RIG_META_CONSTRAINT_MAP_KEY, "{}"))
    bones = rig_obj.pose.bones
    system_constraints = {
        "IK Copy Transforms", "IK Follow Copy Transforms", "IK Target Copy Transforms",
        "SPL Copy Transforms", "SPL Follow Copy Transforms",
    }
    ik_inputs = None

    def would_cycle(target, owner):
        nonlocal ik_inputs
        if ik_inputs is None:
            ik_inputs = {}
            for bone in bones:
                for con in bone.constraints:
                    if con.type != "IK":
                        continue
                    inputs = tuple(name for obj, name in (
                        (con.target, con.subtarget), (con.pole_target, con.pole_subtarget),
                    ) if obj == rig_obj and name)
                    if not inputs:
                        continue
                    chain = [bone, *bone.parent_recursive]
                    for item in chain[:con.chain_count or None]:
                        ik_inputs.setdefault(item.name, set()).update(inputs)
        pending, seen = [target.name], set()
        while pending:
            name = pending.pop()
            if name == owner.name:
                return True
            if name in seen:
                continue
            seen.add(name)
            bone = bones.get(name)
            if bone is None:
                continue
            if bone.parent:
                pending.append(bone.parent.name)
            pending.extend(ik_inputs.get(name, ()))
            for con in bone.constraints:
                if getattr(con, "target", None) == rig_obj:
                    pending.append(getattr(con, "subtarget", ""))
                if con.type == "ARMATURE":
                    pending.extend(t.subtarget for t in con.targets if t.target == rig_obj)
        return False

    changed = set()
    for owner_name, (source, kind) in bindings.items():
        # Other destinations already default to the evaluated ORG. This
        # rule changes copied Transform constraints, not generated aims or
        # constraints authored directly on the RIG.
        if kind != "FK":
            continue
        owner, meta_bone = bones.get(owner_name), meta_obj.pose.bones.get(source)
        owner_rule = rule_map.get(source)
        if owner is None or meta_bone is None or owner_rule is None or (
            keep_manual and _m_rules.keeps_rig_override(owner_rule, "constraints")
        ):
            continue
        safe = {}
        for name, con_type in managed.get(owner_name, ()):
            if con_type != "TRANSFORM":
                continue
            con, original = owner.constraints.get(name), meta_bone.constraints.get(name)
            if (con is None or con.type != con_type or con.target != rig_obj
                    or original is None or original.type != con_type or original.target != meta_obj):
                continue
            target = original.subtarget
            target_rule = rule_map.get(target)
            if target_rule is None or target_rule == owner_rule:
                continue
            if con.subtarget != _m_common.existing_control_bone_name(rig_obj, _m_common.FK_PREFIX, target):
                continue
            org = bones.get(_m_common.ORG_PREFIX + target)
            if org is None or not any(
                c.name in system_constraints and getattr(c, "target", None) == rig_obj for c in org.constraints
            ):
                continue
            if target not in safe:
                safe[target] = not would_cycle(org, owner)
            if safe[target]:
                con.subtarget = org.name
                changed.add(owner_name)
    return changed


def move_switch_parent_constraints_last(rig_obj):
    """Keep parent-space evaluation after all copied control limits."""
    if rig_obj is None or rig_obj.type != "ARMATURE" or rig_obj.pose is None:
        return 0
    moved = 0
    for pose_bone in rig_obj.pose.bones:
        constraints = pose_bone.constraints
        switch_indices = [
            index
            for index, constraint in enumerate(constraints)
            if constraint.type == "ARMATURE" and constraint.name == "Switch Parent"
        ]
        for index in reversed(switch_indices):
            last_index = len(constraints) - 1
            if index >= last_index:
                continue
            constraints.move(index, last_index)
            moved += 1
    return moved


# Runtime dependencies are imported after definitions to break import cycles.
from . import animation as _m_animation
from . import common as _m_common
from . import mechanics as _m_mechanics
from . import rules as _m_rules
from . import shapes as _m_shapes

from .common import bl_info
