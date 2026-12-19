# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""File-load, bone-name synchronization, and Undo/Redo callbacks."""

import bpy
from bpy.app.handlers import persistent

def migrate_all_rule_references():
    for scene in bpy.data.scenes:
        props = getattr(scene, "shot_rig_props", None)
        if not props:
            continue
        meta_obj = props.meta_object
        if not meta_obj or meta_obj.type != "ARMATURE":
            continue
        if meta_obj.get(_m_common.RULE_STORAGE_KEY, ""):
            _m_storage.load_bone_rules_from_meta(props, meta_obj)
        else:
            _m_rules.sync_rule_references(meta_obj, props.bone_rules)
            _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True)
        props.loaded_meta_name = meta_obj.name
        _m_common.LOADED_META_OBJECTS[scene.as_pointer()] = meta_obj
        linked_rig = _m_pairing.linked_rig_for_meta(meta_obj)
        if linked_rig is not None:
            _m_pairing.ensure_rig_pair_identity(meta_obj, linked_rig)
            _m_visibility.migrate_runtime_visibility_layout(linked_rig, meta_obj, props.bone_rules)
        if linked_rig is not None and props.rig_object != linked_rig:
            
            previous_switch_state = _m_common.IS_SWITCHING_RIG_CONTEXT
            _m_common.IS_SWITCHING_RIG_CONTEXT = True
            try:
                props.rig_object = linked_rig
            finally:
                _m_common.IS_SWITCHING_RIG_CONTEXT = previous_switch_state

def shot_rig_post_register_initialize():
    if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return 0.2
    try:
        migrate_all_rule_references()
        for obj in bpy.data.objects:
            if (
                obj.type == "ARMATURE"
                and (obj.library is None or obj.override_library is not None)
            ):
                _m_retarget.remove_retired_retarget_direction_constraints(obj)
                _m_collections.migrate_rig_visibility_groups(obj)
                if not _m_common.MAPPING_COLLECTIONS_ENABLED:
                    # A hidden, formerly disabled folder must not leave its
                    # locally enabled Retarget Blocks silently muted.
                    for rule in obj.shot_rig_retarget_rules:
                        if rule.mapping_local_enabled and any(
                            not folder.enabled for folder in _m_retarget.mapping_ancestors(
                                obj, rule.mapping_collection_uid, "RETARGET")
                        ):
                            _m_retarget.update_retarget_enabled(rule, bpy.context)
    except (AttributeError, RuntimeError):
        return 0.1
    return None

def rule_sync_signature(meta_obj, rules):
    return (
        tuple(bone.name for bone in _m_shapes.meta_bone_collection(meta_obj)),
        len(rules),
    )

def sync_rule_references_if_changed(meta_obj, rules, force=False):
    if not meta_obj or meta_obj.type != "ARMATURE":
        return False

    cache_key = meta_obj.data.as_pointer()
    current_signature = rule_sync_signature(meta_obj, rules)
    if (
        not force
        and _m_common.RULE_SYNC_SIGNATURES.get(cache_key) == current_signature
    ):
        return False

    _m_rules.sync_rule_references(meta_obj, rules)
    _m_common.RULE_SYNC_SIGNATURES[cache_key] = rule_sync_signature(
        meta_obj,
        rules,
    )
    return True

def sync_active_rule_name(meta_obj, rules, previous_bone_name=""):
    if not meta_obj or meta_obj.type != "ARMATURE":
        return False

    active_bone = None
    if meta_obj.mode == "EDIT":
        try:
            active_bone = meta_obj.data.edit_bones.active
        except (AttributeError, RuntimeError):
            active_bone = None
    else:
        active_bone = meta_obj.data.bones.active
    if active_bone is None:
        return False

    active_uid = _m_shapes.ensure_unique_bone_uid(meta_obj, active_bone)
    if not active_uid:
        return False
    if not _m_shapes.bone_uid_is_unique(meta_obj, active_uid):
        return False

    matched_rule = None
    for rule in rules:
        if rule.bone_uid != active_uid:
            continue
        matched_rule = rule
        break
    previous_bone_was_renamed = bool(
        previous_bone_name
        and previous_bone_name != active_bone.name
        and _m_shapes.find_bone_by_name(meta_obj, previous_bone_name) is None
    )
    if matched_rule is None and previous_bone_was_renamed:
        matched_rule = next(
            (
                rule
                for rule in rules
                if rule.bone_name == previous_bone_name
            ),
            None,
        )
    if matched_rule is None:
        return False

    changed = False
    if matched_rule.bone_uid != active_uid:
        matched_rule.bone_uid = active_uid
        changed = True
    if matched_rule.bone_name != active_bone.name:
        matched_rule.bone_name = active_bone.name
        changed = True
    return changed

