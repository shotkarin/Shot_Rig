# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Retarget mappings, constraint synchronization, and animation baking."""

import bpy
import json
import math
import uuid
import time
from . import common as _m_common
from . import localization as _m_localization

def retarget_constraint_name(rule_uid):
    return f"Shot_Rig Retarget [{rule_uid}]"

RETIRED_RETARGET_DIRECTION_PREFIXES = (
    "Shot_Rig Retarget Dir [",
    "Shot_Rig Retarget Original Direction [",
)

RETIRED_RETARGET_CONSTRAINT_PREFIX = "Shot_Rig Retarget Replaced ["

def remove_retired_retarget_direction_constraints(rig_obj):
    """Remove Child Of helpers created by the retired direction option."""
    if rig_obj is None or rig_obj.type != "ARMATURE" or rig_obj.pose is None:
        return 0
    _m_common.delete_id_property(rig_obj, "shot_rig_switch_direction_sources")
    removed = 0
    for pose_bone in rig_obj.pose.bones:
        for constraint in tuple(pose_bone.constraints):
            if constraint.name.startswith(RETIRED_RETARGET_DIRECTION_PREFIXES):
                pose_bone.constraints.remove(constraint)
                removed += 1
    return removed

def serialize_retarget_rule(rule, include_owner=True):
    values = {}
    for prop in rule.bl_rna.properties:
        identifier = prop.identifier
        if identifier == "rna_type" or prop.is_readonly:
            continue
        if not include_owner and identifier in {"uid", "owner_bone"}:
            continue
        value = rule.get("enabled", True) if identifier == "enabled" else getattr(rule, identifier)
        values[identifier] = (
            list(value)
            if getattr(prop, "is_array", False)
            else value
        )
    return values

def apply_retarget_values(rule, values, include_owner=True):
    for identifier, value in values.items():
        if identifier == "rna_type":
            continue
        if not include_owner and identifier in {"uid", "owner_bone"}:
            continue
        if not hasattr(rule, identifier):
            continue
        try:
            setattr(rule, identifier, value)
        except (AttributeError, TypeError, ValueError):
            continue

def serialize_retarget_constraint(constraint):
    values = {"constraint_type": constraint.type, "properties": {}}
    for prop in constraint.bl_rna.properties:
        identifier = prop.identifier
        if (
            identifier in {
                "rna_type",
                "type",
                "name",
                "target",
                "space_object",
            }
            or prop.is_readonly
            or prop.type == "POINTER"
            or prop.type == "COLLECTION"
        ):
            continue
        try:
            value = getattr(constraint, identifier)
            values["properties"][identifier] = (
                list(value)
                if getattr(prop, "is_array", False)
                else value
            )
        except (AttributeError, TypeError, ValueError):
            continue
    return values

def apply_retarget_constraint_values(
    rule,
    values,
    context=None,
    defer_update=False,
):
    
    constraint_type = values.get(
        "constraint_type",
        rule.constraint_type,
    )
    if defer_update:
        rig_obj = rule.id_data
        pose_bone = (
            rig_obj.pose.bones.get(rule.owner_bone)
            if rig_obj and rig_obj.pose
            else None
        )
        current_constraint = (
            pose_bone.constraints.get(retarget_constraint_name(rule.uid))
            if pose_bone and rule.uid
            else None
        )
        if (
            current_constraint is not None
            and current_constraint.type != constraint_type
        ):
            old_uid = rule.uid
            current_constraint.name = (
                f"{RETIRED_RETARGET_CONSTRAINT_PREFIX}{old_uid}]"
            )
            current_constraint.mute = True
            current_constraint.show_expanded = False
            rule.uid = uuid.uuid4().hex
        previous_sync_state = _m_common.IS_SYNCING_RETARGET_RULE
        _m_common.IS_SYNCING_RETARGET_RULE = True
        try:
            rule.constraint_type = constraint_type
        finally:
            _m_common.IS_SYNCING_RETARGET_RULE = previous_sync_state
        sync_retarget_constraint(rule, None)
    else:
        rule.constraint_type = constraint_type
        sync_retarget_constraint(rule, context)
    rig_obj = rule.id_data
    pose_bone = rig_obj.pose.bones.get(rule.owner_bone)
    constraint = (
        pose_bone.constraints.get(retarget_constraint_name(rule.uid))
        if pose_bone
        else None
    )
    if constraint is None:
        return
    for identifier, value in values.get("properties", {}).items():
        set_constraint_property(constraint, identifier, value)
    constraint.target = rig_obj.shot_rig_retarget_target

def set_retarget_status(rig_obj, message, is_error=False):
    if not rig_obj:
        return
    rig_obj.shot_rig_retarget_status_message = _m_common.format_actionable_status(
        message,
        is_error,
    )
    rig_obj.shot_rig_retarget_status_is_error = bool(is_error)
    if is_error:
        rig_obj.shot_rig_retarget_messages_collapsed = False

def _playable_curves(action, slot):
    if slot:
        for curve in _m_animation.iter_action_fcurves(action, slot):
            if not curve.mute and (curve.keyframe_points or curve.sampled_points or curve.modifiers):
                yield curve


def slot_bounds(action, slot):
    frames = [frame for curve in _playable_curves(action, slot)
              if curve.keyframe_points or curve.sampled_points for frame in curve.range()]
    if frames:
        return math.floor(min(frames)), math.ceil(max(frames))
    return None


def target_animation_bounds(target_obj):
    frames = []
    animation_data = (
        target_obj.animation_data
        if target_obj
        else None
    )
    action = animation_data.action if animation_data else None
    tracks = animation_data.nla_tracks if animation_data and animation_data.use_nla else ()
    solo = any(track.is_solo for track in tracks)
    if action and not solo and animation_data.action_influence > 0:
        slot = getattr(animation_data, "action_slot", None)
        if slot and not animation_data.use_tweak_mode:
            frames.extend(slot_bounds(action, slot) or ())
    for track in tracks:
        if track.mute or (solo and not track.is_solo):
            continue
        for strip in track.strips:
            if strip.mute:
                continue
            if strip.type == 'CLIP' and not any(_playable_curves(strip.action, strip.action_slot)):
                continue
            frames.extend((strip.frame_start, strip.frame_end))
    if frames:
        return math.floor(min(frames)), math.ceil(max(frames))
    return None

def target_animation_frame_range(target_obj, scene):
    bounds = target_animation_bounds(target_obj)
    if bounds is not None:
        return bounds
    return scene.frame_start, scene.frame_end


def bake_bounds(rig):
    """Use scene-time NLA extents, not the underlying strip Action's length."""
    target = rig.shot_rig_retarget_target
    sources = (rig, target) if _m_storage.rig_has_runtime_rules(rig) else (target, rig)
    for obj in sources:
        bounds = target_animation_bounds(obj)
        if bounds is not None:
            return bounds
    return None


def sync_bake_range(rig):
    bounds = bake_bounds(rig)
    if bounds:
        rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = bounds
    return bounds


def update_sync_length(self, _context):
    sync_bake_range(self)


class SHOTRIG_OT_sync_bake_range(bpy.types.Operator):
    bl_idname = "shot_rig.sync_bake_range"
    bl_label = "Sync Length Now"
    bl_description = "Set Start and End to the active slot and enabled NLA strips, including scaling and repeats"
    bl_translation_context = _m_localization.CONTEXT
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        rig = retarget_context_rig(context)
        return (context.mode in {"OBJECT", "POSE"} and active_is_retarget_owner(context, rig)
                and _m_common.id_data_is_editable(rig))

    def execute(self, context):
        rig = retarget_context_rig(context)
        if not sync_bake_range(rig):
            set_retarget_status(rig, "No active keys or enabled NLA strips to sync.", True)
            return {"CANCELLED"}
        return {"FINISHED"}

def retargeting_statistics(rig_obj):
    target = (
        getattr(rig_obj, "shot_rig_retarget_target", None)
        if rig_obj
        else None
    )
    target_bones = (
        len(target.data.bones)
        if target is not None and target.type == "ARMATURE"
        else 0
    )
    bounds = target_animation_bounds(target)
    return {
        "target_assigned": target is not None,
        "target_bones": target_bones,
        "animation_bounds": bounds,
        "animation_length": (
            bounds[1] - bounds[0] + 1
            if bounds is not None
            else 0
        ),
    }

def draw_retargeting_statistics(layout, statistics):
    target_row = layout.row(align=True)
    target_row.enabled = False
    if statistics["target_assigned"]:
        target_row.label(
            text=_m_localization.interface("Target: Bones {count}", count=statistics["target_bones"]),
            icon="ARMATURE_DATA",
            translate=False,
        )
    else:
        target_row.label(text="Target: Not assigned", icon="ARMATURE_DATA")

    animation_row = layout.row(align=True)
    animation_row.enabled = False
    bounds = statistics["animation_bounds"]
    if bounds is None:
        animation_row.label(text="Animation: None", icon="ACTION")
    else:
        animation_row.label(
            text=_m_localization.interface(
                "Animation: {start}–{end} · {length} frames",
                start=bounds[0], end=bounds[1], length=statistics["animation_length"],
            ),
            icon="ACTION",
            translate=False,
        )

def remove_retarget_constraint(rig_obj, rule):
    pose_bone = (
        rig_obj.pose.bones.get(rule.owner_bone)
        if rig_obj and rig_obj.pose
        else None
    )
    if pose_bone is None:
        return
    constraints = [
        constraint
        for constraint in pose_bone.constraints
        if (
            constraint.name == retarget_constraint_name(rule.uid)
            or constraint.name.startswith(
                RETIRED_RETARGET_CONSTRAINT_PREFIX
            )
        )
    ]
    for constraint in constraints:
        if constraint:
            pose_bone.constraints.remove(constraint)

def set_constraint_property(constraint, name, value):
    if not hasattr(constraint, name):
        return
    try:
        setattr(constraint, name, value)
    except (AttributeError, TypeError, ValueError):
        pass

