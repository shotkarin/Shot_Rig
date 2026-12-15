# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig orientation."""

import bpy
import math
import re
import uuid
from mathutils import Vector
from . import common as _m_common
from . import localization as _m_localization

def orientation_rule_values(rule):
    return {
        "enabled": bool(rule.enabled),
        "owner_bone": str(rule.owner_bone),
        "target_bone": str(rule.target_bone),
    }

def normalized_orientation_bone_key(name):
    leaf_name = str(name or "").rsplit(":", 1)[-1]
    return re.sub(r"[^a-z0-9]+", "", leaf_name.lower())

def orientation_anatomical_key(name, is_target=False):
    leaf_name = str(name or "").rsplit(":", 1)[-1]
    side = _m_common.bone_name_side(leaf_name)
    base_name, _side_suffix = _m_common.split_side_suffix(leaf_name)
    normalized = re.sub(r"[^a-z0-9]+", "", base_name.lower())
    for prefix, prefix_side in (("left", "L"), ("right", "R")):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix):]
            side = prefix_side
            break

    # HumanGen commonly uses names such as f_index.01.L while Mixamo uses
    # LeftHandIndex1. Reduce both forms to one anatomical finger key so Auto
    # can create Orientation and Retarget Blocks for every phalanx.
    finger_name = normalized
    if finger_name.startswith("hand"):
        finger_name = finger_name[len("hand"):]
    if finger_name.startswith("finger"):
        finger_name = finger_name[len("finger"):]
    if finger_name.startswith("f") and finger_name[1:].startswith(
        ("thumb", "index", "middle", "ring", "pinky", "little")
    ):
        finger_name = finger_name[1:]
    finger_match = re.fullmatch(
        r"(thumb|index|middle|ring|pinky|little)(?:finger)?0*(\d+)",
        finger_name,
    )
    if finger_match:
        finger, segment = finger_match.groups()
        if finger == "little":
            finger = "pinky"
        return f"finger:{finger}:{int(segment)}:{side or '-'}"

    aliases = {
        "upleg": "thigh",
        "leg": "shin",
        "toebase": "toe",
        "arm": "upperarm",
        "forearm": "forearm",
    }
    if is_target:
        aliases.update(
            {
                "hips": "spine",
                "spine": "spine001",
                "spine1": "spine002",
                "spine2": "spine003",
            }
        )
    else:
        aliases.update({"pelvis": "spine"})
    canonical = aliases.get(normalized, normalized)
    return f"{canonical}:{side or '-'}"

def matching_orientation_target_name(
    meta_bone_name,
    target_obj,
    excluded_target_names=None,
):
    if target_obj is None or target_obj.type != "ARMATURE":
        return ""
    excluded = set(excluded_target_names or ())
    if (
        meta_bone_name in target_obj.data.bones
        and meta_bone_name not in excluded
    ):
        return meta_bone_name
    anatomical_key = orientation_anatomical_key(meta_bone_name)
    # HumanGen and Mixamo use the same visible "spine" word for
    # different links of the torso.  Resolve the anatomical sequence
    # before the looser namespace-insensitive name match so that META
    # spine maps to Hips, spine.001 to Spine, and so on.
    prefer_anatomical = anatomical_key.startswith("spine:")
    anatomical_matches = [
        bone.name
        for bone in target_obj.data.bones
        if bone.name not in excluded
        and orientation_anatomical_key(bone.name, is_target=True)
        == anatomical_key
    ]
    if prefer_anatomical and len(anatomical_matches) == 1:
        return anatomical_matches[0]
    key = normalized_orientation_bone_key(meta_bone_name)
    matches = [
        bone.name
        for bone in target_obj.data.bones
        if bone.name not in excluded
        and normalized_orientation_bone_key(bone.name) == key
    ]
    if len(matches) == 1:
        return matches[0]
    return anatomical_matches[0] if len(anatomical_matches) == 1 else ""

def orientation_rule_has_matching_mirror(rule, rules):
    mirrored_owner = _m_common.mirror_side_text(rule.owner_bone)
    if not mirrored_owner or mirrored_owner == rule.owner_bone:
        return False
    mirrored_target = _m_common.mirror_side_text(rule.target_bone)
    return any(
        candidate is not rule
        and candidate.owner_bone == mirrored_owner
        and candidate.target_bone == mirrored_target
        and candidate.enabled == rule.enabled
        for candidate in rules
    )