def update_active_rule_index(self, context):
    
    if _m_common.IS_UNDOING_SHOT_RIG:
        return
    if _m_common.IS_SYNCING_ACTIVE_RULE:
        return
    if self.bone_list_auto_collection:
        self.bone_list_auto_collection = False
    if not 0 <= self.active_rule_index < len(self.bone_rules):
        return
    self.bone_list_selection_revision += 1
    self.bone_list_selection_cleared = False
    selected = self.bone_rules[self.active_rule_index]
    if selected.is_collection_block:
        return
    for folder in _m_blocks.collection_block_ancestors(selected, self.bone_rules):
        if not folder.collection_expanded:
            folder.collection_expanded = True

    meta_obj = self.meta_object
    if (
        meta_obj is None
        or meta_obj.type != "ARMATURE"
        or meta_obj.mode not in {"EDIT", "POSE"}
        or context.mode not in {"EDIT_ARMATURE", "POSE"}
        or _m_pairing.get_context_armature(context) != meta_obj
    ):
        return

    rule = self.bone_rules[self.active_rule_index]
    bone_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
    if meta_obj.mode == "EDIT":
        target_bone = meta_obj.data.edit_bones.get(bone_name)
        active_bone = meta_obj.data.edit_bones.active
    else:
        target_bone = meta_obj.pose.bones.get(bone_name)
        active_data_bone = meta_obj.data.bones.active
        active_bone = (
            meta_obj.pose.bones.get(active_data_bone.name)
            if active_data_bone is not None
            else None
        )
    if target_bone is None:
        return
    # A viewport selection makes the destination bone active before the
    # timer follows it in the UI list. Do not reinterpret that background
    # index update as a row click and destroy the user's multi-selection.
    if active_bone == target_bone:
        self.active_meta_bone_name = target_bone.name
        return

    _m_common.IS_SYNCING_ACTIVE_RULE = True
    try:
        if meta_obj.mode == "EDIT":
            for candidate in meta_obj.data.edit_bones:
                candidate.select = False
                candidate.select_head = False
                candidate.select_tail = False
            target_bone.select = True
            target_bone.select_head = True
            target_bone.select_tail = True
            meta_obj.data.edit_bones.active = target_bone
        else:
            for candidate in meta_obj.pose.bones:
                candidate.select = False
            target_bone.select = True
            meta_obj.data.bones.active = target_bone.bone
        self.active_meta_bone_name = target_bone.name
    finally:
        _m_common.IS_SYNCING_ACTIVE_RULE = False
    _m_blocks.redraw_view3d_areas(context)