def sync_retarget_constraint(rule, context=None):
    
    if _m_common.IS_SYNCING_RETARGET_RULE or _m_common.IS_UNDOING_SHOT_RIG:
        return
    rig_obj = rule.id_data
    if (
        not isinstance(rig_obj, bpy.types.Object)
        or rig_obj.type != "ARMATURE"
        or not rig_obj.pose
    ):
        return
    pose_bone = rig_obj.pose.bones.get(rule.owner_bone)
    if pose_bone is None:
        return

    _m_common.IS_SYNCING_RETARGET_RULE = True
    try:
        if not rule.uid:
            rule.uid = uuid.uuid4().hex
        name = retarget_constraint_name(rule.uid)
        constraint = pose_bone.constraints.get(name)
        if constraint and constraint.type != rule.constraint_type:
            pose_bone.constraints.remove(constraint)
            constraint = None
        if constraint is None:
            constraint = pose_bone.constraints.new(rule.constraint_type)
            constraint.name = name

        constraint.mute = not rule.enabled
        constraint.influence = rule.influence
        constraint.target = rig_obj.shot_rig_retarget_target
        constraint.subtarget = rule.target_bone
        set_constraint_property(
            constraint,
            "target_space",
            rule.target_space,
        )
        set_constraint_property(
            constraint,
            "owner_space",
            rule.owner_space,
        )
        for axis in "xyz":
            set_constraint_property(
                constraint,
                f"use_{axis}",
                getattr(rule, f"use_{axis}"),
            )
            set_constraint_property(
                constraint,
                f"invert_{axis}",
                getattr(rule, f"invert_{axis}"),
            )
        set_constraint_property(constraint, "use_offset", rule.use_offset)
        set_constraint_property(constraint, "power", rule.power)
        set_constraint_property(constraint, "mix_mode", rule.mix_mode)

        if rule.constraint_type == "TRANSFORM":
            set_constraint_property(constraint, "map_from", rule.map_from)
            set_constraint_property(constraint, "map_to", rule.map_to)
            set_constraint_property(
                constraint,
                "map_to_x_from",
                rule.map_to_x_from,
            )
            set_constraint_property(
                constraint,
                "map_to_y_from",
                rule.map_to_y_from,
            )
            set_constraint_property(
                constraint,
                "map_to_z_from",
                rule.map_to_z_from,
            )
            set_constraint_property(
                constraint,
                "use_motion_extrapolate",
                rule.use_motion_extrapolate,
            )
            from_suffix = (
                "_rot"
                if rule.map_from == "ROTATION"
                else "_scale"
                if rule.map_from == "SCALE"
                else ""
            )
            to_suffix = (
                "_rot"
                if rule.map_to == "ROTATION"
                else "_scale"
                if rule.map_to == "SCALE"
                else ""
            )
            for index, axis in enumerate("xyz"):
                set_constraint_property(
                    constraint,
                    f"from_min_{axis}{from_suffix}",
                    rule.from_min[index],
                )
                set_constraint_property(
                    constraint,
                    f"from_max_{axis}{from_suffix}",
                    rule.from_max[index],
                )
                set_constraint_property(
                    constraint,
                    f"to_min_{axis}{to_suffix}",
                    rule.to_min[index],
                )
                set_constraint_property(
                    constraint,
                    f"to_max_{axis}{to_suffix}",
                    rule.to_max[index],
                )
            set_constraint_property(
                constraint,
                (
                    "mix_mode_rot"
                    if rule.map_to == "ROTATION"
                    else "mix_mode_scale"
                    if rule.map_to == "SCALE"
                    else "mix_mode"
                ),
                rule.mix_mode,
            )
    finally:
        _m_common.IS_SYNCING_RETARGET_RULE = False

    if context and context.view_layer:
        context.view_layer.update()

def sync_all_retarget_constraints(rig_obj, context=None):
    if not rig_obj or rig_obj.type != "ARMATURE":
        return
    remove_retired_retarget_direction_constraints(rig_obj)
    for rule in rig_obj.shot_rig_retarget_rules:
        pose_bone = rig_obj.pose.bones.get(rule.owner_bone)
        constraint = (
            pose_bone.constraints.get(
                retarget_constraint_name(rule.uid)
            )
            if pose_bone
            else None
        )
        if constraint is None:
            sync_retarget_constraint(rule, context)
        else:
            constraint.mute = not rule.enabled

def update_retarget_rule(self, context):
    sync_retarget_constraint(self, context)

def update_retarget_enabled(self, _context):
    if _m_common.IS_UNDOING_SHOT_RIG:
        return
    rig_obj = self.id_data
    pose_bone = (
        rig_obj.pose.bones.get(self.owner_bone)
        if rig_obj and rig_obj.pose
        else None
    )
    constraint = (
        pose_bone.constraints.get(retarget_constraint_name(self.uid))
        if pose_bone
        else None
    )
    if constraint:
        constraint.mute = not self.enabled

def update_retarget_target(self, context):
    
    if _m_common.IS_UNDOING_SHOT_RIG or context is None:
        return
    props = getattr(context.scene, "shot_rig_props", None)
    if props:
        props.retarget_owner_object = self
    target = self.shot_rig_retarget_target
    if not _m_common.IS_SYNCING_SHARED_TARGET:
        meta_obj = _m_pairing.source_meta_for_rig(self)
        if meta_obj is not None:
            _m_common.IS_SYNCING_SHARED_TARGET = True
            try:
                meta_obj.shot_rig_orientation_target = target
            finally:
                _m_common.IS_SYNCING_SHARED_TARGET = False
    for rule in self.shot_rig_retarget_rules:
        sync_retarget_constraint(rule, context)
    start, end = target_animation_frame_range(target, context.scene)
    self.shot_rig_retarget_frame_start = start
    self.shot_rig_retarget_frame_end = end

def update_orientation_target(self, context):
    """Keep the META orientation and paired RIG retarget target identical."""
    
    if _m_common.IS_SYNCING_SHARED_TARGET or _m_common.IS_UNDOING_SHOT_RIG:
        return
    rig_obj = _m_pairing.linked_rig_for_meta(self)
    if rig_obj is None:
        return
    _m_common.IS_SYNCING_SHARED_TARGET = True
    try:
        rig_obj.shot_rig_retarget_target = self.shot_rig_orientation_target
    finally:
        _m_common.IS_SYNCING_SHARED_TARGET = False
    target = self.shot_rig_orientation_target
    start, end = target_animation_frame_range(target, context.scene)
    rig_obj.shot_rig_retarget_frame_start = start
    rig_obj.shot_rig_retarget_frame_end = end
    for rule in rig_obj.shot_rig_retarget_rules:
        sync_retarget_constraint(rule, context)

def update_retarget_active_index(self, context):
    
    if _m_common.IS_UNDOING_SHOT_RIG:
        return
    if self.shot_rig_retarget_active_index >= 0:
        self["shot_rig_mapping_folder_selected_RETARGET"] = False
    if _m_common.IS_SYNCING_RETARGET_SELECTION:
        return
    if context.object != self or context.mode != "POSE":
        return
    index = self.shot_rig_retarget_active_index
    if not 0 <= index < len(self.shot_rig_retarget_rules):
        return
    pose_bone = self.pose.bones.get(
        self.shot_rig_retarget_rules[index].owner_bone
    )
    if pose_bone is None:
        return
    if self.data.bones.active == pose_bone.bone:
        return
    _m_common.IS_SYNCING_RETARGET_SELECTION = True
    try:
        for candidate in self.pose.bones:
            candidate.select = False
        pose_bone.select = True
        self.data.bones.active = pose_bone.bone
    except (AttributeError, RuntimeError):
        pass
    finally:
        _m_common.IS_SYNCING_RETARGET_SELECTION = False

def sync_active_retarget_rule(context):
    
    if _m_common.IS_SYNCING_RETARGET_SELECTION or context.mode != "POSE":
        return False
    owner, _target = retarget_pair_for_context(context)
    if owner is None or _m_pairing.get_context_armature(context) != owner:
        return False
    active_bone = context.active_pose_bone
    if (_m_common.MAPPING_COLLECTIONS_ENABLED or owner.get("shot_rig_mapping_view_RETARGET", "__ALL__") == "__ALL__") and owner.get("shot_rig_mapping_folder_selected_RETARGET", False) and (
        owner.get("shot_rig_mapping_selection_bone_RETARGET", "") == (active_bone.name if active_bone else "")
    ):
        return False
    index = -1
    if active_bone:
        index = next(
            (
                candidate_index
                for candidate_index, rule in enumerate(
                    owner.shot_rig_retarget_rules
                )
                if rule.owner_bone == active_bone.name
            ),
            -1,
        )
    if owner.shot_rig_retarget_active_index == index:
        return False
    _m_common.IS_SYNCING_RETARGET_SELECTION = True
    try:
        owner.shot_rig_retarget_active_index = index
    finally:
        _m_common.IS_SYNCING_RETARGET_SELECTION = False
    return True

def update_orientation_active_index(self, context):
    
    if _m_common.IS_UNDOING_SHOT_RIG:
        return
    if self.shot_rig_orientation_active_index >= 0:
        self["shot_rig_mapping_folder_selected_ORIENTATION"] = False
    if _m_common.IS_SYNCING_ORIENTATION_SELECTION or context.object != self:
        return
    # Object Mode is an overview workspace: selecting a UI row must not be
    # rewritten by a bone selection that does not exist in this mode.
    if context.mode not in {"EDIT_ARMATURE", "POSE"}:
        return
    index = self.shot_rig_orientation_active_index
    if not 0 <= index < len(self.shot_rig_orientation_rules):
        return
    bone_name = self.shot_rig_orientation_rules[index].owner_bone
    if context.mode == "EDIT_ARMATURE":
        bone = self.data.edit_bones.get(bone_name)
    else:
        bone = self.data.bones.get(bone_name)
    if bone is None:
        return
    active_bone = (
        self.data.edit_bones.active
        if context.mode == "EDIT_ARMATURE"
        else self.data.bones.active
    )
    if active_bone == bone:
        return
    _m_common.IS_SYNCING_ORIENTATION_SELECTION = True
    try:
        if context.mode == "EDIT_ARMATURE":
            for candidate in self.data.edit_bones:
                candidate.select = False
                candidate.select_head = False
                candidate.select_tail = False
            bone.select = True
            bone.select_head = True
            bone.select_tail = True
            self.data.edit_bones.active = bone
        else:
            for candidate in self.data.bones:
                candidate.select = False
            bone.select = True
            self.data.bones.active = bone
    except (AttributeError, RuntimeError):
        pass
    finally:
        _m_common.IS_SYNCING_ORIENTATION_SELECTION = False

def sync_active_orientation_rule(context):
    
    if (
        _m_common.IS_SYNCING_ORIENTATION_SELECTION
        or context.mode not in {"EDIT_ARMATURE", "POSE"}
    ):
        return False
    meta_obj = _m_orientation.orientation_context_meta(context)
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return False
    active_bone = (
        context.active_pose_bone
        if context.mode == "POSE"
        else context.active_bone
    )
    if context.mode == "EDIT_ARMATURE":
        active_bone = meta_obj.data.edit_bones.active
    if (_m_common.MAPPING_COLLECTIONS_ENABLED or meta_obj.get("shot_rig_mapping_view_ORIENTATION", "__ALL__") == "__ALL__") and meta_obj.get("shot_rig_mapping_folder_selected_ORIENTATION", False) and (
        meta_obj.get("shot_rig_mapping_selection_bone_ORIENTATION", "") == (active_bone.name if active_bone else "")
    ):
        return False
    index = next(
        (
            candidate_index
            for candidate_index, rule in enumerate(
                meta_obj.shot_rig_orientation_rules
            )
            if active_bone and rule.owner_bone == active_bone.name
        ),
        -1,
    )
    if meta_obj.shot_rig_orientation_active_index == index:
        return False
    _m_common.IS_SYNCING_ORIENTATION_SELECTION = True
    try:
        meta_obj.shot_rig_orientation_active_index = index
    finally:
        _m_common.IS_SYNCING_ORIENTATION_SELECTION = False
    return True

def mapping_rules(owner, kind):
    return getattr(owner, "shot_rig_orientation_rules" if kind == "ORIENTATION" else "shot_rig_retarget_rules")

def mapping_index_property(kind):
    return "shot_rig_orientation_active_index" if kind == "ORIENTATION" else "shot_rig_retarget_active_index"

def mapping_ancestors(owner, uid, kind):
    folders = {item.uid: item for item in owner.shot_rig_mapping_collections if item.kind == kind}
    result = []
    seen = set()
    while uid in folders and uid not in seen:
        seen.add(uid)
        folder = folders[uid]
        result.append(folder)
        uid = folder.parent_uid
    return result