def orientation_pair_for_context(context):
    active = _m_pairing.get_context_armature(context)
    if active is None or active.type != "ARMATURE":
        return None, None
    props = _m_common.get_props(context)
    paired_meta = props.meta_object
    if (
        _m_pairing.object_is_scene_linked(paired_meta, context.scene)
        and (
            active == paired_meta
            or paired_meta.shot_rig_orientation_target == active
        )
    ):
        return paired_meta, paired_meta.shot_rig_orientation_target
    if active.shot_rig_orientation_target is not None:
        return active, active.shot_rig_orientation_target
    # Unlinked META recovery copies retain their old target pointers. They
    # must not take over Shot_Retarget and hide the active RIG's bake panel.
    for candidate in context.scene.objects:
        if (
            candidate.type == "ARMATURE"
            and candidate.shot_rig_orientation_target == active
        ):
            return candidate, active
    return None, None

def orientation_context_meta(context):
    meta_obj, target_obj = orientation_pair_for_context(context)
    if meta_obj is None:
        return None
    active = _m_pairing.get_context_armature(context)
    if active == meta_obj:
        return meta_obj
    # TARGET Object Mode is the combined overview. TARGET Edit Mode belongs
    # to the META orientation workspace, while TARGET Pose Mode belongs to
    # animation Retarget Blocks on the generated RIG.
    if context.mode in {"OBJECT", "EDIT_ARMATURE"} and active == target_obj:
        return meta_obj
    return None

def selected_orientation_bone_names(context, meta_obj):
    names = []
    if context.object == meta_obj and context.mode == "EDIT_ARMATURE":
        names = [bone.name for bone in meta_obj.data.edit_bones if bone.select]
        active = meta_obj.data.edit_bones.active
    elif context.object == meta_obj and context.mode == "POSE":
        names = [bone.name for bone in context.selected_pose_bones or ()]
        active = context.active_pose_bone
    else:
        names = [bone.name for bone in meta_obj.data.bones if bone.select]
        active = meta_obj.data.bones.active
    if active and active.name not in names:
        names.append(active.name)
    return names

class SHOTRIG_UL_orientation_rules(bpy.types.UIList):
    def filter_items(self, context, data, propname):
        return _m_retarget.filter_mapping_rules(self, data, "ORIENTATION")

    def draw_item(
        self,
        context,
        layout,
        data,
        item,
        _icon,
        _active_data,
        _active_property,
        _index,
    ):
        layout.context_pointer_set("shot_rig_orientation_block_row", item)
        row = layout.row(align=True)
        _m_retarget.draw_mapping_checkbox(row, data, "ORIENTATION", item, _index)
        row = row.row(align=True)
        row.active = item.enabled
        _m_shortcuts.draw_inline_rename_field(row, context, item, "mapping_label", icon="FONT_DATA")
        row.label(text=item.owner_bone or "<missing META bone>", icon="BONE_DATA")
        row.label(text=item.target_bone or "<missing TARGET bone>")
        if orientation_rule_has_matching_mirror(
            item,
            data.shot_rig_orientation_rules,
        ):
            row.label(text="", icon="MOD_MIRROR")

class SHOTRIG_OT_add_orientation_rule(bpy.types.Operator):
    bl_idname = "shot_rig.add_orientation_rule"
    bl_label = "Add Orientation Block"
    bl_description = _m_common.sidebar_shortcut_description(
        "Add an Orientation Block for each selected META bone",
        "ADD",
    )
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(
            context.mode in {"OBJECT", "EDIT_ARMATURE"}
            and orientation_context_meta(context) is not None
        )

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        names = selected_orientation_bone_names(context, meta_obj)
        if not names:
            _m_retarget.set_retarget_status(meta_obj, "Select one or more META bones.", True)
            return {"CANCELLED"}
        existing = {
            rule.owner_bone
            for rule in meta_obj.shot_rig_orientation_rules
        }
        target_obj = meta_obj.shot_rig_orientation_target
        last_owner = ""
        added = 0
        for bone_name in names:
            if bone_name in existing:
                last_owner = bone_name
                continue
            rule = meta_obj.shot_rig_orientation_rules.add()
            rule.uid = uuid.uuid4().hex
            rule.owner_bone = bone_name
            rule.target_bone = matching_orientation_target_name(
                bone_name,
                target_obj,
            )
            existing.add(bone_name)
            last_owner = bone_name
            added += 1
        meta_obj.shot_rig_orientation_active_index = next(
            (
                index
                for index, rule in enumerate(meta_obj.shot_rig_orientation_rules)
                if rule.owner_bone == last_owner
            ),
            -1,
        )
        _m_retarget.set_retarget_status(
            meta_obj,
            f"Orientation Blocks added: {added}.",
        )
        return {"FINISHED"}

