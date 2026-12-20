# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig pairing."""

import bpy
import uuid
import time
from bpy.app.handlers import persistent

def linked_rig_for_meta(meta_obj):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return None
    rig_name = meta_obj.get("shot_rig_target", "")
    rig_obj = bpy.data.objects.get(rig_name) if rig_name else None
    if (
        rig_obj is not None
        and rig_obj.type == "ARMATURE"
        and object_is_scene_linked(rig_obj)
    ):
        source_name = rig_obj.get("shot_rig_source", "")
        named_source = (
            bpy.data.objects.get(source_name)
            if source_name
            else None
        )
        same_pair_uid = (
            meta_obj.get(_m_common.PAIR_UID_KEY, "")
            and meta_obj.get(_m_common.PAIR_UID_KEY, "")
            == rig_obj.get(_m_common.PAIR_UID_KEY, "")
        )
        if (
            source_name == meta_obj.name
            or (
                same_pair_uid
                and (
                    named_source is None
                    or named_source == meta_obj
                )
            )
        ):
            return rig_obj

    pair_uid = meta_obj.get(_m_common.PAIR_UID_KEY, "")
    if pair_uid:
        candidates = []
        for obj in bpy.data.objects:
            if (
                obj.type != "ARMATURE"
                or obj == meta_obj
                or not object_is_scene_linked(obj)
                or obj.get(_m_common.PAIR_UID_KEY, "") != pair_uid
                or not obj.get("shot_rig_source", "")
            ):
                continue
            source_name = obj.get("shot_rig_source", "")
            named_source = bpy.data.objects.get(source_name)
            if (
                source_name == meta_obj.name
                or named_source is None
            ):
                candidates.append(obj)
        if len(candidates) == 1:
            return candidates[0]
        same_context_candidates = [
            obj
            for obj in candidates
            if _m_storage.objects_share_library_context(meta_obj, obj)
        ]
        if len(same_context_candidates) == 1:
            return same_context_candidates[0]
    return next(
        (
            obj
            for obj in bpy.data.objects
            if (
                obj.type == "ARMATURE"
                and object_is_scene_linked(obj)
                and obj.get("shot_rig_source", "") == meta_obj.name
            )
        ),
        None,
    )