def mapping_rule_enabled(rule):
    if not _m_common.MAPPING_COLLECTIONS_ENABLED:
        return bool(rule.get("enabled", True))
    kind = "RETARGET" if hasattr(rule, "constraint_type") else "ORIENTATION"
    return bool(rule.get("enabled", True)) and all(
        folder.enabled for folder in mapping_ancestors(rule.id_data, rule.mapping_collection_uid, kind)
    )

def update_mapping_membership(self, context):
    if _m_common.IS_UNDOING_SHOT_RIG or not _m_common.MAPPING_COLLECTIONS_ENABLED:
        return
    if hasattr(self, "constraint_type"):
        update_retarget_enabled(self, context)

def update_mapping_collection_enabled(self, context):
    if _m_common.IS_UNDOING_SHOT_RIG or not _m_common.MAPPING_COLLECTIONS_ENABLED or self.kind != "RETARGET":
        return
    # Only mute existing constraints. Creating/rebuilding constraints is not
    # part of organizing the list and must not run from a folder checkbox.
    for rule in self.id_data.shot_rig_retarget_rules:
        update_retarget_enabled(rule, context)

class ShotRigMappingCollection(bpy.types.PropertyGroup):
    uid: bpy.props.StringProperty()
    kind: bpy.props.EnumProperty(items=(("ORIENTATION", "Orientation", ""), ("RETARGET", "Retarget", "")))
    parent_uid: bpy.props.StringProperty()
    title: bpy.props.StringProperty(description="Rename this mapping collection.", name="Collection Name", default="Collection")
    enabled: bpy.props.BoolProperty(name="Use Collection", default=True, update=update_mapping_collection_enabled)
    expanded: bpy.props.BoolProperty(description="Show or hide rows in this mapping collection.", name="Expand Collection", default=True)

def mapping_selection(owner, kind):
    rules = mapping_rules(owner, kind)
    index = getattr(owner, mapping_index_property(kind))
    if not _m_common.MAPPING_COLLECTIONS_ENABLED:
        return (rules[index], False) if 0 <= index < len(rules) else (None, False)
    if not owner.get("shot_rig_mapping_folder_selected_" + kind, False) and 0 <= index < len(rules):
        return rules[index], False
    uid = owner.get("shot_rig_mapping_view_" + kind, "__ALL__")
    folder = next((item for item in owner.shot_rig_mapping_collections if item.kind == kind and item.uid == uid), None)
    return folder, True

class SHOTRIG_OT_mapping_collection(bpy.types.Operator):
    bl_idname = "shot_rig.mapping_collection"
    bl_label = "Mapping Collection"
    bl_options = {"UNDO"}
    owner_name: bpy.props.StringProperty()
    kind: bpy.props.EnumProperty(items=(("ORIENTATION", "Orientation", ""), ("RETARGET", "Retarget", "")))
    action: bpy.props.EnumProperty(items=(
        ("ADD", "Create Collection", ""), ("SELECT", "Select Collection", ""),
        ("MOVE", "Move into Collection", ""), ("DELETE", "Delete Empty Collection", ""),
        ("DISSOLVE", "Remove Collection Only", "Move its contents up one level without deleting them"),
        ("TOGGLE", "Collapse / Expand", ""), ("TOGGLE_ALL", "Collapse / Expand All", ""),
        ("DESELECT", "Deselect", ""),
    ))
    destination: bpy.props.StringProperty()

    @classmethod
    def description(cls, _context, properties):
        if properties.action == "DISSOLVE":
            return _m_localization.tooltip(_m_common.DISSOLVE_BLOCK_TIP)
        return _m_localization.tooltip("Manage the mapping collection")

    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG:
            return {"CANCELLED"}
        if not _m_common.MAPPING_COLLECTIONS_ENABLED and self.action != "DESELECT":
            return {"CANCELLED"}
        owner = bpy.data.objects.get(self.owner_name)
        if owner is None or owner.type != "ARMATURE" or not _m_common.id_data_is_editable(owner):
            return {"CANCELLED"}
        selected, is_folder = mapping_selection(owner, self.kind)
        folders = owner.shot_rig_mapping_collections
        view_key = "shot_rig_mapping_view_" + self.kind
        selected_key = "shot_rig_mapping_folder_selected_" + self.kind
        if self.action in {"SELECT", "DESELECT"}:
            owner[view_key] = self.destination if self.action == "SELECT" else "__ALL__"
            owner[selected_key] = True
            owner["shot_rig_mapping_selection_bone_" + self.kind] = (
                owner.data.edit_bones.active.name if owner.mode == "EDIT" and owner.data.edit_bones.active
                else owner.data.bones.active.name if owner.data.bones.active else ""
            )
            setattr(owner, mapping_index_property(self.kind), -1)
        elif self.action == "ADD":
            parent = selected.uid if selected and is_folder else (
                selected.mapping_collection_uid if selected else ""
            )
            folder = folders.add()
            folder.uid = uuid.uuid4().hex
            folder.kind = self.kind
            folder.parent_uid = parent
            used = {item.title for item in folders if item != folder and item.kind == self.kind}
            title = "Collection"
            number = 1
            while title in used:
                title = f"Collection.{number:03d}"
                number += 1
            folder.title = title
            owner[view_key] = folder.uid
            owner[selected_key] = True
            active = owner.data.edit_bones.active if owner.mode == "EDIT" else owner.data.bones.active
            owner["shot_rig_mapping_selection_bone_" + self.kind] = active.name if active else ""
            setattr(owner, mapping_index_property(self.kind), -1)
        elif self.action == "MOVE":
            if selected is None:
                return {"CANCELLED"}
            destination = self.destination
            if destination and not any(item.uid == destination and item.kind == self.kind for item in folders):
                return {"CANCELLED"}
            if is_folder:
                if selected.uid == destination or selected in mapping_ancestors(owner, destination, self.kind):
                    return {"CANCELLED"}
                selected.parent_uid = destination
            else:
                selected.mapping_collection_uid = destination
        elif self.action in {"DELETE", "DISSOLVE"}:
            if not selected or not is_folder:
                return {"CANCELLED"}
            children = [item for item in folders if item.kind == self.kind and item.parent_uid == selected.uid]
            rows = [rule for rule in mapping_rules(owner, self.kind) if rule.mapping_collection_uid == selected.uid]
            if self.action == "DELETE" and (children or rows):
                self.report({"WARNING"}, _m_localization.report("Move the contents out before deleting this collection"))
                return {"CANCELLED"}
            parent_uid = selected.parent_uid
            for item in children:
                item.parent_uid = parent_uid
                if not selected.enabled:
                    item.enabled = False
            for rule in rows:
                if not selected.enabled:
                    rule.mapping_local_enabled = False
                rule.mapping_collection_uid = parent_uid
            index = next(index for index, item in enumerate(folders) if item == selected)
            folders.remove(index)
            owner[view_key] = parent_uid or "__ALL__"
        elif self.action == "TOGGLE":
            if not selected or not is_folder:
                return {"CANCELLED"}
            selected.expanded = not selected.expanded
        elif self.action == "TOGGLE_ALL":
            items = [item for item in folders if item.kind == self.kind]
            expand = not any(item.expanded for item in items)
            for item in items:
                item.expanded = expand
        _m_blocks.redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_MT_mapping_destination(bpy.types.Menu):
    bl_label = "Collection Block"
    bl_description = "Choose the collection to move the selected mapping to."

    def draw(self, context):
        owner = getattr(context, "shot_rig_mapping_owner", None)
        if owner is None:
            return
        kind = "ORIENTATION" if getattr(context, "shot_rig_mapping_orientation", None) == owner else "RETARGET"
        selected, is_folder = mapping_selection(owner, kind)
        if selected is None:
            return
        parent = selected.parent_uid if is_folder else selected.mapping_collection_uid
        items = [("", "Outside collections")] if parent else []
        for folder in owner.shot_rig_mapping_collections:
            if folder.kind != kind or folder.uid == parent:
                continue
            ancestors = mapping_ancestors(owner, folder.uid, kind)
            if is_folder and selected in ancestors:
                continue
            items.append((folder.uid, ": ".join(item.title for item in reversed(ancestors))))
        for uid, title in items:
            op = self.layout.operator("shot_rig.mapping_collection", text=title, translate=(not uid))
            op.owner_name, op.kind, op.action, op.destination = owner.name, kind, "MOVE", uid

def retarget_header_guide(context):
    ui_scale = max(context.preferences.system.ui_scale, 0.1)
    width = max(getattr(context.region, "width", 800) / ui_scale - 40.0, 1.0)
    action_width = 7.5 * 20.0
    guide = max(0.15, min(0.48, 0.5 - action_width / (2.0 * width)))
    return guide, min(0.95, action_width / (width * (1.0 - guide)))

class SHOTRIG_OT_set_mapping_enabled(bpy.types.Operator):
    bl_idname = "shot_rig.set_mapping_enabled"
    bl_label = "Enable / Disable Mapping Block"
    bl_description = "Enable or disable only this block or collection without drag-painting other checkboxes"
    bl_options = {"INTERNAL", "UNDO"}
    owner_name: bpy.props.StringProperty(options={"HIDDEN"})
    kind: bpy.props.EnumProperty(items=(("ORIENTATION", "Orientation", ""), ("RETARGET", "Retarget", "")))
    uid: bpy.props.StringProperty(options={"HIDDEN"})
    index: bpy.props.IntProperty(default=-1, options={"HIDDEN"})
    folder: bpy.props.BoolProperty(options={"HIDDEN"})
    value: bpy.props.BoolProperty(options={"HIDDEN"})

    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG or (self.folder and not _m_common.MAPPING_COLLECTIONS_ENABLED):
            return {"CANCELLED"}
        owner = bpy.data.objects.get(self.owner_name)
        if owner is None or owner.type != "ARMATURE" or not _m_common.id_data_is_editable(owner):
            return {"CANCELLED"}
        rows = owner.shot_rig_mapping_collections if self.folder else mapping_rules(owner, self.kind)
        selected = next((item for item in rows if item.uid == self.uid
                         and (not self.folder or item.kind == self.kind)), None) if self.uid else (
            rows[self.index] if not self.folder and 0 <= self.index < len(rows) else None)
        if selected is None:
            return {"CANCELLED"}
        prop = "enabled" if self.folder else "mapping_local_enabled"
        if getattr(selected, prop) == self.value:
            return {"CANCELLED"}
        setattr(selected, prop, self.value)
        _m_blocks.redraw_view3d_areas(context)
        return {"FINISHED"}

def draw_mapping_checkbox(layout, owner, kind, item, index=-1, folder=False):
    cell = layout.row(align=True)
    value = item.enabled if folder else item.mapping_local_enabled
    toggle = cell.operator("shot_rig.set_mapping_enabled", text="", emboss=False,
                           icon="CHECKBOX_HLT" if value else "CHECKBOX_DEHLT")
    toggle.owner_name, toggle.kind, toggle.uid = owner.name, kind, item.uid
    toggle.index, toggle.folder, toggle.value = index, folder, not value