class SHOTRIG_OT_auto_orientation_rules(bpy.types.Operator):
    bl_idname = "shot_rig.auto_orientation_rules"
    bl_label = "Auto Orientation Blocks"
    bl_description = "Match META and TARGET bones by exact or normalized names"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(
            context.mode in {"OBJECT", "EDIT_ARMATURE"}
            and orientation_context_meta(context) is not None
        )

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        target_obj = (
            meta_obj.shot_rig_orientation_target
            if meta_obj
            else None
        )
        if target_obj is None:
            _m_retarget.set_retarget_status(meta_obj, "Choose TARGET first.", True)
            return {"CANCELLED"}
        existing = {
            rule.owner_bone
            for rule in meta_obj.shot_rig_orientation_rules
        }
        used_targets = {
            rule.target_bone
            for rule in meta_obj.shot_rig_orientation_rules
            if rule.target_bone
        }
        matches = []
        unmatched = 0
        kept = 0
        for bone in meta_obj.data.bones:
            if bone.name in existing:
                kept += 1
                continue
            target_name = matching_orientation_target_name(
                bone.name,
                target_obj,
                excluded_target_names=used_targets,
            )
            if target_name:
                matches.append((bone.name, target_name))
                used_targets.add(target_name)
            else:
                unmatched += 1
        created = 0
        for owner_name, target_name in matches:
            rule = meta_obj.shot_rig_orientation_rules.add()
            rule.uid = uuid.uuid4().hex
            rule.owner_bone = owner_name
            rule.target_bone = target_name
            existing.add(owner_name)
            created += 1
        if matches:
            meta_obj.shot_rig_orientation_active_index = next(
                (
                    index
                    for index, rule in enumerate(meta_obj.shot_rig_orientation_rules)
                    if rule.owner_bone == matches[-1][0]
                ),
                -1,
            )
        message = (
            f"Automatic Orientation Blocks added: {created}. "
            f"Existing: {kept}. Unmatched META bones: {unmatched}."
        )
        _m_retarget.set_retarget_status(meta_obj, message, not bool(matches))
        return {"FINISHED"} if matches else {"CANCELLED"}

class SHOTRIG_OT_remove_orientation_rule(bpy.types.Operator):
    bl_idname = "shot_rig.remove_orientation_rule"
    bl_label = "Remove"
    bl_description = _m_common.sidebar_shortcut_description(
        "Remove the selected Orientation Block",
        "REMOVE",
    )
    bl_options = {"UNDO"}

    index: bpy.props.IntProperty()

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_ARMATURE"}

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        if meta_obj is None or not 0 <= self.index < len(
            meta_obj.shot_rig_orientation_rules
        ):
            return {"CANCELLED"}
        meta_obj.shot_rig_orientation_rules.remove(self.index)
        meta_obj.shot_rig_orientation_active_index = min(
            self.index,
            len(meta_obj.shot_rig_orientation_rules) - 1,
        )
        _m_retarget.set_retarget_status(meta_obj, "Orientation Block removed.")
        return {"FINISHED"}

class SHOTRIG_OT_move_orientation_rule(bpy.types.Operator):
    bl_idname = "shot_rig.move_orientation_rule"
    bl_label = "Move Orientation Block"
    bl_description = "Move the active Orientation Block up or down within the list."
    bl_options = {"UNDO"}

    direction: bpy.props.EnumProperty(
        items=(("UP", "Up", ""), ("DOWN", "Down", ""))
    )

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_ARMATURE"}

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        if meta_obj is None:
            return {"CANCELLED"}
        index = meta_obj.shot_rig_orientation_active_index
        destination = index + (-1 if self.direction == "UP" else 1)
        if not (
            0 <= index < len(meta_obj.shot_rig_orientation_rules)
            and 0 <= destination < len(meta_obj.shot_rig_orientation_rules)
        ):
            return {"CANCELLED"}
        meta_obj.shot_rig_orientation_rules.move(index, destination)
        meta_obj.shot_rig_orientation_active_index = destination
        return {"FINISHED"}