def sync_active_rule_index(meta_obj, props):
    
    if (
        _m_common.IS_UNDOING_SHOT_RIG
        or _m_common.IS_SYNCING_ACTIVE_RULE
        or meta_obj is None
        or meta_obj.type != "ARMATURE"
        or meta_obj.mode not in {"EDIT", "POSE"}
    ):
        return False
    rules = props.bone_rules
    previous_index = props.active_rule_index
    previous = rules[previous_index] if 0 <= previous_index < len(rules) else None
    # A manually selected folder is pinned as an add destination. An automatic
    # fallback follows the viewport again when a bone with a block is selected.
    if (
        previous is not None and previous.is_collection_block
        and not props.bone_list_auto_collection
    ):
        return False
    if meta_obj.mode == "EDIT":
        active_bone = meta_obj.data.edit_bones.active
        if active_bone is not None and not (
            active_bone.select or active_bone.select_head or active_bone.select_tail
        ):
            active_bone = None
    else:
        active_data_bone = meta_obj.data.bones.active
        active_bone = (
            meta_obj.pose.bones.get(active_data_bone.name)
            if active_data_bone is not None
            else None
        )
    if (
        meta_obj.mode == "POSE"
        and active_bone is not None
        and not active_bone.select
    ):
        active_bone = None
    if active_bone is None:
        index = -1
    else:
        index = _m_blocks.find_active_rule_index(
            meta_obj,
            rules,
            active_bone.name,
        )
    active_bone_name = active_bone.name if active_bone is not None else ""
    if props.bone_list_selection_cleared:
        if active_bone_name == props.active_meta_bone_name:
            return False
        props.bone_list_selection_cleared = False
    auto_collection = False
    if index < 0 and active_bone is not None and previous is not None:
        if previous.is_collection_block:
            index = previous_index
        elif previous.parent_collection_uid:
            parent_uid = previous.parent_collection_uid
            index = next((i for i, rule in enumerate(rules)
                          if rule.is_collection_block and rule.collection_uid == parent_uid), -1)
        auto_collection = index >= 0
    if (
        index == previous_index
        and props.active_meta_bone_name == active_bone_name
    ):
        return False
    _m_common.IS_SYNCING_ACTIVE_RULE = True
    try:
        if index != previous_index:
            if index >= 0:
                for folder in _m_blocks.collection_block_ancestors(rules[index], rules):
                    if not folder.collection_expanded:
                        folder.collection_expanded = True
            props.active_rule_index = index
        props.active_meta_bone_name = active_bone_name
        if props.bone_list_auto_collection != auto_collection:
            props.bone_list_auto_collection = auto_collection
    finally:
        _m_common.IS_SYNCING_ACTIVE_RULE = False
    return True

def sync_inherited_rig_chain_names(rules, rig=None):
    """Batch inherited names; Generate persists the completed rules afterward."""
    
    previous_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        for rule in rules:
            inherited_name = rule.block_label.strip() or rule.bone_name
            previous_inherited_name = rule.rig_chain_inherited_name
            # Display labels may change in Pose Mode. Keep driver and Action
            # paths tied to the name used when the system was built.
            if not rule.is_collection_block and not rule.rig_chain_property_name:
                identity = _m_visibility.rule_property_identity(rule)
                if rig and previous_inherited_name:
                    old = _m_visibility.ik_fk_property_key_from_identity(previous_inherited_name)
                    if old in rig and _m_visibility.ik_fk_property_key(rule) not in rig:
                        identity = previous_inherited_name
                rule.rig_chain_property_name = identity
            can_inherit = (
                not rule.rig_chain_name
                or (rig is not None and not _m_rules.keeps_rig_override(rule, "constraints"))
                or rule.rig_chain_name == rule.bone_name
                or (
                    previous_inherited_name
                    and rule.rig_chain_name == previous_inherited_name
                )
            )
            if can_inherit:
                rule.rig_chain_name = inherited_name
            rule.rig_chain_inherited_name = inherited_name

            previous_parent_name = getattr(
                rule,
                "switch_parent_ui_inherited_name",
                "",
            )
            parent_name_can_inherit = (
                not rule.switch_parent_ui_name
                or rule.switch_parent_ui_name == rule.bone_name
                or (
                    previous_parent_name
                    and rule.switch_parent_ui_name == previous_parent_name
                )
            )
            if parent_name_can_inherit:
                rule.switch_parent_ui_name = inherited_name
            rule.switch_parent_ui_inherited_name = inherited_name
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_state

def sync_generated_collection_titles(rules):
    """Commit META collection names only after a successful full build."""
    
    previous_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    changed = False
    try:
        for rule in rules:
            if not rule.is_collection_block:
                continue
            renamed = rule.generated_ui_built_collection_title != rule.collection_title
            if renamed:
                rule.generated_ui_built_collection_title = rule.collection_title
                changed = True
            # Old files may have serialized an inherited label as an alias.
            if renamed or (not rule.generated_ui_group_name_is_custom and stored_generated_ui_group_name(rule)):
                rule.generated_ui_group_name = ""
                rule.generated_ui_group_name_is_custom = False
                changed = True
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_state
    return changed

def stored_generated_ui_group_name(rule):
    return rule.get("_generated_ui_group_name", rule.get("generated_ui_group_name", ""))

