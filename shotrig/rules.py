# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig rules."""

import math
import re

def switch_parent_control_bone_name(meta_obj, rule, rig_obj=None):
    source_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
    if not source_name:
        return ""
    if getattr(rule, "target", False):
        if rig_obj:
            for prefix in _m_common.SIMPLE_CONTROL_PREFIXES:
                name = _m_common.generated_bone_name(prefix, source_name)
                if name in rig_obj.pose.bones:
                    return name
        return _m_common.generated_bone_name(_m_common.CTRL_PREFIX, source_name)
    if getattr(rule, "fk", False):
        return _m_common.generated_bone_name(_m_common.FK_PREFIX, source_name)
    return ""

def update_switch_parent_option(self, context):
    props = getattr(getattr(context, "scene", None), "shot_rig_props", None)
    meta_obj = props.meta_object if props else None
    bone = _m_shapes.find_bone_by_name(meta_obj, self.bone_name)
    self.bone_uid = (
        _m_shapes.ensure_unique_bone_uid(meta_obj, bone)
        if meta_obj and bone
        else ""
    )

def update_switch_parent_primary(self, context):
    props = getattr(getattr(context, "scene", None), "shot_rig_props", None)
    meta_obj = props.meta_object if props else None
    bone = _m_shapes.find_bone_by_name(meta_obj, self.switch_parent_primary_name)
    self.switch_parent_primary_uid = (
        _m_shapes.ensure_unique_bone_uid(meta_obj, bone)
        if meta_obj and bone
        else ""
    )

def update_snap_reference(rule, context, field):
    props = getattr(getattr(context, "scene", None), "shot_rig_props", None)
    meta = props.meta_object if props else None
    bone = _m_shapes.find_bone_by_name(meta, getattr(rule, field)) if meta else None
    setattr(rule, field + "_uid", _m_shapes.ensure_unique_bone_uid(meta, bone) if bone else "")


def update_pole_uid(self, context):
    if self.ik_pole_bone == "__NONE__":
        self.ik_pole_uid = ""
        self.ik_pole_reference = ""
        return
    meta_obj = _m_common.get_props(context).meta_object
    bone = _m_shapes.find_bone_by_name(meta_obj, self.ik_pole_bone)
    if meta_obj and bone:
        self.ik_pole_uid = _m_shapes.ensure_unique_bone_uid(meta_obj, bone)
        self.ik_pole_reference = bone.name
    else:
        self.ik_pole_uid = ""
        self.ik_pole_reference = ""

def resolved_rule_pole_bone_name(meta_obj, rule):
    if not rule or not meta_obj or meta_obj.type != "ARMATURE":
        return "__NONE__"
    referenced_bone = _m_shapes.find_bone_by_name(meta_obj, rule.ik_pole_reference)
    if referenced_bone:
        return referenced_bone.name
    pole_bone = _m_shapes.find_bone_by_uid(meta_obj, rule.ik_pole_uid)
    if pole_bone:
        return pole_bone.name
    return rule.ik_pole_bone or "__NONE__"

def sync_pole_target_search_items(props, meta_obj):
    target_names = tuple(
        sorted(
            {
                _m_shapes.resolved_rule_bone_name(meta_obj, rule)
                for rule in props.bone_rules
                if rule.target and rule.enabled
            }
        )
    )
    current_names = tuple(item.name for item in props.pole_target_search_items)
    if current_names == target_names:
        return False

    props.pole_target_search_items.clear()
    for bone_name in target_names:
        item = props.pole_target_search_items.add()
        item.name = bone_name
    return True

def set_meta_bone_rule_color(meta_obj, rule):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return
    bone_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
    bone = _m_shapes.find_bone_by_name(meta_obj, bone_name)
    if bone is None:
        return
    palette = "THEME03" if rule.deform else "THEME07"
    if bone.color.palette != palette:
        bone.color.palette = palette

def update_meta_bone_color(rule, context):
    if context is None:
        return
    props = getattr(context.scene, "shot_rig_props", None)
    meta_obj = props.meta_object if props else None
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return
    for bone in _m_shapes.meta_bone_collection(meta_obj):
        bone.color.palette = "DEFAULT"
    for bone_rule in props.bone_rules:
        set_meta_bone_rule_color(meta_obj, bone_rule)