class SHOTRIG_OT_copy_orientation_rule(bpy.types.Operator):
    bl_idname = "shot_rig.copy_orientation_rule"
    bl_label = "Copy Orientation Block"
    bl_description = _m_common.sidebar_shortcut_description(
        "Copy the selected Orientation Block",
        "COPY",
    )

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_ARMATURE"}

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        index = meta_obj.shot_rig_orientation_active_index if meta_obj else -1
        if not 0 <= index < len(meta_obj.shot_rig_orientation_rules):
            return {"CANCELLED"}
        rule = meta_obj.shot_rig_orientation_rules[index]
        _m_common.ORIENTATION_RULE_CLIPBOARD["values"] = orientation_rule_values(rule)
        _m_common.ORIENTATION_RULE_CLIPBOARD["source_bone"] = rule.owner_bone
        _m_retarget.set_retarget_status(meta_obj, f"Orientation Block copied: {rule.owner_bone}.")
        return {"FINISHED"}

class SHOTRIG_OT_paste_orientation_rule(bpy.types.Operator):
    bl_idname = "shot_rig.paste_orientation_rule"
    bl_label = "Paste Orientation Block"
    bl_description = _m_common.sidebar_shortcut_description(
        (
            "Paste the copied TARGET bone into the selected Orientation Block; "
            "mirrored names are adapted automatically"
        ),
        "PASTE_MIRROR",
    )
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_ARMATURE"}

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        index = meta_obj.shot_rig_orientation_active_index if meta_obj else -1
        values = _m_common.ORIENTATION_RULE_CLIPBOARD.get("values")
        if not isinstance(values, dict) or not 0 <= index < len(
            meta_obj.shot_rig_orientation_rules
        ):
            return {"CANCELLED"}
        rule = meta_obj.shot_rig_orientation_rules[index]
        target_name = str(values.get("target_bone", ""))
        source_name = _m_common.ORIENTATION_RULE_CLIPBOARD.get("source_bone", "")
        if rule.owner_bone == _m_common.mirror_side_text(source_name):
            target_name = _m_common.mirror_side_text(target_name)
        rule.enabled = bool(values.get("enabled", True))
        rule.target_bone = target_name
        _m_retarget.set_retarget_status(meta_obj, f"Orientation Block updated: {rule.owner_bone}.")
        return {"FINISHED"}

class SHOTRIG_OT_copy_orientation_set(bpy.types.Operator):
    bl_idname = "shot_rig.copy_orientation_set"
    bl_label = "Copy Orientation Blocks"
    bl_description = "Copy all Orientation Blocks for reuse on another META armature."

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_ARMATURE"}

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        if meta_obj is None:
            return {"CANCELLED"}
        _m_common.ORIENTATION_RULE_SET_CLIPBOARD["blocks"] = [
            orientation_rule_values(rule)
            for rule in meta_obj.shot_rig_orientation_rules
        ]
        _m_retarget.set_retarget_status(
            meta_obj,
            f"Orientation Blocks copied: {len(meta_obj.shot_rig_orientation_rules)}.",
        )
        return {"FINISHED"}

class SHOTRIG_OT_paste_orientation_set(bpy.types.Operator):
    bl_idname = "shot_rig.paste_orientation_set"
    bl_label = "Paste Orientation Blocks"
    bl_description = "Paste the copied Orientation Blocks by matching META bone names."
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(
            context.mode in {"OBJECT", "EDIT_ARMATURE"}
            and _m_common.ORIENTATION_RULE_SET_CLIPBOARD.get("blocks")
        )

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        if meta_obj is None:
            active = _m_pairing.get_context_armature(context)
            if (
                active is not None
                and active.type == "ARMATURE"
                and context.mode in {"OBJECT", "EDIT_ARMATURE"}
            ):
                meta_obj = active
        blocks = _m_common.ORIENTATION_RULE_SET_CLIPBOARD.get("blocks")
        if meta_obj is None or not isinstance(blocks, list) or not blocks:
            return {"CANCELLED"}
        existing = {
            rule.owner_bone
            for rule in meta_obj.shot_rig_orientation_rules
        }
        destinations = []
        skipped = []
        for values in blocks:
            if not isinstance(values, dict):
                continue
            owner_name = str(values.get("owner_bone", ""))
            if owner_name not in meta_obj.data.bones:
                skipped.append(owner_name or "<empty>")
                continue
            if owner_name not in existing:
                rule = meta_obj.shot_rig_orientation_rules.add()
                rule.uid = uuid.uuid4().hex
                rule.owner_bone = owner_name
                existing.add(owner_name)
            destinations.append((owner_name, values))
        for owner_name, values in destinations:
            rule = next(
                item
                for item in meta_obj.shot_rig_orientation_rules
                if item.owner_bone == owner_name
            )
            rule.enabled = bool(values.get("enabled", True))
            rule.target_bone = str(values.get("target_bone", ""))
        if destinations:
            preferred = destinations[0][0]
            meta_obj.shot_rig_orientation_active_index = next(
                index
                for index, rule in enumerate(meta_obj.shot_rig_orientation_rules)
                if rule.owner_bone == preferred
            )
        message = f"Orientation Blocks pasted: {len(destinations)}."
        if skipped:
            message += " Missing META bones: " + ", ".join(skipped) + "."
        _m_retarget.set_retarget_status(meta_obj, message, not bool(destinations))
        return {"FINISHED"} if destinations else {"CANCELLED"}