def draw_mapping_collections(layout, owner, kind):
    if not _m_common.MAPPING_COLLECTIONS_ENABLED:
        return
    # Separate collection data from mapping rows: no synthetic constraints or
    # source/target names can be introduced by creating a folder.
    guide, _action_fraction = retarget_header_guide(bpy.context)
    grid = layout.split(factor=guide, align=True)
    filters = grid.row(align=True)
    filters.alignment = "LEFT"
    for text, destination in (("All", "__ALL__"), ("Outside", "__ROOT__")):
        op = filters.operator("shot_rig.mapping_collection", text=text,
                              depress=owner.get("shot_rig_mapping_view_" + kind, "__ALL__") == destination)
        op.owner_name, op.kind, op.action, op.destination = owner.name, kind, "SELECT", destination
    header = grid.row(align=True)
    header.context_pointer_set("shot_rig_mapping_owner", owner)
    # Use a context pointer to distinguish the two menus without draw-time RNA writes.
    if kind == "ORIENTATION":
        header.context_pointer_set("shot_rig_mapping_orientation", owner)
    caption = header.row(align=True)
    caption.ui_units_x = 4.8
    caption.alignment = "LEFT"
    caption.label(text="Collection Block:")
    selected, is_folder = mapping_selection(owner, kind)
    parent_uid = ((selected.parent_uid if is_folder else selected.mapping_collection_uid)
                  if selected is not None else "")
    path = ": ".join(item.title for item in reversed(mapping_ancestors(owner, parent_uid, kind)))
    destination = header.row(align=True)
    destination.enabled = selected is not None
    destination.menu("SHOTRIG_MT_mapping_destination", text=path or " ")
    actions = header.row(align=True)
    actions.alignment = "RIGHT"
    op = actions.operator("shot_rig.add_collection_block", text="", icon="COLLECTION_NEW")
    op.owner_name, op.kind = owner.name, kind
    dissolve = actions.row(align=True)
    dissolve.enabled = bool(selected is not None and is_folder)
    op = dissolve.operator("shot_rig.dissolve", text="", icon=_m_blocks.COLLECTION_DISSOLVE_ICON)
    op.owner_name, op.kind = owner.name, kind
    remove = actions.row(align=True)
    remove.enabled = bool(selected is not None and is_folder and not any(
        item.kind == kind and item.parent_uid == selected.uid for item in owner.shot_rig_mapping_collections
    ) and not any(rule.mapping_collection_uid == selected.uid for rule in mapping_rules(owner, kind)))
    op = remove.operator("shot_rig.remove_block", text="", icon="X")
    op.owner_name, op.kind = owner.name, kind
    folders = [item for item in owner.shot_rig_mapping_collections if item.kind == kind]
    for folder in sorted(folders, key=lambda item: (
        tuple(parent.title for parent in reversed(mapping_ancestors(owner, item.uid, kind)))
    )):
        ancestors = mapping_ancestors(owner, folder.parent_uid, kind)
        if any(not item.expanded for item in ancestors):
            continue
        row = layout.row(align=True)
        for _ in ancestors:
            row.label(text="", icon="BLANK1")
        draw_mapping_checkbox(row, owner, kind, folder, folder=True)
        content = row.row(align=True)
        content.active = folder.enabled and all(item.enabled for item in ancestors)
        content.prop(folder, "expanded", text="", emboss=False,
                 icon="TRIA_DOWN" if folder.expanded else "TRIA_RIGHT")
        op = content.operator("shot_rig.mapping_collection", text="", icon="OUTLINER_COLLECTION",
                          depress=owner.get("shot_rig_mapping_view_" + kind, "") == folder.uid)
        op.owner_name, op.kind, op.action, op.destination = owner.name, kind, "SELECT", folder.uid
        _m_shortcuts.draw_inline_rename_field(content, bpy.context, folder, "title")

def filter_mapping_rules(ui_list, owner, kind):
    matches = _m_common.list_name_matcher(ui_list)
    alphabetical = ui_list.use_filter_sort_alpha
    if not (matches or alphabetical or _m_common.MAPPING_COLLECTIONS_ENABLED):
        return [], []
    view = (owner.get("shot_rig_mapping_view_" + kind, "__ALL__")
            if _m_common.MAPPING_COLLECTIONS_ENABLED else "__ALL__")
    flags = []
    names = []
    for index, rule in enumerate(mapping_rules(owner, kind)):
        visible = (view == "__ALL__" or (view == "__ROOT__" and not rule.mapping_collection_uid)
                   or any(folder.uid == view for folder in mapping_ancestors(owner, rule.mapping_collection_uid, kind)))
        if matches and visible:
            visible = matches(rule.mapping_label, rule.owner_bone, rule.target_bone)
        if alphabetical:
            names.append((index, (rule.mapping_label or rule.owner_bone).casefold()))
        flags.append(ui_list.bitflag_filter_item if visible else 0)
    order = bpy.types.UI_UL_list.sort_items_helper(names, key=lambda pair: pair[1]) if names else []
    return flags, order