def reset_meta_bone_color(meta_obj, bone_name):
    if meta_obj and meta_obj.type == "ARMATURE":
        bone = _m_shapes.find_bone_by_name(meta_obj, bone_name)
        if bone:
            bone.color.palette = "DEFAULT"

def update_deform(self, context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.deform:
            if self.deform_state_valid:
                self.bbone_segments = max(
                    1,
                self.deform_bbone_segments_state,
                )
                self.subdivide = max(0, self.deform_subdivide_state)
                self.bb_handles = self.deform_bb_handles_state
                self.deform_state_valid = False
        else:
            self.deform_bbone_segments_state = self.bbone_segments
            self.deform_subdivide_state = self.subdivide
            self.deform_bb_handles_state = self.bb_handles
            self.deform_state_valid = True
            self.bbone_segments = 1
            self.subdivide = 0
            self.bb_handles = False
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False
    update_meta_bone_color(self, context)

def update_target(self, context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.target:
            self.target_fk_state = self.fk
            self.target_ik_state = self.ik
            self.target_spline_state = self.spline_ik
            self.target_state_valid = True
            self.fk = False
            self.ik = False
            self.spline_ik = False
        else:
            if self.target_state_valid:
                self.fk = self.target_fk_state
                self.ik = self.target_ik_state
                self.spline_ik = self.target_spline_state
                self.target_state_valid = False
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False
    update_meta_bone_color(self, context)
    props = _m_common.get_props(context)
    if props.meta_object and props.meta_object.type == "ARMATURE":
        sync_pole_target_search_items(props, props.meta_object)

def update_target_connector(self, context):
    update_meta_bone_color(self, context)

def update_relations(self, _context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.relations:
            if not (
                self.hide_parent
                or self.hide_children
                or self.switch_parent
                or self.remove_parent
            ):
                self.switch_parent = True
        else:
            self.hide_generated = False
            self.hide_parent = False
            self.hide_children = False
            self.switch_parent = False
            self.remove_parent = False
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def ensure_relation_mode_selected(rule, fallback):
    if not rule.relations:
        return
    if any(
        bool(getattr(rule, identifier, False))
        for identifier in (
            "hide_parent",
            "hide_children",
            "switch_parent",
            "remove_parent",
        )
    ):
        return
    setattr(rule, fallback, True)
    rule.hide_generated = fallback in {"hide_parent", "hide_children"}

def update_hide_generated(self, _context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES or not self.hide_generated:
        return
    if self.hide_parent or self.hide_children:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        self.relations = True
        self.hide_parent = True
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def update_hide_parent(self, _context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.hide_parent:
            self.relations = True
            self.hide_generated = True
            self.hide_children = False
            self.switch_parent = False
            self.remove_parent = False
        else:
            self.hide_generated = bool(self.hide_children)
            ensure_relation_mode_selected(self, "hide_parent")
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def update_hide_children(self, _context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.hide_children:
            self.relations = True
            self.hide_generated = True
            self.hide_parent = False
            self.switch_parent = False
            self.remove_parent = False
        else:
            self.hide_generated = bool(self.hide_parent)
            ensure_relation_mode_selected(self, "hide_children")
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def update_switch_parent(self, _context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.switch_parent:
            self.relations = True
            self.hide_generated = False
            self.hide_parent = False
            self.hide_children = False
            self.remove_parent = False
        else:
            ensure_relation_mode_selected(self, "switch_parent")
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def update_remove_parent(self, _context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.remove_parent:
            self.relations = True
            self.hide_generated = False
            self.hide_parent = False
            self.hide_children = False
            self.switch_parent = False
        else:
            ensure_relation_mode_selected(self, "remove_parent")
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def update_bbone_segments(self, _context):
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES or self.deform:
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        self.bbone_segments = 1
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def update_subdivide(self, _context):
    
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    if not self.deform and self.subdivide != 0:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
        try:
            self.subdivide = 0
        finally:
            _m_common.IS_UPDATING_RULE_DEPENDENCIES = False
    if not self.deform:
        if self.bbone_segments != 1:
            _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
            try:
                self.bbone_segments = 1
            finally:
                _m_common.IS_UPDATING_RULE_DEPENDENCIES = False
        return
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        if self.subdivide > 0:
            if not self.subdivide_weights_threshold_active:
                self.subdivide_weights = True
            self.subdivide_weights_threshold_active = True
        else:
            self.subdivide_weights_threshold_active = False
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = False

def rule_has_enabled_animation_system(rule):
    return bool(
        getattr(rule, "fk", False)
        or getattr(rule, "ik", False)
        or getattr(rule, "spline_ik", False)
    )

def normalize_target_system_exclusion(rule):
    """Repair legacy rules where Target and a control system coexist."""
    if not rule_has_enabled_animation_system(rule):
        return False
    changed = bool(
        getattr(rule, "target", False)
        or getattr(rule, "target_state_valid", False)
    )
    if not changed:
        return False

    
    previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        rule.target = False
        rule.target_state_valid = False
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state
    return True

def retired_parent_mode_only(values):
    return bool(values.get("change_parent")) and not any(
        values.get(key) for key in ("hide_generated", "hide_parent", "hide_children", "switch_parent", "remove_parent")
    )

def discard_retired_parent_mode(values):
    """Drop the 0.54.53 mode without activating the default Switch Parent."""
    keys = set(values.keys()).intersection(("change_parent", "change_parent_name", "change_parent_uid"))
    if not keys:
        return False
    if retired_parent_mode_only(values):
        values["relations"] = False
    for key in keys:
        del values[key]
    return True

def normalize_relations(rule):
    """Migrate legacy relation flags and repair exclusive choices."""
    
    previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    changed = False
    try:
        if hasattr(rule, "keys"):
            changed = discard_retired_parent_mode(rule)
        legacy_hide = bool(getattr(rule, "hide_generated", False))
        has_relation_mode = bool(
            legacy_hide
            or getattr(rule, "hide_parent", False)
            or getattr(rule, "hide_children", False)
            or getattr(rule, "switch_parent", False)
            or getattr(rule, "remove_parent", False)
        )
        if has_relation_mode and not getattr(rule, "relations", False):
            rule.relations = True
            changed = True
        if not getattr(rule, "relations", False):
            desired_mode = (False, False, False, False, False)
        elif getattr(rule, "switch_parent", False):
            desired_mode = (False, False, True, False, False)
        elif getattr(rule, "remove_parent", False):
            desired_mode = (False, False, False, True, False)
        elif getattr(rule, "hide_parent", False):
            desired_mode = (True, False, False, False, True)
        elif getattr(rule, "hide_children", False):
            desired_mode = (False, True, False, False, True)
        elif legacy_hide:
            desired_mode = (True, False, False, False, True)
        else:
            desired_mode = (False, False, True, False, False)

        for identifier, value in zip(
            (
                "hide_parent",
                "hide_children",
                "switch_parent",
                "remove_parent",
                "hide_generated",
            ),
            desired_mode,
        ):
            if bool(getattr(rule, identifier, False)) == value:
                continue
            setattr(rule, identifier, value)
            changed = True
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state
    return changed

def update_animation_system(self, context):
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    normalize_target_system_exclusion(self)
    update_meta_bone_color(self, context)
    props = _m_common.get_props(context)
    if props.meta_object and props.meta_object.type == "ARMATURE":
        sync_pole_target_search_items(props, props.meta_object)

def update_fk(self, context):
    update_animation_system(self, context)

def update_ik(self, context):
    update_animation_system(self, context)

def update_spline_ik(self, context):
    update_animation_system(self, context)

KEEP_RIG_OPTIONS = ("constraints", "shapes", "relations", "weights")
LEGACY_KEEP_RIG_FIELDS = ("preserve_generated_constraints", "preserve_generated_shapes")


def legacy_keep_rig_options(values):
    constraints, shapes = (bool(values.get(field, False)) for field in LEGACY_KEEP_RIG_FIELDS)
    if not (constraints or shapes):
        return False, dict(zip(KEEP_RIG_OPTIONS, (True, True, True, False)))
    # Bone Settings also owned the IK target parent before the split.
    return True, dict(zip(KEEP_RIG_OPTIONS, (constraints, shapes, shapes, False)))


def migrate_keep_rig_payload(values):
    if not any(field in values for field in LEGACY_KEEP_RIG_FIELDS):
        if "keep_rig_overrides" in values:
            values.setdefault("keep_rig_weights", False)
        return
    enabled, options = legacy_keep_rig_options(values)
    values.setdefault("keep_rig_overrides", enabled)
    for option, value in options.items():
        values.setdefault("keep_rig_" + option, value)
    for field in LEGACY_KEEP_RIG_FIELDS:
        values.pop(field, None)


def keep_rig_master_value(rule):
    enabled = rule.get("keep_rig_overrides")
    return bool(enabled) if enabled is not None else any(rule.get(field) for field in LEGACY_KEEP_RIG_FIELDS)


def set_keep_rig_master_value(rule, enabled):
    # Distinguish a newly configured block from saved raw RNA data that
    # predates the new Weights default and has no explicit Weights value.
    if "keep_rig_weights" not in rule:
        rule["keep_rig_weights"] = keep_rig_option_value(rule, "weights")
    rule["keep_rig_overrides"] = bool(enabled)


def keep_rig_option_value(rule, option):
    value = rule.get("keep_rig_" + option)
    if value is not None:
        return bool(value)
    if option == "weights":
        return "keep_rig_overrides" not in rule and not any(field in rule for field in LEGACY_KEEP_RIG_FIELDS)
    return legacy_keep_rig_options(rule)[1][option]


def keeps_rig_override(rule, option):
    if option == "relations" and rule and rule.snap_migrated:
        return False
    return bool(rule and rule.keep_rig_overrides and getattr(rule, "keep_rig_" + option))


def set_legacy_keep_rig_override(rule, option, enabled):
    # Old scripts can still set the two effective flags independently.
    if not rule.keep_rig_overrides and not enabled:
        return
    latent_weights = rule.keep_rig_weights
    options = {name: keeps_rig_override(rule, name) for name in KEEP_RIG_OPTIONS}
    options[option] = enabled
    if option == "shapes":
        options["relations"] = enabled
    rule.keep_rig_overrides = any(options.values())
    for name in KEEP_RIG_OPTIONS:
        value = options[name] if rule.keep_rig_overrides else (latent_weights if name == "weights" else True)
        setattr(rule, "keep_rig_" + name, value)

def update_generated_ui_setting(self, context):
    if (
        _m_common.IS_UPDATING_RULE_DEPENDENCIES
        or _m_common.IS_SWITCHING_RIG_CONTEXT
        or context is None
    ):
        return
    props = getattr(getattr(context, "scene", None), "shot_rig_props", None)
    if props is None:
        return
    meta_obj = props.meta_object
    rig_obj = _m_pairing.current_pose_rig(context, props)
    if rig_obj is not None and rig_obj.type == "ARMATURE":
        _m_storage.save_runtime_rules_to_rig(
            rig_obj,
            props.bone_rules,
            meta_obj,
        )
    if meta_obj is not None and meta_obj.type == "ARMATURE":
        _m_storage.save_bone_rules_to_meta(
            props,
            meta_obj,
            force=True,
        )
    _m_blocks.redraw_view3d_areas(context)

def update_collection_group(self, context):
    collection_name = str(
        getattr(self, "collection_group", "") or ""
    ).strip()
    if collection_name and not str(
        getattr(self, "generated_ui_group_name", "") or ""
    ).strip():
        self.generated_ui_group_name = collection_name
    update_generated_ui_setting(self, context)

def sync_rule_references(meta_obj, rules):
    _m_blocks.migrate_collection_blocks(meta_obj, rules)
    _m_shapes.sync_rule_bone_names(meta_obj, rules)
    for rule in rules:
        normalize_target_system_exclusion(rule)
        normalize_relations(rule)
    enabled_target_names = {
        _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        for rule in rules
        if rule.enabled and rule.target
    }
    for bone in _m_shapes.meta_bone_collection(meta_obj):
        bone.color.palette = "DEFAULT"
    for rule in rules:
        if getattr(rule, "spline_ik", False):
            try:
                if rule.spl_shape_color in {"", "DEFAULT", "THEME05"}:
                    rule.spl_shape_color = "THEME02"
                if max(abs(value) for value in rule.spl_shape_rotation) < 0.000001:
                    rule.spl_shape_rotation = (math.pi / 2.0, 0.0, 0.0)
                if abs(rule.spl_shape_uniform_scale - 1.0) > 0.000001:
                    rule.spl_shape_uniform_scale = 1.0
            except (AttributeError, TypeError, ValueError):
                pass
        if rule.ik_pole_bone == "__NONE__":
            rule.ik_pole_bone = ""
        if rule.target_hide and not rule.target_connector:
            rule.target_connector = True
            rule.target_hide = False
        set_meta_bone_rule_color(meta_obj, rule)
        referenced_bone = _m_shapes.find_bone_by_name(
            meta_obj,
            rule.ik_pole_reference,
        )
        if referenced_bone and referenced_bone.name in enabled_target_names:
            rule.ik_pole_uid = _m_shapes.ensure_unique_bone_uid(
                meta_obj,
                referenced_bone,
            )
            rule.ik_pole_bone = referenced_bone.name
            continue
        pole_bone = _m_shapes.find_bone_by_uid(meta_obj, rule.ik_pole_uid)
        if pole_bone:
            if pole_bone.name in enabled_target_names:
                rule.ik_pole_reference = pole_bone.name
                rule.ik_pole_bone = pole_bone.name
            continue
        named_pole_bone = _m_shapes.find_bone_by_name(meta_obj, rule.ik_pole_bone)
        if named_pole_bone and named_pole_bone.name in enabled_target_names:
            named_uid = _m_shapes.ensure_unique_bone_uid(meta_obj, named_pole_bone)
            if rule.ik_pole_uid != named_uid:
                rule.ik_pole_uid = named_uid
            rule.ik_pole_reference = named_pole_bone.name
            continue
    for rule in rules:
        repair_invalid_rule_pole(meta_obj, rule, rules)

def repair_invalid_rule_pole(meta_obj, rule, rules):
    if not rule.enabled or not rule.ik:
        return False
    chain_names = _m_visibility.rule_ik_chain_names(meta_obj, rule, rules)
    pole_name = resolved_rule_pole_bone_name(meta_obj, rule)
    if (
        pole_name in {"", "__NONE__"}
        or not _m_rig_model.bone_is_descendant_of_any(
            meta_obj,
            pole_name,
            set(chain_names),
        )
    ):
        return False

    root_side = _m_common.bone_name_side(rule.bone_name)
    candidates = []
    for candidate_rule in rules:
        if not candidate_rule.enabled or not candidate_rule.target:
            continue
        candidate_name = _m_shapes.resolved_rule_bone_name(
            meta_obj,
            candidate_rule,
        )
        candidate_bone = meta_obj.data.bones.get(candidate_name)
        if (
            not candidate_bone
            or _m_rig_model.bone_is_descendant_of_any(
                meta_obj,
                candidate_name,
                set(chain_names),
            )
        ):
            continue
        candidate_side = _m_common.bone_name_side(candidate_name)
        if root_side and candidate_side and candidate_side != root_side:
            continue
        candidates.append(candidate_bone)

    if not candidates:
        return False

    first_chain_bone = meta_obj.data.bones.get(chain_names[0])
    bend_point = (
        first_chain_bone.tail_local
        if first_chain_bone
        else meta_obj.data.bones[rule.bone_name].head_local
    )
    replacement = min(
        candidates,
        key=lambda bone: (
            0
            if re.search(r"(?:^|[._-])(pt|pole)(?:$|[._-])", bone.name, re.IGNORECASE)
            else 1,
            (bone.head_local - bend_point).length_squared,
        ),
    )
    rule.ik_pole_reference = replacement.name
    rule.ik_pole_uid = _m_shapes.ensure_unique_bone_uid(
        meta_obj,
        replacement,
    )
    rule.ik_pole_bone = replacement.name
    return True


# Runtime dependencies are imported after definitions to break import cycles.
from . import blocks as _m_blocks
from . import common as _m_common
from . import pairing as _m_pairing
from . import rig_model as _m_rig_model
from . import shapes as _m_shapes
from . import storage as _m_storage
from . import visibility as _m_visibility

from .common import bl_info