def set_generated_ui_group_name(rule, value):
    rule["_generated_ui_group_name"] = value
    if rule.is_collection_block and not (_m_common.IS_UPDATING_RULE_DEPENDENCIES or _m_common.IS_UNDOING_SHOT_RIG):
        rule.generated_ui_group_name_is_custom = bool(value.strip())

@persistent
def sync_shot_rig_bone_names(_scene, _depsgraph, *, active_meta=None):
    
    if _m_common.IS_SYNCING_RULE_NAMES or _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return
    context = bpy.context
    if context.mode == "POSE" and _m_storage.rig_has_runtime_rules(_m_pairing.get_context_armature(context)):
        return

    updated_armatures = None
    if _depsgraph is not None:
        updated_armatures = {
            update.id.as_pointer()
            for update in _depsgraph.updates
            if isinstance(update.id, bpy.types.Armature)
        }
        if not updated_armatures:
            return

    _m_common.IS_SYNCING_RULE_NAMES = True
    try:
        for scene in bpy.data.scenes:
            props = getattr(scene, "shot_rig_props", None)
            if not props:
                continue
            meta_obj = props.meta_object
            if (
                meta_obj
                and (active_meta is None or meta_obj == active_meta)
                and meta_obj.type == "ARMATURE"
                and _m_storage.bone_rules_loaded_for_meta(props, meta_obj)
            ):
                if (
                    updated_armatures is not None
                    and meta_obj.data.as_pointer()
                    not in updated_armatures
                ):
                    continue
                active_name_changed = sync_active_rule_name(
                    meta_obj,
                    props.bone_rules,
                    props.active_meta_bone_name,
                )
                references_changed = sync_rule_references_if_changed(
                    meta_obj,
                    props.bone_rules,
                )
                rules_removed = _m_shapes.remove_orphaned_bone_rules(props, meta_obj)
                active_rule_changed = sync_active_rule_index(meta_obj, props)
                pole_targets_changed = _m_rules.sync_pole_target_search_items(
                    props,
                    meta_obj,
                )
                references_modified = (
                    active_name_changed or references_changed
                    or rules_removed or pole_targets_changed
                )
                if references_modified:
                    _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True)
                if references_modified or active_rule_changed:
                    _m_blocks.redraw_view3d_areas(context)
    finally:
        _m_common.IS_SYNCING_RULE_NAMES = False

def sync_rule_names_and_redraw():
    sync_shot_rig_bone_names(None, None)
    window_manager = getattr(bpy.context, "window_manager", None)
    if not window_manager:
        return
    for window in window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()

def subscribe_to_bone_name_changes():
    bpy.msgbus.clear_by_owner(_m_common.MSGBUS_OWNER)
    for bone_type in (bpy.types.Bone, bpy.types.EditBone):
        try:
            bpy.msgbus.subscribe_rna(
                key=(bone_type, "name"),
                owner=_m_common.MSGBUS_OWNER,
                args=(),
                notify=sync_rule_names_and_redraw,
                options={"PERSISTENT"},
            )
        except (TypeError, ValueError):
            continue

@persistent
def restore_bone_name_subscriptions(_unused):
    _m_block_editing.reset_bone_block_edit_journal()
    _m_common.RULE_STORAGE_INPUTS.clear()
    _m_common.RULE_STORAGE_SIGNATURES.clear()
    _m_common.RULE_SYNC_SIGNATURES.clear()
    _m_common.BONE_LIST_DRAW_CACHE.clear()
    _m_common.STATISTICS_DRAW_CACHE.clear()
    _m_common.IK_FK_VISIBILITY_CACHE.clear()
    _m_common.META_UID_VALIDATION_CACHE.clear()
    subscribe_to_bone_name_changes()
    if not bpy.app.timers.is_registered(
        shot_rig_post_register_initialize
    ):
        bpy.app.timers.register(
            shot_rig_post_register_initialize,
            first_interval=0.0,
        )
    migrate_all_rule_references()