def source_meta_for_rig(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return None
    meta_name = rig_obj.get("shot_rig_source", "")
    meta_obj = bpy.data.objects.get(meta_name) if meta_name else None
    if (
        meta_obj is not None
        and meta_obj.type == "ARMATURE"
        and object_is_scene_linked(meta_obj)
    ):
        target_name = meta_obj.get("shot_rig_target", "")
        named_target = (
            bpy.data.objects.get(target_name)
            if target_name
            else None
        )
        same_pair_uid = (
            rig_obj.get(_m_common.PAIR_UID_KEY, "")
            and rig_obj.get(_m_common.PAIR_UID_KEY, "")
            == meta_obj.get(_m_common.PAIR_UID_KEY, "")
        )
        if (
            target_name == rig_obj.name
            or (
                same_pair_uid
                and (
                    named_target is None
                    or named_target == rig_obj
                )
            )
        ):
            return meta_obj

    pair_uid = rig_obj.get(_m_common.PAIR_UID_KEY, "")
    if pair_uid:
        candidates = []
        for obj in bpy.data.objects:
            if (
                obj.type != "ARMATURE"
                or obj == rig_obj
                or not object_is_scene_linked(obj)
                or obj.get(_m_common.PAIR_UID_KEY, "") != pair_uid
                or not obj.get("shot_rig_target", "")
            ):
                continue
            target_name = obj.get("shot_rig_target", "")
            named_target = bpy.data.objects.get(target_name)
            if (
                target_name == rig_obj.name
                or named_target is None
            ):
                candidates.append(obj)
        if len(candidates) == 1:
            return candidates[0]
        same_context_candidates = [
            obj
            for obj in candidates
            if _m_storage.objects_share_library_context(obj, rig_obj)
        ]
        if len(same_context_candidates) == 1:
            return same_context_candidates[0]
    return next(
        (
            obj
            for obj in bpy.data.objects
            if (
                obj.type == "ARMATURE"
                and object_is_scene_linked(obj)
                and obj.get("shot_rig_target", "") == rig_obj.name
            )
        ),
        None,
    )

def ensure_rig_pair_identity(meta_obj, rig_obj):
    if (
        meta_obj is None
        or rig_obj is None
        or meta_obj.type != "ARMATURE"
        or rig_obj.type != "ARMATURE"
    ):
        return ""

    pair_uid = (
        meta_obj.get(_m_common.PAIR_UID_KEY, "")
        or rig_obj.get(_m_common.PAIR_UID_KEY, "")
        or uuid.uuid4().hex
    )
    pair_uid_is_already_bound = (
        bool(pair_uid)
        and meta_obj.get(_m_common.PAIR_UID_KEY, "") == pair_uid
        and rig_obj.get(_m_common.PAIR_UID_KEY, "") == pair_uid
    )
    if not pair_uid_is_already_bound:
        for obj in bpy.data.objects:
            if (
                obj.type != "ARMATURE"
                or obj in {meta_obj, rig_obj}
                or obj.get(_m_common.PAIR_UID_KEY, "") != pair_uid
            ):
                continue
            paired_meta, paired_rig = rig_pair_for_object(obj, repair=False)
            if paired_meta not in {None, meta_obj} or paired_rig not in {None, rig_obj}:
                pair_uid = uuid.uuid4().hex
                break
    _m_common.set_id_property(meta_obj, _m_common.PAIR_UID_KEY, pair_uid)
    _m_common.set_id_property(rig_obj, _m_common.PAIR_UID_KEY, pair_uid)
    _m_common.set_id_property(meta_obj, "shot_rig_target", rig_obj.name)
    _m_common.set_id_property(rig_obj, "shot_rig_source", meta_obj.name)
    _m_common.mark_shot_rig_id_properties_overridable(meta_obj)
    _m_common.mark_shot_rig_id_properties_overridable(rig_obj)
    return pair_uid

def rig_pair_for_object(obj, repair=True):
    if obj is None or obj.type != "ARMATURE":
        return None, None

    meta_obj = source_meta_for_rig(obj)
    if meta_obj is not None:
        rig_obj = obj
    else:
        rig_obj = linked_rig_for_meta(obj)
        meta_obj = obj if rig_obj is not None else None
    if meta_obj is None or rig_obj is None:
        return None, None

    if repair:
        ensure_rig_pair_identity(meta_obj, rig_obj)
    return meta_obj, rig_obj

def clear_pair_metadata(obj):
    if obj is None or obj.type != "ARMATURE":
        return False

    changed = False
    for key in (
        _m_common.PAIR_UID_KEY,
        "shot_rig_target",
        "shot_rig_source",
    ):
        changed = _m_common.delete_id_property(obj, key) or changed
    return changed

def meta_recovery_backup_for_rig(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return None
    backup_name = str(rig_obj.get(_m_common.RIG_META_RECOVERY_BACKUP_KEY, ""))
    backup_obj = bpy.data.objects.get(backup_name) if backup_name else None
    if (
        backup_obj is None
        or backup_obj.type != "ARMATURE"
        or not backup_obj.get(_m_common.META_RECOVERY_BACKUP_MARKER_KEY, False)
    ):
        return None
    return backup_obj

def meta_can_be_restored(props, rig_obj):
    stored_meta = getattr(props, "meta_object", None)
    return bool(
        (
            stored_meta is not None
            and stored_meta.type == "ARMATURE"
            and not object_is_scene_linked(stored_meta, props.id_data)
        )
        or meta_recovery_backup_for_rig(rig_obj) is not None
    )

def remap_object_self_references(owner_obj, old_obj, new_obj):
    """Retarget copied META constraints and drivers away from the old copy."""
    if owner_obj is None or old_obj is None or new_obj is None:
        return
    constraint_owners = [owner_obj]
    if owner_obj.type == "ARMATURE" and owner_obj.pose is not None:
        constraint_owners.extend(owner_obj.pose.bones)
    for constraint_owner in constraint_owners:
        for constraint in getattr(constraint_owner, "constraints", ()):
            if getattr(constraint, "target", None) == old_obj:
                try:
                    constraint.target = new_obj
                except (AttributeError, RuntimeError):
                    pass
            for target in getattr(constraint, "targets", ()):
                if getattr(target, "target", None) == old_obj:
                    try:
                        target.target = new_obj
                    except (AttributeError, RuntimeError):
                        pass
    for id_data in (owner_obj, getattr(owner_obj, "data", None)):
        animation_data = getattr(id_data, "animation_data", None)
        for fcurve in getattr(animation_data, "drivers", ()):
            driver = getattr(fcurve, "driver", None)
            for variable in getattr(driver, "variables", ()):
                for target in variable.targets:
                    if getattr(target, "id", None) == old_obj:
                        try:
                            target.id = new_obj
                        except (AttributeError, RuntimeError):
                            pass

def remove_meta_recovery_backup(rig_obj):
    backup_obj = meta_recovery_backup_for_rig(rig_obj)
    _m_common.delete_id_property(rig_obj, _m_common.RIG_META_RECOVERY_BACKUP_KEY)
    if backup_obj is None:
        return False
    backup_data = backup_obj.data
    bpy.data.objects.remove(backup_obj, do_unlink=True)
    if backup_data is not None and backup_data.users == 0:
        bpy.data.armatures.remove(backup_data)
    return True

def store_meta_recovery_backup(meta_obj, rig_obj):
    """Keep an unlinked exact META copy for recovery after accidental deletion."""
    if (
        meta_obj is None
        or rig_obj is None
        or meta_obj.type != "ARMATURE"
        or rig_obj.type != "ARMATURE"
        or not _m_common.id_data_is_editable(rig_obj)
    ):
        return None
    remove_meta_recovery_backup(rig_obj)
    pair_uid = ensure_rig_pair_identity(meta_obj, rig_obj)
    backup_obj = meta_obj.copy()
    backup_obj.data = meta_obj.data.copy()
    backup_name = make_unique_object_name(
        f".Shot_Rig_META_Backup_{pair_uid[:12]}"
    )
    backup_obj.name = backup_name
    backup_obj.data.name = f"{backup_name}_Data"
    backup_obj.use_fake_user = True
    backup_obj.data.use_fake_user = True
    clear_pair_metadata(backup_obj)
    _m_common.set_id_property(
        backup_obj,
        _m_common.META_RECOVERY_BACKUP_MARKER_KEY,
        True,
        overridable=False,
    )
    _m_common.set_id_property(
        backup_obj,
        _m_common.PAIR_UID_KEY,
        pair_uid,
        overridable=False,
    )
    backup_obj.hide_viewport = True
    backup_obj.hide_render = True
    remap_object_self_references(backup_obj, meta_obj, backup_obj)
    _m_common.set_id_property(rig_obj, _m_common.RIG_META_RECOVERY_BACKUP_KEY, backup_obj.name)
    return backup_obj

def restore_meta_from_recovery_backup(context, rig_obj):
    backup_obj = meta_recovery_backup_for_rig(rig_obj)
    if backup_obj is None:
        return None
    meta_obj = backup_obj.copy()
    meta_obj.data = backup_obj.data.copy()
    requested_name = str(rig_obj.get("shot_rig_source", "")).strip()
    if not requested_name:
        requested_name = f"{_m_common.META_PREFIX}{get_base_name(rig_obj.name)}"
    meta_obj.name = make_unique_object_name(requested_name)
    meta_obj.data.name = f"{meta_obj.name}_Data"
    meta_obj.use_fake_user = False
    meta_obj.data.use_fake_user = False
    meta_obj.hide_viewport = False
    meta_obj.hide_render = False
    _m_common.delete_id_property(meta_obj, _m_common.META_RECOVERY_BACKUP_MARKER_KEY)
    clear_pair_metadata(meta_obj)
    _m_visibility.link_object_like_source(rig_obj, meta_obj)
    remap_object_self_references(meta_obj, backup_obj, meta_obj)
    ensure_rig_pair_identity(meta_obj, rig_obj)
    _m_storage.ensure_meta_uid(meta_obj)
    return meta_obj

def switch_stored_rig_context(
    props,
    meta_obj=None,
    rig_obj=None,
    resolve_linked_rig=False,
):
    
    if _m_common.IS_SWITCHING_RIG_CONTEXT:
        return

    _m_common.IS_SWITCHING_RIG_CONTEXT = True
    try:
        scene_key = props.id_data.as_pointer()
        old_meta = _m_common.LOADED_META_OBJECTS.get(scene_key)
        if old_meta is None:
            old_meta = bpy.data.objects.get(props.loaded_meta_name)
        try:
            valid_old_meta = (
                old_meta is not None
                and old_meta.type == "ARMATURE"
            )
        except ReferenceError:
            valid_old_meta = False
            old_meta = None
            _m_common.LOADED_META_OBJECTS.pop(scene_key, None)
        if valid_old_meta:
            _m_storage.save_bone_rules_to_meta(props, old_meta)

        if rig_obj is not None:
            linked_meta = source_meta_for_rig(rig_obj)
            if linked_meta is not None:
                meta_obj = linked_meta
        if (
            resolve_linked_rig
            and meta_obj is not None
            and rig_obj is None
        ):
            rig_obj = linked_rig_for_meta(meta_obj)
        if meta_obj is not None and rig_obj is not None:
            ensure_rig_pair_identity(meta_obj, rig_obj)
            _m_collections.migrate_rig_visibility_groups(rig_obj)
            if meta_recovery_backup_for_rig(rig_obj) is None:
                store_meta_recovery_backup(meta_obj, rig_obj)

        props.meta_object = meta_obj
        props.rig_object = rig_obj
        if object_is_scene_linked(meta_obj, props.id_data) and object_is_scene_linked(rig_obj, props.id_data):
            _m_common.MISSING_PAIR_STATUS_CACHE.pop(scene_key, None)
        props.loaded_meta_name = meta_obj.name if meta_obj else ""
        if meta_obj is None:
            _m_common.LOADED_META_OBJECTS.pop(scene_key, None)
        else:
            _m_common.LOADED_META_OBJECTS[scene_key] = meta_obj
        loaded_count = _m_storage.load_bone_rules_from_meta(props, meta_obj)
        if (
            loaded_count == 0
            and rig_obj is not None
            and not _m_storage.meta_bone_rules_empty_confirmed(meta_obj)
        ):
            _m_storage.load_bone_rules_from_rig(props, rig_obj, meta_obj)
        _m_visibility.migrate_runtime_visibility_layout(rig_obj, meta_obj, props.bone_rules)
    finally:
        _m_common.IS_SWITCHING_RIG_CONTEXT = False

def update_meta_object(self, _context):
    if _m_common.IS_SWITCHING_RIG_CONTEXT:
        return
    switch_pair_from_property_update(self, self.meta_object, "META")

def update_rig_object(self, _context):
    if _m_common.IS_SWITCHING_RIG_CONTEXT:
        return
    switch_pair_from_property_update(self, self.rig_object, "RIG")

def switch_pair_from_property_update(props, selected_obj, prefer_target):
    if selected_obj is None or selected_obj.type != "ARMATURE":
        switch_stored_rig_context(props)
        return

    meta_obj, rig_obj = rig_pair_for_object(selected_obj, repair=False)
    if meta_obj is None or rig_obj is None:
        if prefer_target == "META":
            switch_stored_rig_context(
                props,
                meta_obj=selected_obj,
                resolve_linked_rig=True,
            )
        else:
            source_meta = source_meta_for_rig(selected_obj)
            switch_stored_rig_context(
                props,
                meta_obj=source_meta,
                rig_obj=selected_obj if source_meta else None,
            )
        return

    context = bpy.context
    previous_mode = context.mode
    old_meta, old_rig = loaded_rig_context_pair(props)
    target_obj = meta_obj if previous_mode == "EDIT_ARMATURE" else rig_obj
    target_mode = "EDIT" if previous_mode == "EDIT_ARMATURE" else "POSE"

    switch_stored_rig_context(
        props,
        meta_obj=meta_obj,
        rig_obj=rig_obj,
    )

    if previous_mode not in {"EDIT_ARMATURE", "POSE"}:
        return
    if context.object == target_obj and context.mode == previous_mode:
        return

    try:
        if context.mode != "OBJECT" and bpy.ops.object.mode_set.poll():
            bpy.ops.object.mode_set(mode="OBJECT")
        _m_weights.set_pair_vertex_group_mode(
            meta_obj,
            rig_obj,
            "META" if target_obj == meta_obj else "RIG",
            discover=True,
            keep_weights=_m_weights.kept_rig_weight_bindings(meta_obj, rig_obj, props.bone_rules)
            if target_obj == rig_obj else None,
        )
        show_pair_objects(meta_obj, rig_obj)
        _m_visibility.select_active(context, target_obj)
        if bpy.ops.object.mode_set.poll():
            bpy.ops.object.mode_set(mode=target_mode)
    except RuntimeError:
        pass
    _m_blocks.redraw_view3d_areas(context)

def loaded_rig_context_pair(props):
    scene_key = props.id_data.as_pointer()
    meta_obj = _m_common.LOADED_META_OBJECTS.get(scene_key)
    if meta_obj is None:
        meta_obj = bpy.data.objects.get(props.loaded_meta_name)
    try:
        if meta_obj is None or meta_obj.type != "ARMATURE":
            return None, None
    except ReferenceError:
        return None, None

    rig_obj = linked_rig_for_meta(meta_obj)
    if rig_obj is None and source_meta_for_rig(props.rig_object) == meta_obj:
        rig_obj = props.rig_object
    return meta_obj, rig_obj

def report_missing_pair_member(context, props, active=None):
    scene_key = props.id_data.as_pointer()
    active = active or get_context_armature(context)
    rig_obj = (
        active
        if _m_storage.rig_has_runtime_rules(active)
        else props.rig_object
    )
    meta_obj = props.meta_object
    if not object_is_scene_linked(rig_obj, props.id_data):
        rig_obj = None
    if not object_is_scene_linked(meta_obj, props.id_data):
        meta_obj = None
    if meta_obj is not None and rig_obj is None:
        expected_name = str(meta_obj.get("shot_rig_target", "")).strip()
        state = ("RIG", meta_obj.as_pointer(), expected_name)
        if _m_common.MISSING_PAIR_STATUS_CACHE.get(scene_key) != state:
            _m_common.MISSING_PAIR_STATUS_CACHE[scene_key] = state
            _m_common.set_status(
                context,
                (
                    "Result: The generated RIG is missing.\n"
                    f"Context: Expected RIG: {expected_name or 'unknown'}.\n"
                    "Action: Run Generate RIG again from the existing META."
                ),
                severity="WARNING",
            )
            return True
        return False
    if rig_obj is not None and source_meta_for_rig(rig_obj) is None:
        expected_name = str(rig_obj.get("shot_rig_source", "")).strip()
        state = ("META", rig_obj.as_pointer(), expected_name)
        if _m_common.MISSING_PAIR_STATUS_CACHE.get(scene_key) != state:
            _m_common.MISSING_PAIR_STATUS_CACHE[scene_key] = state
            has_backup = meta_can_be_restored(props, rig_obj)
            _m_common.set_status(
                context,
                (
                    "Result: The source META is missing.\n"
                    f"Context: Expected META: {expected_name or 'unknown'}.\n"
                    "Action: Use Restore META."
                    if has_backup
                    else
                    "Result: The source META is missing.\n"
                    f"Context: Expected META: {expected_name or 'unknown'}; "
                    "this older RIG has no recovery copy.\n"
                    "Action: Restore META from a backup .blend file."
                ),
                severity="WARNING",
            )
            return True
        return False
    if scene_key in _m_common.MISSING_PAIR_STATUS_CACHE:
        _m_common.MISSING_PAIR_STATUS_CACHE.pop(scene_key, None)
    return False

@persistent
def shot_rig_context_sync_timer():
    

    if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return _m_common.RIG_CONTEXT_SYNC_INTERVAL

    context = bpy.context
    scene = context.scene
    props = getattr(scene, "shot_rig_props", None)
    if props is None or _m_common.IS_SWITCHING_RIG_CONTEXT:
        return _m_common.RIG_CONTEXT_SYNC_INTERVAL

    # Native multi-object Edit/Pose workflows must remain untouched. When
    # members of different Shot_Rig pairs are selected there is no single
    # correct scene-level Bone Block context to load, so keep the last stored
    # pair intact and suspend all automatic row/bone synchronization.
    if has_ambiguous_shot_rig_selection(context):
        return _m_common.RIG_CONTEXT_SYNC_INTERVAL

    if (
        _m_retarget.sync_active_retarget_rule(context)
        or _m_retarget.sync_active_orientation_rule(context)
    ):
        _m_blocks.redraw_view3d_areas(context)

    active = get_context_armature(context)
    _m_generated_ui.sync_controller_selection(context, props, active)
    if report_missing_pair_member(context, props, active):
        _m_blocks.redraw_view3d_areas(context)
    if context.mode == "POSE" and _m_storage.rig_has_runtime_rules(active):
        direct_meta = direct_source_meta_for_rig(active)
        if (
            direct_meta is not None
            and props.meta_object == direct_meta
            and props.rig_object == active
            and _m_storage.bone_rules_loaded_for_meta(props, direct_meta)
        ):
            return _m_common.RIG_CONTEXT_SYNC_INTERVAL
        if (
            props.rig_object == active
            and props.loaded_meta_name == f"RUNTIME:{active.name}"
            and props.bone_rules
        ):
            return _m_common.RIG_CONTEXT_SYNC_INTERVAL
        if ensure_runtime_rules_loaded_for_active_rig(context, props):
            _m_blocks.redraw_view3d_areas(context)
        return _m_common.RIG_CONTEXT_SYNC_INTERVAL

    meta_obj, rig_obj = rig_pair_for_object(active, repair=False)
    if meta_obj is None or rig_obj is None:
        if (
            context.mode == "POSE"
            and _m_storage.rig_has_runtime_rules(active)
            and props.rig_object != active
        ):
            switch_stored_rig_context(
                props,
                meta_obj=None,
                rig_obj=active,
            )
            _m_blocks.redraw_view3d_areas(context)
        return _m_common.RIG_CONTEXT_SYNC_INTERVAL

    if context.mode == "OBJECT":
        pair_is_current = (
            props.meta_object == meta_obj
            and props.rig_object == rig_obj
        )
        rules_are_current = _m_storage.bone_rules_loaded_for_meta(props, meta_obj)
        if pair_is_current and rules_are_current:
            return _m_common.RIG_CONTEXT_SYNC_INTERVAL

        # Generated custom-property blocks are also visible in Object Mode.
        # Both members of a pair must therefore materialize that pair's own
        # Bone Blocks; updating only the object pointers leaves the rules from
        # the previously active pair in the Scene collection.
        switch_stored_rig_context(
            props,
            meta_obj=meta_obj,
            rig_obj=rig_obj,
        )
        _m_blocks.redraw_view3d_areas(context)
        return _m_common.RIG_CONTEXT_SYNC_INTERVAL

    if context.mode in {"EDIT_ARMATURE", "POSE"}:
        if (
            props.meta_object != meta_obj
            or props.rig_object != rig_obj
            or not _m_storage.bone_rules_loaded_for_meta(props, meta_obj)
        ):
            switch_stored_rig_context(
                props,
                meta_obj=meta_obj,
                rig_obj=rig_obj,
            )
            _m_blocks.redraw_view3d_areas(context)

    return _m_common.RIG_CONTEXT_SYNC_INTERVAL

def apply_bone_rule_values(rule, values, source_bone_name, target_bone_name, meta_obj):
    values = dict(values)
    _m_rules.migrate_keep_rig_payload(values)
    _m_rules.discard_retired_parent_mode(values)
    mirror_names = (
        _m_common.bone_name_side(source_bone_name)
        and _m_common.bone_name_side(target_bone_name)
        and _m_common.bone_name_side(source_bone_name) != _m_common.bone_name_side(target_bone_name)
    )
    deferred_pole_name = None
    deferred_shape_values = {}
    deferred_switch_parents = None

    previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        for identifier, value in values.items():
            if identifier == "snap_links":
                _m_storage.restore_snap_links(rule, value, mirror_names)
                continue
            if identifier in _m_common.BLOCK_COPY_EXCLUDED_PROPERTIES:
                continue
            if identifier == "switch_parents":
                deferred_switch_parents = value
                continue
            if (
                identifier == "shape_collection"
                or identifier.endswith("_shape_object")
            ):
                deferred_shape_values[identifier] = value
                continue
            if mirror_names and identifier in _m_common.MIRRORED_BLOCK_NAME_PROPERTIES and isinstance(value, str):
                mirrored_value = _m_common.mirror_side_text(value)
                if identifier != "ik_pole_bone" or meta_obj.data.bones.get(mirrored_value):
                    value = mirrored_value
            if identifier == "ik_pole_bone":
                deferred_pole_name = value
                continue
            try:
                setattr(rule, identifier, value)
            except (AttributeError, TypeError, ValueError):
                continue

        if deferred_pole_name is not None:
            try:
                rule.ik_pole_bone = deferred_pole_name
            except (TypeError, ValueError):
                rule.ik_pole_bone = ""

        if deferred_switch_parents is not None:
            rule.switch_parents.clear()
            for stored_parent in deferred_switch_parents:
                if not isinstance(stored_parent, dict):
                    continue
                parent_name = str(stored_parent.get("bone_name", ""))
                if mirror_names and parent_name:
                    mirrored_name = _m_common.mirror_side_text(parent_name)
                    if meta_obj.data.bones.get(mirrored_name):
                        parent_name = mirrored_name
                parent_bone = _m_shapes.find_bone_by_name(meta_obj, parent_name)
                item = rule.switch_parents.add()
                item.bone_name = parent_bone.name if parent_bone else parent_name
                item.bone_uid = (
                    _m_shapes.ensure_unique_bone_uid(meta_obj, parent_bone)
                    if parent_bone
                    else ""
                )

        requested_shape_collection = deferred_shape_values.get(
            "shape_collection",
            getattr(rule, "shape_collection", "__NONE__"),
        )
        requested_shape_names = [
            value
            for identifier, value in deferred_shape_values.items()
            if identifier.endswith("_shape_object")
        ]
        if requested_shape_collection:
            if _m_shapes.ensure_shape_collection_ready(
                bpy.context.scene,
                requested_shape_collection,
            ):
                shape_collection = _m_shapes.resolve_shape_collection_name(
                    requested_shape_collection,
                    requested_shape_names,
                )
                try:
                    rule.shape_collection = shape_collection
                except (AttributeError, TypeError, ValueError):
                    rule.shape_collection = "__NONE__"
            else:
                rule.shape_collection = "__NONE__"

        for identifier, value in deferred_shape_values.items():
            if identifier == "shape_collection":
                continue
            resolved_shape_name = _m_shapes.resolve_shape_object_name(
                rule.shape_collection,
                value,
            )
            if resolved_shape_name != "__NONE__":
                try:
                    setattr(rule, identifier, resolved_shape_name)
                except (AttributeError, TypeError, ValueError):
                    continue
            else:
                try:
                    setattr(rule, identifier, "__NONE__")
                except (AttributeError, TypeError, ValueError):
                    continue

        if rule.target:
            rule.fk = False
            rule.ik = False
            rule.spline_ik = False
        if not rule.deform:
            rule.bbone_segments = 1
            rule.bb_handles = False
        _m_rules.normalize_relations(rule)
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state

def mirrored_bone_rule_values(rule, meta_obj, serialized_values=None):
    source_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
    target_name = _m_common.flip_side_name(source_name)
    if not source_name or target_name == source_name:
        return None, ""

    values = _m_storage.serialize_bone_rule(rule) if serialized_values is None else serialized_values
    expected = dict(values)
    for identifier in _m_common.MIRRORED_BLOCK_NAME_PROPERTIES:
        value = expected.get(identifier)
        if not isinstance(value, str) or not value:
            continue
        mirrored_value = _m_common.mirror_side_text(value)
        if (
            identifier != "ik_pole_bone"
            or meta_obj.data.bones.get(mirrored_value)
        ):
            expected[identifier] = mirrored_value

    if "snap_links" in expected:
        expected["snap_links"] = [{k: _m_common.mirror_side_text(v) for k, v in link.items()}
                                  for link in expected["snap_links"]]
    parents = expected.get("switch_parents")
    if isinstance(parents, list):
        mirrored_parents = []
        for stored_parent in parents:
            if not isinstance(stored_parent, dict):
                mirrored_parents.append(stored_parent)
                continue
            mirrored_parent = dict(stored_parent)
            parent_name = str(stored_parent.get("bone_name", ""))
            candidate_name = _m_common.mirror_side_text(parent_name) if parent_name else ""
            candidate_bone = _m_shapes.find_bone_by_name(meta_obj, candidate_name)
            if candidate_bone is not None:
                mirrored_parent["bone_name"] = candidate_bone.name
                mirrored_parent["bone_uid"] = str(
                    candidate_bone.get(_m_common.BONE_UID_KEY, "")
                )
            mirrored_parents.append(mirrored_parent)
        expected["switch_parents"] = mirrored_parents

    return expected, target_name

def bone_rule_has_matching_mirror(rule, meta_obj, rules, draw_cache=None):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return False
    source_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
    target_name = _m_common.flip_side_name(source_name)
    if not source_name or target_name == source_name:
        return False
    mirrored_rule = next(
        (
            candidate
            for candidate in rules
            if candidate != rule
            and not candidate.is_collection_block
            and _m_shapes.resolved_rule_bone_name(meta_obj, candidate) == target_name
        ),
        None,
    )
    if mirrored_rule is None:
        return False

    if draw_cache is None:
        source_values = None
        actual = _m_storage.serialize_bone_rule(mirrored_rule)
    else:
        # Cached settings are plain values, shared until their inputs change.
        # Reuse both sides' serialized settings when drawing mirrored rows.
        for item in (rule, mirrored_rule):
            key = item.as_pointer()
            if key not in draw_cache:
                draw_cache[key] = _m_storage.serialize_bone_rule(item)
        source_values = draw_cache[rule.as_pointer()]
        actual = dict(draw_cache[mirrored_rule.as_pointer()])
    expected, _target_name = mirrored_bone_rule_values(rule, meta_obj, source_values)
    if expected is None:
        return False
    # Only these three source strings are used below; don't serialize all
    # shape settings and enum values a second time for every visible row.
    source_values = {identifier: getattr(rule, identifier) for identifier in
                     ("block_label", "collection_group", "subcollection_group")}
    for identifier in _m_common.MIRROR_COMPARISON_EXCLUDED_PROPERTIES:
        expected.pop(identifier, None)
        actual.pop(identifier, None)
        source_values.pop(identifier, None)
    # Block Name, Collection and Subcollection are mirror-compatible when both values carry
    # opposite side tokens, or when both are the same unsided value. A sided
    # value paired with an unsided value is deliberately not a mirror pair.
    for identifier in ("block_label", "collection_group", "subcollection_group"):
        source_value = str(source_values.get(identifier, ""))
        target_value = str(actual.get(identifier, ""))
        if (identifier != "block_label" and rule.collection_tree_migrated
                and mirrored_rule.collection_tree_migrated
                and rule.parent_collection_uid == mirrored_rule.parent_collection_uid):
            expected[identifier] = target_value
            continue
        source_mirror = _m_common.mirror_side_text(source_value)
        source_is_sided = source_mirror != source_value
        target_is_sided = _m_common.mirror_side_text(target_value) != target_value
        if source_is_sided != target_is_sided:
            return False
        if source_is_sided:
            if target_value != source_mirror:
                return False
        elif target_value != source_value:
            return False
        expected[identifier] = target_value

    return actual == expected

def bone_list_draw_cache(meta_obj, rules):
    """Plain-value cache; expanding folders must not enumerate all widgets."""
    
    excluded = _m_common.MIRROR_COMPARISON_EXCLUDED_PROPERTIES | {"collection_expanded"}
    rows = []
    for item in rules:
        values = item.id_properties_ensure().to_dict()
        for field in excluded:
            values.pop(field, None)
        rows.append((item.as_pointer(), values))
    bones = meta_obj.data.edit_bones if meta_obj.mode == "EDIT" else meta_obj.data.bones
    fingerprint = (rows, tuple((bone.name, bone.get(_m_common.BONE_UID_KEY, "")) for bone in bones),
                   _m_shapes.shape_catalog_signature())
    key = meta_obj.as_pointer()
    cache = _m_common.BONE_LIST_DRAW_CACHE.get(key)
    if cache is None or cache["fingerprint"] != fingerprint:
        if len(_m_common.BONE_LIST_DRAW_CACHE) > 8:
            _m_common.BONE_LIST_DRAW_CACHE.clear()
        previous_settings = {}
        previous_rows = {}
        if cache and cache["fingerprint"][1:] == fingerprint[1:]:
            previous_rows = dict(cache["fingerprint"][0])
            previous_settings = cache["settings"]
        cache = dict(fingerprint=fingerprint, settings={}, matches={})
        previous = _m_common.SHAPE_ENUM_BATCH_CACHE
        _m_common.SHAPE_ENUM_BATCH_CACHE = {}
        try:
            for rule, (pointer, values) in zip(rules, rows):
                if not rule.is_collection_block and _m_common.flip_side_name(rule.bone_name) != rule.bone_name:
                    if previous_rows.get(pointer) == values and pointer in previous_settings:
                        cache["settings"][pointer] = previous_settings[pointer]
                    else:
                        cache["settings"][pointer] = _m_storage.serialize_bone_rule(rule)
        finally:
            _m_common.SHAPE_ENUM_BATCH_CACHE = previous
        _m_common.BONE_LIST_DRAW_CACHE[key] = cache
    return cache

def get_base_name(name):
    for prefix in (_m_common.META_PREFIX, _m_common.RIG_PREFIX):
        if name.startswith(prefix):
            return name[len(prefix):]
    return name

def make_unique_object_name(base_name):
    if base_name not in bpy.data.objects:
        return base_name

    index = 1
    while True:
        candidate = f"{base_name}.{index:03d}"
        if candidate not in bpy.data.objects:
            return candidate
        index += 1

def get_active_armature(context):
    obj = context.view_layer.objects.active
    if obj and obj.type == "ARMATURE":
        return obj
    return None

def get_context_armature(context):
    obj = getattr(context, "edit_object", None)
    if obj and obj.type == "ARMATURE":
        return obj

    obj = context.object
    if obj and obj.type == "ARMATURE":
        return obj
    return get_active_armature(context)

def shot_rig_pair_selection_key(obj):
    """Return a cheap, stable key for a selected META/RIG pair member."""
    if obj is None or obj.type != "ARMATURE":
        return ""
    try:
        pair_uid = str(obj.get(_m_common.PAIR_UID_KEY, ""))
        if pair_uid:
            return f"UID:{pair_uid}"
        source_name = str(obj.get("shot_rig_source", ""))
        target_name = str(obj.get("shot_rig_target", ""))
    except ReferenceError:
        return ""
    if source_name:
        return f"NAMES:{source_name}\0{obj.name}"
    if target_name:
        return f"NAMES:{obj.name}\0{target_name}"
    return ""

def selected_shot_rig_pair_keys(context):
    """Return the distinct META/RIG pairs represented by the selection."""
    try:
        selected_objects = context.selected_objects or ()
    except (AttributeError, ReferenceError):
        selected_objects = ()
    return {
        pair_key
        for obj in selected_objects
        if (pair_key := shot_rig_pair_selection_key(obj))
    }

def has_ambiguous_shot_rig_selection(context):
    """True when selected armatures belong to more than one rig pair."""
    return len(selected_shot_rig_pair_keys(context)) > 1

def object_is_scene_linked(obj, scene=None):
    if obj is None:
        return False
    try:
        if scene is not None:
            return obj.name in scene.objects
        return bool(obj.users_scene)
    except (AttributeError, ReferenceError):
        return False

def object_is_in_view_layer(context, obj):
    if obj is None or context is None or context.view_layer is None:
        return False
    try:
        return obj.name in context.view_layer.objects
    except (AttributeError, ReferenceError):
        return False

def ensure_object_linked_like_source(context, source_obj, obj):
    """Relink an orphaned pair member without changing its object identity."""
    if source_obj is None or obj is None:
        return False
    linked = False
    for collection in source_obj.users_collection:
        try:
            if obj.name not in collection.objects:
                collection.objects.link(obj)
            linked = True
        except (AttributeError, RuntimeError):
            continue
    if not linked:
        try:
            if obj.name not in context.scene.collection.objects:
                context.scene.collection.objects.link(obj)
            linked = True
        except (AttributeError, RuntimeError):
            pass
    return linked and object_is_scene_linked(obj, context.scene)

def active_runtime_rig(context):
    active = get_context_armature(context)
    if context.mode == "POSE" and _m_storage.rig_has_runtime_rules(active):
        return active
    return None

def direct_source_meta_for_rig(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return None
    meta_name = rig_obj.get("shot_rig_source", "")
    if not meta_name:
        return None
    meta_obj = bpy.data.objects.get(meta_name)
    if (
        meta_obj is None
        or meta_obj.type != "ARMATURE"
        or not object_is_scene_linked(meta_obj)
    ):
        return None
    target_name = meta_obj.get("shot_rig_target", "")
    same_pair_uid = (
        rig_obj.get(_m_common.PAIR_UID_KEY, "")
        and rig_obj.get(_m_common.PAIR_UID_KEY, "") == meta_obj.get(_m_common.PAIR_UID_KEY, "")
    )
    if target_name == rig_obj.name or same_pair_uid:
        return meta_obj
    return None

def current_pose_rig(context, props):
    active_rig = active_runtime_rig(context)
    if active_rig is not None:
        return active_rig
    return props.rig_object

def ensure_runtime_rules_loaded_for_active_rig(context, props):
    
    rig_obj = active_runtime_rig(context)
    if rig_obj is None:
        return False
    meta_obj = direct_source_meta_for_rig(rig_obj)
    if meta_obj is not None:
        if (
            props.meta_object == meta_obj
            and props.rig_object == rig_obj
            and _m_storage.bone_rules_loaded_for_meta(props, meta_obj)
        ):
            return False
        switch_stored_rig_context(
            props,
            meta_obj=meta_obj,
            rig_obj=rig_obj,
        )
        return True
    if (
        props.rig_object == rig_obj
        and props.bone_rules
        and props.loaded_meta_name == f"RUNTIME:{rig_obj.name}"
    ):
        return False

    scene_key = props.id_data.as_pointer()
    previous_switch_state = _m_common.IS_SWITCHING_RIG_CONTEXT
    _m_common.IS_SWITCHING_RIG_CONTEXT = True
    try:
        props.meta_object = None
        props.rig_object = rig_obj
        props.loaded_meta_name = f"RUNTIME:{rig_obj.name}"
        _m_common.LOADED_META_OBJECTS.pop(scene_key, None)
        _m_storage.load_bone_rules_from_rig(props, rig_obj, None)
    finally:
        _m_common.IS_SWITCHING_RIG_CONTEXT = previous_switch_state
    return True

def ensure_object_visible(obj):
    if obj is None:
        return
    try:
        obj.hide_set(False)
    except (AttributeError, RuntimeError):
        pass
    if hasattr(obj, "hide_viewport"):
        obj.hide_viewport = False

def show_pair_objects(meta_obj, rig_obj):
    """Keep both pair members visible while changing the active workspace."""
    ensure_object_visible(meta_obj)
    ensure_object_visible(rig_obj)

def remember_meta_work_mode(meta_obj, context_mode):
    """Persist the last editable META workspace; new META rigs default to Edit."""
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return
    mode = {
        "EDIT": "EDIT",
        "EDIT_ARMATURE": "EDIT",
        "POSE": "POSE",
    }.get(context_mode)
    if mode:
        _m_common.set_id_property(meta_obj, _m_common.META_LAST_WORK_MODE_KEY, mode)

def remembered_meta_work_mode(meta_obj):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return "EDIT"
    mode = str(meta_obj.get(_m_common.META_LAST_WORK_MODE_KEY, "EDIT"))
    return mode if mode in {"EDIT", "POSE"} else "EDIT"


# Runtime dependencies are imported after definitions to break import cycles.
from . import blocks as _m_blocks
from . import generated_ui as _m_generated_ui
from . import collections as _m_collections
from . import common as _m_common
from . import mechanics as _m_mechanics
from . import retarget as _m_retarget
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import storage as _m_storage
from . import visibility as _m_visibility
from . import weights as _m_weights

from .common import bl_info