class ShotRigOrientationRule(bpy.types.PropertyGroup):
    mapping_local_enabled: bpy.props.BoolProperty(description="Enable this mapping without changing other blocks.", name="Use", get=lambda self: self.get("enabled", True), set=lambda self, value: self.__setitem__("enabled", value), options=set(), override={"LIBRARY_OVERRIDABLE"})
    mapping_collection_uid: bpy.props.StringProperty(description="Set the collection containing this mapping.", name="Collection", default="", options=set(), override={"LIBRARY_OVERRIDABLE"})
    mapping_label: bpy.props.StringProperty(description="Rename this mapping in the list without renaming its bones.", name="Block Name", default="", options=set(), override={"LIBRARY_OVERRIDABLE"})
    uid: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
        override={"LIBRARY_OVERRIDABLE"},
    )
    enabled: bpy.props.BoolProperty(
        name="Use",
        get=mapping_rule_enabled,
        set=lambda self, value: self.__setitem__("enabled", value),
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    owner_bone: bpy.props.StringProperty(
        description="Choose the META bone whose rest orientation will be adjusted.",
        name="META Bone",
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    target_bone: bpy.props.StringProperty(
        description="Choose the TARGET bone used as the orientation reference.",
        name="TARGET Bone",
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )

class ShotRigRetargetRule(bpy.types.PropertyGroup):
    mapping_local_enabled: bpy.props.BoolProperty(name="Use", get=lambda self: self.get("enabled", True), set=lambda self, value: self.__setitem__("enabled", value), update=update_retarget_enabled, options=set(), override={"LIBRARY_OVERRIDABLE"})
    mapping_collection_uid: bpy.props.StringProperty(name="Collection", default="", update=update_mapping_membership, options=set(), override={"LIBRARY_OVERRIDABLE"})
    mapping_label: bpy.props.StringProperty(name="Block Name", default="", options=set(), override={"LIBRARY_OVERRIDABLE"})
    uid: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
        override={"LIBRARY_OVERRIDABLE"},
    )
    owner_bone: bpy.props.StringProperty(
        description="Choose the RIG bone that receives the motion.",
        name="RIG Bone",
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    enabled: bpy.props.BoolProperty(
        name="Use",
        get=mapping_rule_enabled,
        set=lambda self, value: self.__setitem__("enabled", value),
        update=update_retarget_enabled,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bake_location: bpy.props.BoolProperty(
        name="Location",
        description="Bake the visual location of this Retarget Block's RIG bone",
        default=False,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bake_rotation: bpy.props.BoolProperty(
        name="Rotation",
        description="Bake the visual rotation of this Retarget Block's RIG bone",
        default=True,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bake_scale: bpy.props.BoolProperty(
        name="Scale",
        description="Bake the visual scale of this Retarget Block's RIG bone",
        default=False,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bake_properties: bpy.props.BoolProperty(
        name="Custom Properties",
        translation_context=_m_localization.CONTEXT,
        description=(
            "Bake this RIG bone's custom properties. Constraint settings are not baked."
        ),
        default=False,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    constraint_type: bpy.props.EnumProperty(
        description="Choose how motion is transferred to the RIG bone.",
        name="Constraint",
        items=_m_common.RETARGET_CONSTRAINT_ITEMS,
        default="COPY_TRANSFORMS",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    target_bone: bpy.props.StringProperty(
        description="Choose the TARGET bone that supplies the motion.",
        name="Target Bone",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    influence: bpy.props.FloatProperty(
        description="Set the strength of this retarget constraint.",
        name="Influence",
        min=0.0,
        max=1.0,
        default=1.0,
        subtype="FACTOR",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    target_space: bpy.props.EnumProperty(
        description="Choose the coordinate space in which the source transform is read.",
        name="Target",
        items=_m_common.RETARGET_TARGET_SPACE_ITEMS,
        default="LOCAL",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    owner_space: bpy.props.EnumProperty(
        description="Choose the coordinate space in which the result is applied to the RIG bone.",
        name="Owner",
        items=_m_common.RETARGET_SPACE_ITEMS,
        default="LOCAL",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    use_x: bpy.props.BoolProperty(description="Transfer motion on the X axis.", name="X", default=True, update=update_retarget_rule, options=set(), override={"LIBRARY_OVERRIDABLE"})
    use_y: bpy.props.BoolProperty(description="Transfer motion on the Y axis.", name="Y", default=True, update=update_retarget_rule, options=set(), override={"LIBRARY_OVERRIDABLE"})
    use_z: bpy.props.BoolProperty(description="Transfer motion on the Z axis.", name="Z", default=True, update=update_retarget_rule, options=set(), override={"LIBRARY_OVERRIDABLE"})
    invert_x: bpy.props.BoolProperty(description="Invert transferred motion on the X axis.", name="X", update=update_retarget_rule, options=set(), override={"LIBRARY_OVERRIDABLE"})
    invert_y: bpy.props.BoolProperty(description="Invert transferred motion on the Y axis.", name="Y", update=update_retarget_rule, options=set(), override={"LIBRARY_OVERRIDABLE"})
    invert_z: bpy.props.BoolProperty(description="Invert transferred motion on the Z axis.", name="Z", update=update_retarget_rule, options=set(), override={"LIBRARY_OVERRIDABLE"})
    use_offset: bpy.props.BoolProperty(
        description="Keep the original transform as an offset when applying the mapped motion.",
        name="Offset",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    power: bpy.props.FloatProperty(
        description="Set the exponent used to adjust the transferred scale.",
        name="Power",
        default=1.0,
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    mix_mode: bpy.props.EnumProperty(
        description="Choose how the transferred transform combines with the existing pose.",
        name="Mix",
        items=(
            ("REPLACE", "Replace", ""),
            ("BEFORE", "Before Original", ""),
            ("AFTER", "After Original", ""),
            ("ADD", "Add", ""),
            ("OFFSET", "Offset", ""),
        ),
        default="REPLACE",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    map_from: bpy.props.EnumProperty(
        description="Choose which source transform is measured.",
        name="Map From",
        translation_context=_m_localization.CONTEXT,
        items=(
            ("LOCATION", "Location", ""),
            ("ROTATION", "Rotation", ""),
            ("SCALE", "Scale", ""),
        ),
        default="LOCATION",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    map_to: bpy.props.EnumProperty(
        description="Choose which transform the mapping drives on the RIG bone.",
        name="Map To",
        translation_context=_m_localization.CONTEXT,
        items=(
            ("LOCATION", "Location", ""),
            ("ROTATION", "Rotation", ""),
            ("SCALE", "Scale", ""),
        ),
        default="LOCATION",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    map_to_x_from: bpy.props.EnumProperty(
        description="Choose the source axis that drives the X output.",
        name="X Source",
        items=_m_common.RETARGET_AXIS_ITEMS,
        default="X",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    map_to_y_from: bpy.props.EnumProperty(
        description="Choose the source axis that drives the Y output.",
        name="Y Source",
        items=_m_common.RETARGET_AXIS_ITEMS,
        default="Y",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    map_to_z_from: bpy.props.EnumProperty(
        description="Choose the source axis that drives the Z output.",
        name="Z Source",
        items=_m_common.RETARGET_AXIS_ITEMS,
        default="Z",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    use_motion_extrapolate: bpy.props.BoolProperty(
        description="Continue the mapping outside the specified input range.",
        name="Extrapolate",
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    from_min: bpy.props.FloatVectorProperty(
        description="Set the lower input limit on each axis.",
        name="From Min",
        translation_context=_m_localization.CONTEXT,
        size=3,
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    from_max: bpy.props.FloatVectorProperty(
        description="Set the upper input limit on each axis.",
        name="From Max",
        translation_context=_m_localization.CONTEXT,
        size=3,
        default=(1.0, 1.0, 1.0),
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    to_min: bpy.props.FloatVectorProperty(
        description="Set the output value that corresponds to the lower input limit.",
        name="To Min",
        translation_context=_m_localization.CONTEXT,
        size=3,
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    to_max: bpy.props.FloatVectorProperty(
        description="Set the output value that corresponds to the upper input limit.",
        name="To Max",
        translation_context=_m_localization.CONTEXT,
        size=3,
        default=(1.0, 1.0, 1.0),
        update=update_retarget_rule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )

def retarget_pair_for_context(context):
    active = _m_pairing.get_context_armature(context)
    if active is None or active.type != "ARMATURE":
        return None, None
    props = _m_common.get_props(context)
    hinted_owner = props.retarget_owner_object
    if (
        hinted_owner
        and hinted_owner.type == "ARMATURE"
        and _m_pairing.object_is_scene_linked(hinted_owner, context.scene)
        and (
            active == hinted_owner
            or hinted_owner.shot_rig_retarget_target == active
        )
    ):
        return hinted_owner, hinted_owner.shot_rig_retarget_target

    if active.shot_rig_retarget_target:
        return active, active.shot_rig_retarget_target

    for candidate in context.scene.objects:
        if (
            candidate.type == "ARMATURE"
            and candidate.shot_rig_retarget_target == active
        ):
            return candidate, active
    if (
        active == props.rig_object
        or _m_storage.rig_has_runtime_rules(active)
        or active.name.startswith(_m_common.RIG_PREFIX)
    ):
        return active, active.shot_rig_retarget_target
    return None, None

def retarget_context_rig(context):
    owner, _target = retarget_pair_for_context(context)
    return owner

def active_is_retarget_owner(context, owner):
    return owner is not None and _m_pairing.get_context_armature(context) == owner

def runtime_switch_direction_sources(rig_obj):
    raw_payload = _m_storage.runtime_rule_payload_from_rig(rig_obj)
    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return set()
    rules = payload.get("rules", []) if isinstance(payload, dict) else []
    return {
        str(values.get("bone_name", ""))
        for values in rules
        if (
            isinstance(values, dict)
            and values.get("enabled", True)
            and values.get("switch_direction", False)
            and values.get("bone_name")
        )
    }

def automatic_retarget_candidates(rig_obj, target_obj):
    pairs, unmatched, _, skipped = retarget_plan(rig_obj, target_obj)
    return pairs, unmatched + skipped


def retarget_plan(rig_obj, target_obj):
    if (
        rig_obj is None
        or rig_obj.type != "ARMATURE"
        or target_obj is None
        or target_obj.type != "ARMATURE"
    ):
        return [], 0, None, 0
    try:
        driver_map = json.loads(
            str(rig_obj.get(_m_common.RIG_DRIVER_BONE_MAP_KEY, "{}"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        driver_map = {}
    if not isinstance(driver_map, dict):
        driver_map = {}

    meta_obj = _m_pairing.source_meta_for_rig(rig_obj)
    orientation_map = {}
    if (
        meta_obj is not None
        and meta_obj.shot_rig_orientation_target == target_obj
    ):
        orientation_map = {
            rule.owner_bone: rule.target_bone
            for rule in meta_obj.shot_rig_orientation_rules
            if (
                rule.enabled
                and rule.owner_bone
                and rule.target_bone in target_obj.data.bones
            )
        }

    export = _m_export_mapping.export_targets(rig_obj, target_obj)
    if export is not None:
        mapped = {driver_map[source] for source in export if source in driver_map}
        mapped.update(name for source, chain in _m_weights.rig_org_segment_map(rig_obj).items()
                      if source in export for name in chain)
    switched_sources = runtime_switch_direction_sources(rig_obj)
    candidates = []
    unmatched = 0
    used_targets = set()
    used_owners = set()
    skipped = 0
    # Reserve explicit Orientation Blocks before automatic matches.
    for source_name in sorted(driver_map, key=lambda source: source not in orientation_map):
        generated_name = driver_map[source_name]
        source_name = str(source_name)
        owner_name = str(generated_name)
        target_name = orientation_map.get(source_name, "")
        if not target_name and export is not None:
            target_name = export.get(source_name, "")
        elif not target_name:
            target_name = _m_orientation.matching_orientation_target_name(
                source_name,
                target_obj,
                excluded_target_names=used_targets,
            )
        if not target_name or target_name in used_targets or target_name not in target_obj.pose.bones:
            unmatched += 1
            continue
        switch_proxy_name = _m_common.switched_control_bone_name(
            _m_common.MCH_PREFIX,
            source_name,
            True,
        )
        if (
            source_name in switched_sources
            or switch_proxy_name in rig_obj.pose.bones
        ):
            for prefix in _m_common.SIMPLE_CONTROL_PREFIXES:
                parent_name = _m_common.generated_bone_name(prefix, source_name, "_Parent")
                parent = rig_obj.pose.bones.get(parent_name)
                if parent and not parent.bone.get("shot_rig_shared_root"):
                    owner_name = parent_name
                    break
            else:
                # The hidden Switch Direction proxy still matches the source
                # axes when there's no joint and thus no visible CTRL parent.
                if switch_proxy_name in rig_obj.pose.bones:
                    owner_name = switch_proxy_name
        if export is not None and source_name not in orientation_map and (
            owner_name in used_owners or owner_name.startswith((_m_common.IK_PREFIX, _m_common.SPL_PREFIX))
            or (owner_name in rig_obj.pose.bones and _m_export_mapping.driven_by_mapped_bone(rig_obj, owner_name, mapped))
        ):
            # Solved IK/SPL segments and procedural correctives do not
            # need an additional animation input.
            skipped += 1
            continue
        if owner_name not in rig_obj.pose.bones:
            unmatched += 1
            continue
        candidates.append((owner_name, target_name))
        used_owners.add(owner_name)
        used_targets.add(target_name)
    return candidates, unmatched, export, skipped

def retarget_rule_bake_channels(rule):
    channels = set()
    if rule.bake_location:
        channels.add("LOCATION")
    if rule.bake_rotation:
        channels.add("ROTATION")
    if rule.bake_scale:
        channels.add("SCALE")
    if rule.bake_properties:
        channels.add("PROPS")
    return channels

def retarget_rule_bake_channel_letters(rule):
    return "".join(
        letter
        for property_name, letter in (
            ("bake_location", "L"),
            ("bake_rotation", "R"),
            ("bake_scale", "S"),
            ("bake_properties", "C"),
        )
        if getattr(rule, property_name)
    )

def retarget_rule_has_matching_mirror(rule, rules):
    mirrored_owner = _m_common.mirror_side_text(rule.owner_bone)
    if not mirrored_owner or mirrored_owner == rule.owner_bone:
        return False
    mirrored_target = _m_common.mirror_side_text(rule.target_bone)
    ignored = {"name", "uid", "owner_bone", "target_bone"}
    source_values = {
        key: value
        for key, value in serialize_retarget_rule(rule).items()
        if key not in ignored
    }
    return any(
        candidate is not rule
        and candidate.owner_bone == mirrored_owner
        and candidate.target_bone == mirrored_target
        and {
            key: value
            for key, value in serialize_retarget_rule(candidate).items()
            if key not in ignored
        } == source_values
        for candidate in rules
    )

class SHOTRIG_UL_retarget_rules(bpy.types.UIList):
    def filter_items(self, context, data, propname):
        return filter_mapping_rules(self, data, "RETARGET")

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
        layout.context_pointer_set("shot_rig_retarget_block_row", item)
        row = layout.row(align=True)
        draw_mapping_checkbox(row, _data, "RETARGET", item, _index)
        row = row.row(align=True)
        row.active = item.enabled
        _m_shortcuts.draw_inline_rename_field(row, context, item, "mapping_label", icon="FONT_DATA")
        row.label(text=item.owner_bone or "<missing bone>", icon="BONE_DATA")
        label = dict(
            (identifier, name)
            for identifier, name, _description in _m_common.RETARGET_CONSTRAINT_ITEMS
        ).get(item.constraint_type, item.constraint_type)
        row.label(text=label)
        channel_letters = retarget_rule_bake_channel_letters(item)
        row.label(text=channel_letters or "-", icon="ACTION")
        if retarget_rule_has_matching_mirror(
            item,
            _data.shot_rig_retarget_rules,
        ):
            row.label(text="", icon="MOD_MIRROR")

class SHOTRIG_OT_add_retarget_rule(bpy.types.Operator):
    bl_idname = "shot_rig.add_retarget_rule"
    bl_label = "Add Retarget Block"
    bl_description = _m_common.sidebar_shortcut_description(
        "Add a Retarget Block for each selected RIG control",
        "ADD",
    )
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return (
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
            and active_is_retarget_owner(context, owner)
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        if context.mode == "POSE":
            selected = list(context.selected_pose_bones or ())
            if not selected and context.active_pose_bone:
                selected = [context.active_pose_bone]
        else:
            selected = [
                pose_bone
                for pose_bone in rig_obj.pose.bones
                if pose_bone.select
            ]
            active_bone = rig_obj.data.bones.active
            if not selected and active_bone and active_bone.name in rig_obj.pose.bones:
                selected = [rig_obj.pose.bones[active_bone.name]]
        if not selected:
            message = "Select one or more RIG bones."
            set_retarget_status(rig_obj, message, True)
            return {"CANCELLED"}

        existing = {
            rule.owner_bone
            for rule in rig_obj.shot_rig_retarget_rules
        }
        last_index = rig_obj.shot_rig_retarget_active_index
        for pose_bone in selected:
            if pose_bone.name in existing:
                continue
            rule = rig_obj.shot_rig_retarget_rules.add()
            rule.uid = uuid.uuid4().hex
            rule.owner_bone = pose_bone.name
            sync_retarget_constraint(rule, context)
            last_index = len(rig_obj.shot_rig_retarget_rules) - 1
        rig_obj.shot_rig_retarget_active_index = last_index
        set_retarget_status(
            rig_obj,
            f"Retarget Blocks ready: {len(rig_obj.shot_rig_retarget_rules)}.",
        )
        return {"FINISHED"}

def initialize_retarget_bake_channels(rule, target_obj, target_bone_name):
    """Use translation only for a TARGET hierarchy root; rotate all bones."""
    target_bone = (
        target_obj.data.bones.get(target_bone_name)
        if target_obj is not None and target_obj.type == "ARMATURE"
        else None
    )
    rule.bake_location = bool(target_bone is not None and target_bone.parent is None)
    rule.bake_rotation = True
    rule.bake_scale = False
    rule.bake_properties = False

class SHOTRIG_OT_auto_retarget_rules(bpy.types.Operator):
    bl_idname = "shot_rig.auto_retarget_rules"
    bl_label = "Auto Retarget Blocks"
    bl_description = (
        "Match Orientation Blocks, exported DEF segments or TARGET bone names. "
        "For a DEF export, transfer location, rotation and scale to the mapped controls."
    )
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return bool(
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
            and (
                context.mode == "OBJECT"
                or active_is_retarget_owner(context, owner)
            )
            and owner.shot_rig_retarget_target is not None
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        target_obj = (
            rig_obj.shot_rig_retarget_target
            if rig_obj
            else None
        )
        if rig_obj is None or target_obj is None:
            return {"CANCELLED"}

        candidates, unmatched, export, skipped = retarget_plan(
            rig_obj,
            target_obj,
        )
        existing_owners = {
            rule.owner_bone
            for rule in rig_obj.shot_rig_retarget_rules
        }
        added = set()
        kept = 0
        last_index = rig_obj.shot_rig_retarget_active_index
        for owner_name, target_name in candidates:
            if owner_name in existing_owners:
                kept += 1
                continue
            previous = _m_common.IS_SYNCING_RETARGET_RULE
            _m_common.IS_SYNCING_RETARGET_RULE = True
            try:
                rule = rig_obj.shot_rig_retarget_rules.add()
                rule.uid = uuid.uuid4().hex
                rule.owner_bone = owner_name
                rule.target_bone = target_name
                initialize_retarget_bake_channels(rule, target_obj, target_name)
                if export is not None:
                    rule.bake_location = rule.bake_scale = True
                    if _m_export_mapping.same_rest_frame(
                        rig_obj.data.bones[owner_name], target_obj.data.bones[target_name]
                    ):
                        # The export omits ORG and other intermediate parents.
                        rule.target_space = rule.owner_space = "POSE"
            finally:
                _m_common.IS_SYNCING_RETARGET_RULE = previous
            sync_retarget_constraint(rule)
            existing_owners.add(owner_name)
            added.add(owner_name)
            last_index = len(rig_obj.shot_rig_retarget_rules) - 1

        protected = export is not None and bool(added) and _m_export_mapping.enable_mapped_fk(rig_obj, added)
        if added:
            context.view_layer.update()
        rig_obj.shot_rig_retarget_active_index = last_index
        if not candidates:
            set_retarget_status(
                rig_obj,
                (
                    "Problem: Automatic Retarget Blocks were not added.\n"
                    "Context: Orientation Blocks and automatic name "
                    "matching found no valid META-to-TARGET pairs.\n"
                    "Action: Run Auto for Orientation Blocks first, check "
                    "TARGET naming, or add Retarget Blocks manually."
                ),
                True,
            )
            return {"CANCELLED"}

        set_retarget_status(
            rig_obj,
            (
                f"Automatic Retarget Blocks added: {len(added)}. "
                f"Existing blocks preserved: {kept}. "
                f"Unmatched source bones: {unmatched}."
                + (f"\nDetails: Bones already controlled by the rig: {skipped}." if skipped else "")
                + ("\nAction: Switch animated chains to FK before baking. Existing keys and drivers were preserved."
                   if protected else "")
            ),
        )
        return {"FINISHED"}

class SHOTRIG_OT_switch_retarget_rig(bpy.types.Operator):
    bl_idname = "shot_rig.switch_retarget_rig"
    bl_label = "Switch TARGET"
    bl_description = _m_common.sidebar_shortcut_description(
        (
            "Switch between the active META/RIG workflow and TARGET in the "
            "corresponding Edit or Pose Mode"
        ),
        "SWITCH",
    )
    bl_options = {"UNDO"}

    destination: bpy.props.EnumProperty(
        items=(
            ("AUTO", "Automatic", "Use the current Shot_Retarget workflow"),
            ("META", "META", "Open META in Edit Mode"),
            ("RIG", "RIG", "Open RIG in Pose Mode"),
            ("TARGET", "TARGET", "Open TARGET in the requested mode"),
        ),
        default="AUTO",
        options={"HIDDEN"},
    )
    target_mode: bpy.props.EnumProperty(
        items=(
            ("EDIT", "Edit", "Open TARGET in Edit Mode"),
            ("POSE", "Pose", "Open TARGET in Pose Mode"),
        ),
        default="POSE",
        options={"HIDDEN"},
    )

    @classmethod
    def poll(cls, context):
        if context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"} and all(
                _m_pairing.rig_pair_for_object(_m_pairing.get_context_armature(context), repair=False)):
            return True
        if context.mode in {"OBJECT", "EDIT_ARMATURE"}:
            meta_obj, target_obj = _m_orientation.orientation_pair_for_context(context)
            if (
                meta_obj is not None
                and target_obj is not None
                and _m_pairing.get_context_armature(context) in {meta_obj, target_obj}
            ):
                return True
        owner, target = retarget_pair_for_context(context)
        return (
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
            and target is not None
            and _m_pairing.get_context_armature(context) in {owner, target}
        )

    def execute(self, context):
        
        if self.destination != "AUTO":
            props = _m_common.get_props(context)
            active = _m_pairing.get_context_armature(context)
            meta_obj = _m_orientation.orientation_context_meta(context)
            rig_obj = retarget_context_rig(context)
            if meta_obj is None and rig_obj is not None:
                meta_obj = _m_pairing.source_meta_for_rig(rig_obj)
            if rig_obj is None and meta_obj is not None:
                candidate = _m_pairing.linked_rig_for_meta(meta_obj)
                if _m_pairing.object_is_scene_linked(candidate, context.scene):
                    rig_obj = candidate
            target_obj = None
            if active == meta_obj and meta_obj is not None:
                target_obj = meta_obj.shot_rig_orientation_target
            elif active == rig_obj and rig_obj is not None:
                target_obj = rig_obj.shot_rig_retarget_target
            else:
                orientation_target = (
                    meta_obj.shot_rig_orientation_target
                    if meta_obj is not None
                    else None
                )
                retarget_target = (
                    rig_obj.shot_rig_retarget_target
                    if rig_obj is not None
                    else None
                )
                target_obj = orientation_target or retarget_target

            destination = {
                "META": meta_obj,
                "RIG": rig_obj,
                "TARGET": target_obj,
            }.get(self.destination)
            destination_mode = {
                "META": "EDIT",
                "RIG": "POSE",
                "TARGET": self.target_mode,
            }[self.destination]
            if destination is None or not _m_pairing.object_is_scene_linked(
                destination,
                context.scene,
            ):
                owner = meta_obj or rig_obj
                if owner is not None:
                    set_retarget_status(
                        owner,
                        (
                            f"Problem: {self.destination} is not available.\n"
                            "Action: Restore the META/RIG pair or assign "
                            "TARGET, then try again."
                        ),
                        True,
                    )
                return {"CANCELLED"}

            # Preserve the two established assignment workflows. A TARGET
            # Edit bone is assigned only when returning to META; a TARGET
            # Pose bone is assigned only when returning to RIG.
            if (
                active == target_obj
                and self.destination == "META"
                and context.mode == "EDIT_ARMATURE"
                and meta_obj is not None
            ):
                active_bone = target_obj.data.edit_bones.active
                index = meta_obj.shot_rig_orientation_active_index
                if (
                    active_bone is not None
                    and active_bone.select
                    and 0 <= index < len(meta_obj.shot_rig_orientation_rules)
                ):
                    meta_obj.shot_rig_orientation_rules[
                        index
                    ].target_bone = active_bone.name
            elif (
                active == target_obj
                and self.destination == "RIG"
                and context.mode == "POSE"
                and rig_obj is not None
            ):
                active_bone = context.active_pose_bone
                index = rig_obj.shot_rig_retarget_active_index
                if (
                    active_bone is not None
                    and 0 <= index < len(rig_obj.shot_rig_retarget_rules)
                ):
                    rule = rig_obj.shot_rig_retarget_rules[index]
                    _m_common.IS_SYNCING_RETARGET_RULE = True
                    try:
                        rule.target_bone = active_bone.name
                    finally:
                        _m_common.IS_SYNCING_RETARGET_RULE = False
                    sync_retarget_constraint(rule, context)

            try:
                if context.mode != "OBJECT" and bpy.ops.object.mode_set.poll():
                    bpy.ops.object.mode_set(mode="OBJECT")
                destination.hide_set(False)
                destination.hide_viewport = False
                _m_visibility.select_active(context, destination)
                if bpy.ops.object.mode_set.poll():
                    bpy.ops.object.mode_set(mode=destination_mode)
            except RuntimeError as error:
                owner = meta_obj or rig_obj
                if owner is not None:
                    set_retarget_status(
                        owner,
                        f"Problem: Retarget switch failed: {error}",
                        True,
                    )
                return {"CANCELLED"}
            if rig_obj is not None:
                props.retarget_owner_object = rig_obj
            owner = meta_obj if destination_mode == "EDIT" else rig_obj
            if owner is not None:
                set_retarget_status(
                    owner,
                    (
                        f"Result: {self.destination} opened: "
                        f"{destination.name} in {destination_mode.title()} "
                        "Mode.\nAction: Continue orientation or retarget "
                        "setup."
                    ),
                )
            _m_blocks.redraw_view3d_areas(context)
            return {"FINISHED"}

        if context.mode in {"OBJECT", "EDIT_ARMATURE"}:
            meta_obj, target_obj = _m_orientation.orientation_pair_for_context(context)
            active = _m_pairing.get_context_armature(context)
            if (
                meta_obj is not None
                and target_obj is not None
                and active in {meta_obj, target_obj}
            ):
                destination = target_obj if active == meta_obj else meta_obj
                assigned_pair = None
                if active == target_obj:
                    active_bone = (
                        target_obj.data.edit_bones.active
                        if context.mode == "EDIT_ARMATURE"
                        else target_obj.data.bones.active
                    )
                    index = meta_obj.shot_rig_orientation_active_index
                    if (
                        active_bone is not None
                        and active_bone.select
                        and 0 <= index
                        < len(meta_obj.shot_rig_orientation_rules)
                    ):
                        rule = meta_obj.shot_rig_orientation_rules[index]
                        rule.target_bone = active_bone.name
                        assigned_pair = (rule.owner_bone, active_bone.name)
                try:
                    if context.mode != "OBJECT" and bpy.ops.object.mode_set.poll():
                        bpy.ops.object.mode_set(mode="OBJECT")
                    destination.hide_set(False)
                    destination.hide_viewport = False
                    _m_visibility.select_active(context, destination)
                    if bpy.ops.object.mode_set.poll():
                        bpy.ops.object.mode_set(mode="EDIT")
                except RuntimeError as error:
                    set_retarget_status(
                        meta_obj,
                        f"Orientation switch failed: {error}",
                        True,
                    )
                    return {"CANCELLED"}
                if assigned_pair is not None:
                    owner_name, target_name = assigned_pair
                    set_retarget_status(
                        meta_obj,
                        (
                            f"Result: TARGET bone assigned: {target_name} -> "
                            f"{owner_name}.\n"
                            "Context: Active Orientation Block updated while "
                            "returning to META.\n"
                            "Action: Run Normalize Orientation when the "
                            "required blocks are configured."
                        ),
                    )
                else:
                    set_retarget_status(
                        meta_obj,
                        (
                            f"Result: Orientation workspace opened: "
                            f"{destination.name} in Edit Mode.\n"
                            "Action: Select a TARGET bone and switch back to "
                            "META to assign it to the active Orientation Block."
                        ),
                    )
                _m_blocks.redraw_view3d_areas(context)
                return {"FINISHED"}

        owner, target = retarget_pair_for_context(context)
        active = _m_pairing.get_context_armature(context)
        if not owner or not target:
            return {"CANCELLED"}

        props = _m_common.get_props(context)
        props.retarget_owner_object = owner
        destination = target if active == owner else owner

        if active == target:
            active_bone = context.active_pose_bone
            index = owner.shot_rig_retarget_active_index
            if (
                active_bone
                and 0 <= index < len(owner.shot_rig_retarget_rules)
            ):
                rule = owner.shot_rig_retarget_rules[index]
                _m_common.IS_SYNCING_RETARGET_RULE = True
                try:
                    rule.target_bone = active_bone.name
                finally:
                    _m_common.IS_SYNCING_RETARGET_RULE = False
                pose_bone = owner.pose.bones.get(rule.owner_bone)
                constraint = (
                    pose_bone.constraints.get(
                        retarget_constraint_name(rule.uid)
                    )
                    if pose_bone
                    else None
                )
                if constraint:
                    constraint.target = target
                    constraint.subtarget = active_bone.name
                set_retarget_status(
                    owner,
                    (
                        f"Target bone assigned: {active_bone.name} "
                        f"-> {rule.owner_bone}."
                    ),
                )

        try:
            if context.mode != "OBJECT" and bpy.ops.object.mode_set.poll():
                bpy.ops.object.mode_set(mode="OBJECT")
            destination.hide_set(False)
            destination.hide_viewport = False
            _m_visibility.select_active(context, destination)
            if bpy.ops.object.mode_set.poll():
                bpy.ops.object.mode_set(mode="POSE")
        except RuntimeError as error:
            set_retarget_status(
                owner,
                f"Unable to switch RIG: {error}",
                True,
            )
            return {"CANCELLED"}
        _m_blocks.redraw_view3d_areas(context)
        set_retarget_status(
            owner,
            f"Retarget workspace opened: {destination.name} in Pose Mode.",
        )
        return {"FINISHED"}

def retarget_object_navigation_pair(
    context,
    orientation_meta=None,
    rig_obj=None,
):
    resolved_rig = rig_obj
    if resolved_rig is None and orientation_meta is not None:
        candidate = _m_pairing.linked_rig_for_meta(orientation_meta)
        if _m_pairing.object_is_scene_linked(candidate, context.scene):
            resolved_rig = candidate
    if resolved_rig is None:
        resolved_rig = retarget_context_rig(context)
    target_obj = (
        orientation_meta.shot_rig_orientation_target
        if orientation_meta is not None
        else (
            resolved_rig.shot_rig_retarget_target
            if resolved_rig is not None
            else None
        )
    )
    return resolved_rig, target_obj

class SHOTRIG_OT_go_to_retarget_object(bpy.types.Operator):
    bl_idname = "shot_rig.go_to_retarget_object"
    bl_label = "Go to RIG/TARGET"
    bl_description = (
        "Open META, RIG, or TARGET in the mode required by the current "
        "retargeting workflow"
    )
    bl_options = {"UNDO"}

    target: bpy.props.EnumProperty(
        items=(
            ("META", "META", "Open META for orientation setup"),
            ("RIG", "RIG", "Open the generated RIG"),
            ("TARGET", "TARGET", "Open the animation TARGET"),
        ),
    )
    target_mode: bpy.props.EnumProperty(
        items=(
            ("EDIT", "Edit", "Open TARGET in Edit Mode"),
            ("POSE", "Pose", "Open TARGET in Pose Mode"),
        ),
        default="POSE",
        options={"HIDDEN"},
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and _m_pairing.get_context_armature(context) is not None

    def execute(self, context):
        orientation_meta = _m_orientation.orientation_context_meta(context)
        rig_obj = None if orientation_meta is not None else retarget_context_rig(context)
        rig_obj, target_obj = retarget_object_navigation_pair(
            context,
            orientation_meta=orientation_meta,
            rig_obj=rig_obj,
        )
        if self.target == "META":
            destination = orientation_meta or (_m_pairing.source_meta_for_rig(rig_obj) if rig_obj else None)
            destination_mode = "EDIT"
        elif self.target == "RIG":
            destination = rig_obj
            destination_mode = "POSE"
        else:
            destination = target_obj
            destination_mode = self.target_mode
        if destination is None or not _m_pairing.object_is_scene_linked(
            destination,
            context.scene,
        ):
            message = (
                f"{self.target} is not available. Assign TARGET or restore "
                "the missing META/RIG pair member, then try again."
            )
            owner = orientation_meta or rig_obj
            if owner is not None:
                set_retarget_status(owner, message, True)
            else:
                self.report({"ERROR"}, _m_localization.report(message))
            return {"CANCELLED"}
        try:
            destination.hide_set(False)
            destination.hide_viewport = False
            _m_visibility.select_active(context, destination)
            if bpy.ops.object.mode_set.poll():
                bpy.ops.object.mode_set(mode=destination_mode)
        except RuntimeError as error:
            owner = orientation_meta or rig_obj
            if owner is not None:
                set_retarget_status(
                    owner,
                    f"Unable to open {self.target}: {error}",
                    True,
                )
            return {"CANCELLED"}
        if rig_obj is not None:
            _m_common.get_props(context).retarget_owner_object = rig_obj
        owner = orientation_meta if destination_mode == "EDIT" else rig_obj
        if owner is not None:
            set_retarget_status(
                owner,
                (
                    f"{self.target} opened: {destination.name} in "
                    f"{destination_mode.title()} Mode."
                ),
            )
        _m_blocks.redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_remove_retarget_rule(bpy.types.Operator):
    bl_idname = "shot_rig.remove_retarget_rule"
    bl_label = "Remove"
    bl_description = _m_common.sidebar_shortcut_description(
        "Remove the selected Retarget Block and its generated constraint",
        "REMOVE",
    )
    bl_options = {"UNDO"}

    index: bpy.props.IntProperty()

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return bool(
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        if not rig_obj or not 0 <= self.index < len(
            rig_obj.shot_rig_retarget_rules
        ):
            return {"CANCELLED"}
        rule = rig_obj.shot_rig_retarget_rules[self.index]
        remove_retarget_constraint(rig_obj, rule)
        rig_obj.shot_rig_retarget_rules.remove(self.index)
        rig_obj.shot_rig_retarget_active_index = min(
            self.index,
            len(rig_obj.shot_rig_retarget_rules) - 1,
        )
        set_retarget_status(rig_obj, "Retarget Block removed.")
        return {"FINISHED"}

class SHOTRIG_OT_move_retarget_rule(bpy.types.Operator):
    bl_idname = "shot_rig.move_retarget_rule"
    bl_label = "Move Retarget Block"
    bl_description = "Move the active Retarget Block up or down within the list."
    bl_options = {"UNDO"}

    direction: bpy.props.EnumProperty(
        items=(("UP", "Up", ""), ("DOWN", "Down", ""))
    )

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return bool(
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        if not rig_obj:
            return {"CANCELLED"}
        index = rig_obj.shot_rig_retarget_active_index
        destination = index - 1 if self.direction == "UP" else index + 1
        if not (
            0 <= index < len(rig_obj.shot_rig_retarget_rules)
            and 0 <= destination < len(rig_obj.shot_rig_retarget_rules)
        ):
            return {"CANCELLED"}
        rig_obj.shot_rig_retarget_rules.move(index, destination)
        rig_obj.shot_rig_retarget_active_index = destination
        return {"FINISHED"}

class SHOTRIG_OT_copy_retarget_rule(bpy.types.Operator):
    bl_idname = "shot_rig.copy_retarget_rule"
    bl_label = "Copy Retarget Block"
    bl_description = _m_common.sidebar_shortcut_description(
        "Copy the selected Retarget Block constraint settings and Bake Channels",
        "COPY",
    )

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return bool(
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        index = rig_obj.shot_rig_retarget_active_index if rig_obj else -1
        if not rig_obj or not 0 <= index < len(
            rig_obj.shot_rig_retarget_rules
        ):
            return {"CANCELLED"}
        rule = rig_obj.shot_rig_retarget_rules[index]
        pose_bone = rig_obj.pose.bones.get(rule.owner_bone)
        constraint = (
            pose_bone.constraints.get(retarget_constraint_name(rule.uid))
            if pose_bone
            else None
        )
        if constraint is None:
            return {"CANCELLED"}
        _m_common.RETARGET_RULE_CLIPBOARD["values"] = (
            serialize_retarget_constraint(constraint)
        )
        _m_common.RETARGET_RULE_CLIPBOARD["bake_channels"] = {
            "bake_location": rule.bake_location,
            "bake_rotation": rule.bake_rotation,
            "bake_scale": rule.bake_scale,
            "bake_properties": rule.bake_properties,
        }
        _m_common.RETARGET_RULE_CLIPBOARD["source_owner"] = rule.owner_bone
        _m_common.RETARGET_RULE_CLIPBOARD["source_target_bone"] = rule.target_bone
        set_retarget_status(rig_obj, "Constraint parameters copied.")
        return {"FINISHED"}

class SHOTRIG_OT_paste_retarget_rule(bpy.types.Operator):
    bl_idname = "shot_rig.paste_retarget_rule"
    bl_label = "Paste Retarget Block"
    bl_description = _m_common.sidebar_shortcut_description(
        (
            "Paste copied constraint settings and Bake Channels into the selected "
            "Retarget Block; mirrored names are adapted automatically"
        ),
        "PASTE_MIRROR",
    )
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return bool(
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
            and _m_common.RETARGET_RULE_CLIPBOARD.get("values")
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        index = rig_obj.shot_rig_retarget_active_index if rig_obj else -1
        values = _m_common.RETARGET_RULE_CLIPBOARD.get("values")
        if (
            not rig_obj
            or not values
            or not 0 <= index < len(rig_obj.shot_rig_retarget_rules)
        ):
            return {"CANCELLED"}
        rule = rig_obj.shot_rig_retarget_rules[index]
        source_owner = str(_m_common.RETARGET_RULE_CLIPBOARD.get("source_owner", ""))
        mirror_paste = bool(
            source_owner
            and _m_common.mirror_side_text(source_owner) != source_owner
            and _m_common.mirror_side_text(source_owner) == rule.owner_bone
        )
        applied_values = {
            "constraint_type": values.get("constraint_type"),
            "properties": dict(values.get("properties", {})),
        }
        target_bone = str(
            _m_common.RETARGET_RULE_CLIPBOARD.get("source_target_bone", "")
        )
        if mirror_paste and target_bone:
            target_bone = _m_common.mirror_side_text(target_bone)
            applied_values["properties"]["subtarget"] = target_bone
        apply_retarget_constraint_values(
            rule,
            applied_values,
            context,
        )
        if target_bone:
            rule.target_bone = target_bone
        for property_name, value in _m_common.RETARGET_RULE_CLIPBOARD.get(
            "bake_channels",
            {},
        ).items():
            if hasattr(rule, property_name):
                setattr(rule, property_name, bool(value))
        set_retarget_status(rig_obj, "Constraint parameters pasted.")
        return {"FINISHED"}

class SHOTRIG_OT_copy_retarget_set(bpy.types.Operator):
    bl_idname = "shot_rig.copy_retarget_set"
    bl_label = "Copy Retarget Blocks"
    bl_description = "Copy all Retarget Blocks with their constraint and bake settings."

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return bool(
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        if not rig_obj:
            return {"CANCELLED"}
        blocks = []
        for rule in rig_obj.shot_rig_retarget_rules:
            pose_bone = rig_obj.pose.bones.get(rule.owner_bone)
            constraint = (
                pose_bone.constraints.get(
                    retarget_constraint_name(rule.uid)
                )
                if pose_bone
                else None
            )
            blocks.append(
                {
                    "rule": serialize_retarget_rule(rule),
                    "constraint": (
                        serialize_retarget_constraint(constraint)
                        if constraint
                        else None
                    ),
                }
            )
        _m_common.RETARGET_RULE_SET_CLIPBOARD["blocks"] = blocks
        _m_common.RETARGET_RULE_SET_CLIPBOARD["source_target"] = (
            rig_obj.shot_rig_retarget_target.name
            if rig_obj.shot_rig_retarget_target
            else ""
        )
        set_retarget_status(
            rig_obj,
            f"Retarget Blocks copied: {len(blocks)}.",
        )
        return {"FINISHED"}

class SHOTRIG_OT_paste_retarget_set(bpy.types.Operator):
    bl_idname = "shot_rig.paste_retarget_set"
    bl_label = "Paste Retarget Blocks"
    bl_description = "Paste the copied Retarget Blocks by matching the destination RIG bone names."
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return bool(
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
            and _m_common.RETARGET_RULE_SET_CLIPBOARD.get("blocks")
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        blocks = _m_common.RETARGET_RULE_SET_CLIPBOARD.get("blocks")
        if not rig_obj or not isinstance(blocks, list) or not blocks:
            return {"CANCELLED"}

        rules = rig_obj.shot_rig_retarget_rules
        active_index = rig_obj.shot_rig_retarget_active_index
        active_owner = (
            rules[active_index].owner_bone
            if 0 <= active_index < len(rules)
            else ""
        )
        existing_owners = {
            rule.owner_bone
            for rule in rules
            if rule.owner_bone
        }
        destinations = []
        skipped = []
        created_count = 0
        updated_count = 0

        for block in blocks:
            if not isinstance(block, dict):
                skipped.append("<invalid block>")
                continue
            values = block.get("rule", block)
            if not isinstance(values, dict):
                skipped.append("<invalid block>")
                continue
            owner_bone = values.get("owner_bone", "")
            if owner_bone not in rig_obj.data.bones:
                skipped.append(owner_bone or "<empty>")
                continue
            if owner_bone not in existing_owners:
                rule = rules.add()
                rule.uid = uuid.uuid4().hex
                rule.owner_bone = owner_bone
                existing_owners.add(owner_bone)
                created_count += 1
            else:
                updated_count += 1
            # Store plain strings and dictionaries only. References returned by
            # CollectionProperty.add() can become invalid when later additions
            # reallocate Blender's internal IDProperty storage.
            destinations.append((owner_bone, block))

        if not destinations:
            message = (
                "No Retarget Blocks were pasted because the destination RIG "
                "has no matching owner bones."
            )
            set_retarget_status(rig_obj, message, True)
            return {"CANCELLED"}

        
        previous_sync_state = _m_common.IS_SYNCING_RETARGET_RULE
        _m_common.IS_SYNCING_RETARGET_RULE = True
        try:
            for owner_bone, block in destinations:
                rule = next(
                    item
                    for item in rules
                    if item.owner_bone == owner_bone
                )
                apply_retarget_values(
                    rule,
                    block.get("rule", block),
                    include_owner=False,
                )
                rule.owner_bone = owner_bone
        finally:
            _m_common.IS_SYNCING_RETARGET_RULE = previous_sync_state

        for owner_bone, block in destinations:
            rule = next(
                item
                for item in rules
                if item.owner_bone == owner_bone
            )
            constraint_values = block.get("constraint")
            apply_retarget_constraint_values(
                rule,
                constraint_values or {
                    "constraint_type": rule.constraint_type,
                    "properties": {},
                },
                None,
                defer_update=True,
            )

        preferred_owner = active_owner or destinations[0][0]
        rig_obj.shot_rig_retarget_active_index = next(
            (
                index
                for index, rule in enumerate(rules)
                if rule.owner_bone == preferred_owner
            ),
            0 if rules else -1,
        )
        message = (
            f"Retarget Blocks pasted: {len(destinations)} "
            f"(updated: {updated_count}; added: {created_count})."
        )
        if skipped:
            message += " Skipped missing RIG bones: " + ", ".join(skipped) + "."
        set_retarget_status(
            rig_obj,
            message,
        )
        return {"FINISHED"}

class SHOTRIG_OT_bake_retarget_animation(bpy.types.Operator):
    bl_idname = "shot_rig.bake_retarget_animation"
    bl_label = "Bake Animation"
    bl_description = "Bake the enabled Retarget Blocks to keyframes over the specified frame range."
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        owner = retarget_context_rig(context)
        return (
            context.mode in {"OBJECT", "POSE"}
            and owner is not None
            and _m_pairing.get_context_armature(context) == owner
        )

    def execute(self, context):
        rig_obj = retarget_context_rig(context)
        if not rig_obj:
            return {"CANCELLED"}
        if context.mode == "OBJECT":
            bpy.ops.object.mode_set(mode="POSE")
            try:
                return bpy.ops.shot_rig.bake_retarget_animation()
            finally:
                if context.object == rig_obj and context.mode == "POSE":
                    bpy.ops.object.mode_set(mode="OBJECT")
        sync_all_retarget_constraints(rig_obj, context)
        only_selected = bool(
            getattr(rig_obj, "shot_rig_retarget_only_selected", False)
        )
        initially_selected = {
            pose_bone.name
            for pose_bone in rig_obj.pose.bones
            if pose_bone.select
        }
        channel_groups = {}
        baked_rules = []
        skipped_without_channels = 0
        for rule in rig_obj.shot_rig_retarget_rules:
            if not rule.enabled or rule.owner_bone not in rig_obj.pose.bones:
                continue
            if only_selected and rule.owner_bone not in initially_selected:
                continue
            channels = frozenset(retarget_rule_bake_channels(rule))
            if not channels:
                skipped_without_channels += 1
                continue
            channel_groups.setdefault(channels, set()).add(rule.owner_bone)
            baked_rules.append(rule)

        if not channel_groups:
            message = (
                "Select at least one enabled Retarget Block bone."
                if only_selected
                else (
                    "Enable at least one bake channel in an enabled "
                    "Retarget Block."
                )
            )
            set_retarget_status(rig_obj, message, True)
            return {"CANCELLED"}

        from .posing import retarget_frame_range
        frame_start, frame_end = retarget_frame_range(context, rig_obj)
        if frame_end < frame_start:
            message = "Bake end frame must not be before start frame."
            set_retarget_status(rig_obj, message, True)
            return {"CANCELLED"}

        selection_states = {
            pose_bone.name: bool(pose_bone.select)
            for pose_bone in rig_obj.pose.bones
        }
        from bpy_extras import anim_utils
        baked_bones = set()
        try:
            target = rig_obj.shot_rig_retarget_target
            export = _m_export_mapping.export_targets(rig_obj, target) if target else None
            for channels, group_bones in channel_groups.items():
                if (export is not None and len(channel_groups) == 1
                        and channels == {"LOCATION", "ROTATION", "SCALE"}
                        and all(r.constraint_type == "COPY_TRANSFORMS" for r in baked_rules
                                if r.owner_bone in group_bones)):
                    _m_export_mapping.bake_export_controls(
                        context, rig_obj, group_bones, range(frame_start, frame_end + 1),
                    )
                    baked_bones.update(group_bones)
                    continue
                # Pose select_all ignores hidden bone collections (including
                # Switch Direction proxies). Use the same visual baker as NLA
                # directly, selecting the exact channels without unhiding bones.
                for bone in rig_obj.pose.bones:
                    bone.select = bone.name in group_bones
                options = anim_utils.BakeOptions(
                    only_selected=True, do_pose=True, do_object=False,
                    do_visual_keying=True, do_constraint_clear=False,
                    do_parents_clear=False, do_clean=False, do_bbone=False,
                    do_location="LOCATION" in channels, do_rotation="ROTATION" in channels,
                    do_scale="SCALE" in channels, do_custom_props="PROPS" in channels,
                )
                action = rig_obj.animation_data.action if rig_obj.animation_data else None
                actions = anim_utils.bake_action_objects(
                    [(rig_obj, action)], frames=range(frame_start, frame_end + 1), bake_options=options,
                )
                if not actions or actions[0] is None:
                    raise RuntimeError("Blender did not finish the bake operation")
                baked_bones.update(group_bones)
        except (RuntimeError, TypeError, ValueError) as error:
            set_retarget_status(rig_obj, f"Bake failed: {error}", True)
            return {"CANCELLED"}
        finally:
            for bone in rig_obj.pose.bones:
                bone.select = selection_states.get(bone.name, False)

        for rule in baked_rules:
            rule.enabled = False
        sync_all_retarget_constraints(rig_obj, context)
        set_retarget_status(
            rig_obj,
            (
                "Retarget animation baked successfully: "
                f"{frame_start} - {frame_end}; "
                f"{len(baked_bones)} bone"
                f"{'' if len(baked_bones) == 1 else 's'}. "
                "Baked Retarget Blocks are disabled and their constraints "
                "remain muted."
                + (
                    f"\nBlocks without channels skipped: "
                    f"{skipped_without_channels}."
                    if skipped_without_channels
                    else ""
                )
            ),
        )
        return {"FINISHED"}

class SHOTRIG_OT_copy_retarget_status(bpy.types.Operator):
    bl_idname = "shot_rig.copy_retarget_status"
    bl_label = "Copy Retarget Info"
    bl_description = "Copy the orientation or retargeting messages from Info to the clipboard."
    bl_options = {"INTERNAL"}

    def execute(self, context):
        meta_obj = _m_orientation.orientation_context_meta(context)
        rig_obj = retarget_context_rig(context)
        owners = []
        if meta_obj is not None:
            owners.append(("Orientation", meta_obj))
        if rig_obj is not None and rig_obj != meta_obj:
            owners.append(("Retarget", rig_obj))
        if not owners:
            return {"CANCELLED"}
        context.window_manager.clipboard = "\n".join(
            f"{_m_localization.interface(label + ':')} "
            f"{_m_common.localized_info_status(owner.shot_rig_retarget_status_message)}"
            for label, owner in owners
            if owner.shot_rig_retarget_status_message
        )
        return {"FINISHED"}

class SHOTRIG_OT_clear_retarget_status(bpy.types.Operator):
    bl_idname = "shot_rig.clear_retarget_status"
    bl_label = "Clear Retarget Info"
    bl_description = "Clear the orientation or retargeting messages shown in Info."
    bl_options = {"INTERNAL"}

    def execute(self, context):
        meta_obj = _m_orientation.orientation_context_meta(context)
        rig_obj = retarget_context_rig(context)
        owners = {
            owner
            for owner in (meta_obj, rig_obj)
            if owner is not None
        }
        if not owners:
            return {"CANCELLED"}
        for owner in owners:
            set_retarget_status(owner, "")
        return {"FINISHED"}


# Runtime dependencies are imported after definitions to break import cycles.
from . import animation as _m_animation
from . import blocks as _m_blocks
from . import export_mapping as _m_export_mapping
from . import orientation as _m_orientation
from . import pairing as _m_pairing
from . import shortcuts as _m_shortcuts
from . import storage as _m_storage
from . import visibility as _m_visibility
from . import weights as _m_weights

from .common import bl_info