@persistent
def shot_rig_name_sync_timer():
    
    if _m_common.IS_SYNCING_RULE_NAMES or _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return _m_common.RULE_NAME_SYNC_INTERVAL
    context = bpy.context
    if _m_pairing.has_ambiguous_shot_rig_selection(context):
        return _m_common.RULE_NAME_SYNC_INTERVAL
    if context.mode == "POSE" and _m_storage.rig_has_runtime_rules(_m_pairing.get_context_armature(context)):
        return _m_common.RULE_NAME_SYNC_INTERVAL

    # Names can only be edited on the active armature. The RNA message-bus
    # handles immediate rename notifications; this timer is merely a fallback
    # and must not rescan an inactive pair every half second.
    active = _m_pairing.get_context_armature(context)
    if context.mode not in {"EDIT_ARMATURE", "POSE"}:
        return _m_common.RULE_NAME_SYNC_INTERVAL

    if active is not None:
        # A selection change only needs a redraw, not another all-scene scan.
        sync_shot_rig_bone_names(None, None, active_meta=active)

    return _m_common.RULE_NAME_SYNC_INTERVAL

@persistent
def shot_rig_rule_storage_timer():
    if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return _m_common.RULE_STORAGE_INTERVAL
    context = bpy.context
    if _m_pairing.has_ambiguous_shot_rig_selection(context):
        return _m_common.RULE_STORAGE_INTERVAL
    if context.mode == "POSE" and _m_storage.rig_has_runtime_rules(_m_pairing.get_context_armature(context)):
        return _m_common.RULE_STORAGE_INTERVAL
    active = _m_pairing.get_context_armature(context)
    for scene in bpy.data.scenes:
        props = getattr(scene, "shot_rig_props", None)
        if not props:
            continue
        meta_obj = props.meta_object
        if meta_obj is None or meta_obj.type != "ARMATURE":
            continue
        _m_block_editing.clear_bone_block_edit_tokens(meta_obj)
        # UI/property update callbacks save edits immediately. The periodic
        # fallback is only useful while the loaded pair is the active context.
        if active not in {meta_obj, props.rig_object}:
            continue
        _m_storage.save_bone_rules_to_meta(props, meta_obj)
    return _m_common.RULE_STORAGE_INTERVAL

@persistent
def shot_rig_undo_pre(_unused):
    _m_block_editing.capture_bone_block_edit_undo()
    _m_common.IS_UNDOING_SHOT_RIG = True
    _m_common.INLINE_RENAME_SESSION.clear()
    _m_common.BONE_LIST_DRAW_CACHE.clear()
    _m_common.STATISTICS_DRAW_CACHE.clear()
    _m_common.META_COLLECTION_SYNC_CACHE.clear()
    if bpy.app.timers.is_registered(shot_rig_resume_after_undo):
        bpy.app.timers.unregister(shot_rig_resume_after_undo)
    # RNA pointers held across Undo/Redo can refer to freed or restored IDs.
    _m_common.LOADED_META_OBJECTS.clear()
    _m_common.RULE_STORAGE_CACHE.clear()
    _m_common.RULE_SYNC_SIGNATURES.clear()
    _m_common.RULE_STORAGE_SIGNATURES.clear()
    _m_common.RULE_STORAGE_INPUTS.clear()
    _m_common.IK_FK_VISIBILITY_CACHE.clear()
    _m_common.META_UID_VALIDATION_CACHE.clear()
    _m_common.PENDING_STRETCH_UPDATES.clear()

@persistent
def shot_rig_undo_post(_unused):
    _m_block_editing.restore_bone_block_edit_undo()
    _m_common.RULE_SYNC_SIGNATURES.clear()
    _m_common.RULE_STORAGE_SIGNATURES.clear()
    _m_common.IK_FK_VISIBILITY_CACHE.clear()
    _m_common.META_UID_VALIDATION_CACHE.clear()
    if not bpy.app.timers.is_registered(shot_rig_resume_after_undo):
        bpy.app.timers.register(shot_rig_resume_after_undo, first_interval=0.2)

def shot_rig_resume_after_undo():
    
    _m_common.IS_UNDOING_SHOT_RIG = False
    # No RNA writes or regeneration here. Regular timers resolve current IDs.
    _m_blocks.redraw_view3d_areas(bpy.context)
    return None


# Runtime dependencies are imported after definitions to break import cycles.
from . import block_editing as _m_block_editing
from . import blocks as _m_blocks
from . import collections as _m_collections
from . import common as _m_common
from . import mechanics as _m_mechanics
from . import pairing as _m_pairing
from . import retarget as _m_retarget
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import storage as _m_storage
from . import visibility as _m_visibility

from .common import bl_info