class SHOTRIG_OT_normalize_meta_orientation(bpy.types.Operator):
    bl_idname = "shot_rig.normalize_meta_orientation"
    bl_label = "Normalize Orientation"
    bl_description = "Match META bone roll to TARGET rest orientation"
    bl_options = {"UNDO"}

    def execute(self, context):
        meta_obj = orientation_context_meta(context)
        target_obj = (
            meta_obj.shot_rig_orientation_target
            if meta_obj
            else None
        )
        if meta_obj is None or target_obj is None or target_obj == meta_obj:
            _m_retarget.set_retarget_status(meta_obj, "Choose a different Armature as TARGET.", True)
            return {"CANCELLED"}
        original_mode = meta_obj.mode
        changed = 0
        skipped = []
        try:
            if context.object != meta_obj:
                if context.mode != "OBJECT" and bpy.ops.object.mode_set.poll():
                    bpy.ops.object.mode_set(mode="OBJECT")
                _m_visibility.select_active(context, meta_obj)
            if meta_obj.mode != "EDIT":
                bpy.ops.object.mode_set(mode="EDIT")
            target_to_meta = (
                meta_obj.matrix_world.inverted_safe().to_3x3()
                @ target_obj.matrix_world.to_3x3()
            )
            for rule in meta_obj.shot_rig_orientation_rules:
                if not rule.enabled:
                    continue
                edit_bone = meta_obj.data.edit_bones.get(rule.owner_bone)
                target_bone = target_obj.data.bones.get(rule.target_bone)
                if edit_bone is None or target_bone is None:
                    skipped.append(rule.owner_bone or "<empty>")
                    continue
                direction = edit_bone.tail - edit_bone.head
                if direction.length_squared < 1e-12:
                    skipped.append(rule.owner_bone)
                    continue
                direction.normalize()
                target_basis = target_bone.matrix_local.to_3x3()
                target_z = target_to_meta @ (target_basis @ Vector((0.0, 0.0, 1.0)))
                target_z -= direction * target_z.dot(direction)
                if target_z.length_squared < 1e-12:
                    target_x = target_to_meta @ (
                        target_basis @ Vector((1.0, 0.0, 0.0))
                    )
                    target_x -= direction * target_x.dot(direction)
                    if target_x.length_squared < 1e-12:
                        skipped.append(rule.owner_bone)
                        continue
                    target_z = target_x.normalized().cross(direction)
                before = edit_bone.roll
                edit_bone.align_roll(target_z.normalized())
                if abs(math.atan2(
                    math.sin(edit_bone.roll - before),
                    math.cos(edit_bone.roll - before),
                )) > 1e-7:
                    changed += 1
        finally:
            if original_mode == "POSE":
                bpy.ops.object.mode_set(mode="POSE")
            elif original_mode == "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
        message = f"META bone orientations normalized: {changed}."
        if skipped:
            message += " Skipped: " + ", ".join(skipped) + "."
        _m_retarget.set_retarget_status(meta_obj, message, bool(skipped))
        return {"FINISHED"}


# Runtime dependencies are imported after definitions to break import cycles.
from . import pairing as _m_pairing
from . import retarget as _m_retarget
from . import shortcuts as _m_shortcuts
from . import visibility as _m_visibility

from .common import bl_info
