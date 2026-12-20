# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Serialize Bone Blocks and recover stored META and runtime RIG rules."""

import bpy
import json
import re
import uuid


def snap_link_values(rule, *, storage=False):
    fields = ("snap_controller", "snap_source")
    if storage:
        fields += ("snap_controller_uid", "snap_source_uid")
    return [{field: getattr(link, field) for field in fields} for link in rule.snap_links]


def restore_snap_links(rule, rows, mirror=False):
    rule.snap_links.clear()
    for row in rows:
        link = rule.snap_links.add()
        for field in ("snap_controller", "snap_source"):
            name = row.get(field, "")
            setattr(link, field, _m_common.mirror_side_text(name) if mirror else name)
            if not mirror and row.get(field + "_uid"):
                setattr(link, field + "_uid", row[field + "_uid"])


def serialize_bone_rule(rule):
    values = {}
    for prop in rule.bl_rna.properties:
        identifier = prop.identifier
        if identifier == "snap_links":
            values[identifier] = snap_link_values(rule)
            continue
        if identifier == "switch_parents":
            values[identifier] = _m_common.serialize_switch_parent_options(rule)
            continue
        if (identifier in _m_common.BLOCK_COPY_EXCLUDED_PROPERTIES
                or identifier in _m_rules.LEGACY_KEEP_RIG_FIELDS or prop.is_readonly):
            continue
        try:
            value = getattr(rule, identifier)
            values[identifier] = list(value) if getattr(prop, "is_array", False) else value
        except (AttributeError, TypeError, ValueError):
            continue
    if values.get("relations") and _m_rules.retired_parent_mode_only(rule):
        values["relations"] = False
    return _m_shapes.normalize_serialized_shape_values(values)


def bone_rule_copy_payload(rule, meta_obj):
    inherited_name = rule.block_label.strip() or rule.bone_name
    return {
        "values": serialize_bone_rule(rule),
        "local_enabled": rule.local_enabled,
        "dependency_state": {
            identifier: getattr(rule, identifier)
            for identifier in _m_common.BLOCK_COPY_DEPENDENCY_STATE_PROPERTIES
        },
        "source_bone": _m_shapes.resolved_rule_bone_name(meta_obj, rule),
        "source_meta": meta_obj.name if meta_obj else "",
        "source_pair_uid": (
            str(meta_obj.get(_m_common.PAIR_UID_KEY, "")) if meta_obj else ""
        ),
        "chain_name_is_inherited": (
            not rule.rig_chain_name
            or rule.rig_chain_name == rule.bone_name
            or rule.rig_chain_name == inherited_name
            or (
                rule.rig_chain_inherited_name
                and rule.rig_chain_name == rule.rig_chain_inherited_name
            )
        ),
    }

def serialize_bone_rule_storage(rule):
    values = {}
    for prop in rule.bl_rna.properties:
        identifier = prop.identifier
        if identifier == "snap_links":
            values[identifier] = snap_link_values(rule, storage=True)
            continue
        if identifier == "switch_parents":
            values[identifier] = _m_common.serialize_switch_parent_options(rule)
            continue
        if (
            (identifier in {"block_color", "generated_ui_collection_color"} and not rule.is_collection_block)
            or identifier in _m_rules.LEGACY_KEEP_RIG_FIELDS
            or identifier in {
                "rna_type",
                "list_block_name",
                "smooth_bb_angle",  # The inverse view of the stored bb_handles field.
                "switch_parent_original_display",
                "switch_parent_root_display",
            }
            or prop.is_readonly
        ):
            continue
        try:
            if identifier == "generated_ui_group_name" and rule.is_collection_block:
                # Serialize only an explicit label, not the computed display name.
                value = rule.get("_generated_ui_group_name", rule.get(identifier, ""))
            else:
                value = rule.local_enabled if identifier == "enabled" else getattr(rule, identifier)
            values[identifier] = (
                list(value)
                if getattr(prop, "is_array", False)
                else value
            )
        except (AttributeError, TypeError, ValueError):
            continue
    if values.get("relations") and _m_rules.retired_parent_mode_only(rule):
        values["relations"] = False
    return _m_shapes.normalize_serialized_shape_values(values)

def duplicated_meta_uid_owner(meta_obj, meta_uid):
    if not meta_uid:
        return None
    pair_uid = meta_obj.get(_m_common.PAIR_UID_KEY, "") if meta_obj else ""
    candidates = [
        obj
        for obj in bpy.data.objects
        if (
            obj.type == "ARMATURE"
            and obj != meta_obj
            and obj.get(_m_common.META_UID_KEY, "") == meta_uid
            and (
                not pair_uid
                or not obj.get(_m_common.PAIR_UID_KEY, "")
                or obj.get(_m_common.PAIR_UID_KEY, "") != pair_uid
            )
        )
    ]
    if not candidates:
        return None
    all_candidates = candidates + [meta_obj]
    return min(all_candidates, key=lambda obj: obj.name)

def ensure_meta_uid(meta_obj):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return ""
    meta_uid = meta_obj.get(_m_common.META_UID_KEY, "")
    pair_uid = meta_obj.get(_m_common.PAIR_UID_KEY, "")
    try:
        cache_key = meta_obj.as_pointer()
    except ReferenceError:
        return ""
    validation_signature = (meta_uid, pair_uid)
    if (
        meta_uid
        and _m_common.META_UID_VALIDATION_CACHE.get(cache_key)
        == validation_signature
    ):
        return meta_uid
    duplicate_owner = duplicated_meta_uid_owner(meta_obj, meta_uid)
    if not meta_uid or duplicate_owner not in {None, meta_obj}:
        if not _m_common.id_data_is_editable(meta_obj):
            return meta_uid
        meta_uid = uuid.uuid4().hex
        _m_common.set_id_property(meta_obj, _m_common.META_UID_KEY, meta_uid)
    _m_common.META_UID_VALIDATION_CACHE[cache_key] = (
        meta_uid,
        meta_obj.get(_m_common.PAIR_UID_KEY, ""),
    )
    return meta_uid

def rule_belongs_to_meta(rule, meta_obj):
    meta_uid = ensure_meta_uid(meta_obj)
    owner_uid = getattr(rule, "owner_meta_uid", "")
    return not owner_uid or owner_uid == meta_uid

def mark_rule_owner(rule, meta_obj):
    meta_uid = ensure_meta_uid(meta_obj)
    if meta_uid:
        rule.owner_meta_uid = meta_uid

def rules_for_meta(rules, meta_obj):
    meta_uid = ensure_meta_uid(meta_obj)
    return [
        rule
        for rule in rules
        if not getattr(rule, "owner_meta_uid", "") or rule.owner_meta_uid == meta_uid
    ]

def storage_owner_payload(meta_obj):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return {}
    meta_uid = ensure_meta_uid(meta_obj)
    return {
        "owner_pair_uid": meta_obj.get(_m_common.PAIR_UID_KEY, ""),
        "owner_meta_name": meta_obj.name,
        "owner_meta_uid": meta_uid,
    }

def objects_share_library_context(first_obj, second_obj):
    try:
        return getattr(first_obj, "library", None) == getattr(second_obj, "library", None)
    except ReferenceError:
        return False

def repair_legacy_generated_ui_dissolve(stored_rules):
    """Restore META nesting lost by the retired Generated RIG Dissolve."""
    folders = {v["collection_uid"]: v for v in stored_rules
               if isinstance(v, dict) and v.get("is_collection_block") and v.get("collection_uid")}
    dissolved = {uid for uid, values in folders.items() if values.get("generated_ui_group_dissolved")}
    if not dissolved:
        return

    def former_destinations(uid):
        path = set()
        while uid in dissolved and uid not in path:
            path.add(uid)
            values = folders[uid]
            override = values.get("generated_ui_group_parent_uid", "__META__")
            uid = values.get("parent_collection_uid", "") if override == "__META__" else override
        path.add(uid)
        return path

    destinations = {uid: former_destinations(uid) - {uid} for uid in dissolved}
    for values in stored_rules:
        if not isinstance(values, dict):
            continue
        promoted_to = destinations.get(values.get("parent_collection_uid"))
        if not promoted_to:
            continue
        fields = (
            (("generated_ui_group_parent_uid", "generated_ui_group_order"),)
            if values.get("is_collection_block") else (
                ("generated_ui_parent_uid", "generated_ui_order"),
                ("switch_parent_ui_parent_uid", "switch_parent_ui_order"),
                ("custom_properties_ui_parent_uid", "custom_properties_ui_order"),
            )
        )
        for parent, order in fields:
            if values.get(parent, "__META__") in promoted_to:
                values[parent] = "__META__"
                values[order] = -1
    for uid in dissolved:
        folders[uid]["generated_ui_group_dissolved"] = False


def bone_rule_storage_json(rules, meta_obj=None, *, runtime=False, unchanged=None):
    
    previous = _m_common.SHAPE_ENUM_BATCH_CACHE
    _m_common.SHAPE_ENUM_BATCH_CACHE = {}
    try:
        payload = {"version": _m_common.RULE_STORAGE_VERSION,
                   "rules": [unchanged[i] if unchanged and i in unchanged else serialize_bone_rule_storage(rule)
                             for i, rule in enumerate(rules)]}
        if runtime:
            for values in payload["rules"]:
                built_title = values.get("generated_ui_built_collection_title")
                if values.get("is_collection_block") and built_title:
                    values["collection_title"] = built_title
    finally:
        _m_common.SHAPE_ENUM_BATCH_CACHE = previous
    payload.update(storage_owner_payload(meta_obj))
    return json.dumps(
        payload,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )

def clone_bone_rule_payload_for_meta(raw_payload, meta_obj):
    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        payload = {}
    stored_rules = payload.get("rules", [])
    if not isinstance(stored_rules, list):
        stored_rules = []
    cloned_payload = dict(payload)
    cloned_payload["version"] = _m_common.RULE_STORAGE_VERSION
    cloned_payload["rules"] = stored_rules
    cloned_payload.update(storage_owner_payload(meta_obj))
    return json.dumps(
        cloned_payload,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )

def runtime_names_to_string(names):
    return "\n".join(name for name in names if name)

def runtime_names_from_string(value):
    return [name for name in str(value or "").splitlines() if name]

def payload_owner_matches_meta(raw_payload, meta_obj, allow_legacy=True):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return False
    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    owner_pair_uid = payload.get("owner_pair_uid")
    owner_meta_name = payload.get("owner_meta_name")
    owner_meta_uid = payload.get("owner_meta_uid")
    if owner_pair_uid is None and owner_meta_name is None and owner_meta_uid is None:
        return allow_legacy
    meta_uid = ensure_meta_uid(meta_obj)
    if owner_meta_uid:
        if owner_meta_uid != meta_uid:
            return False
        pair_uid = meta_obj.get(_m_common.PAIR_UID_KEY, "")
        if owner_pair_uid and pair_uid and owner_pair_uid != pair_uid:
            return False
        return True
    pair_uid = meta_obj.get(_m_common.PAIR_UID_KEY, "")
    if owner_pair_uid and owner_pair_uid != pair_uid:
        return False
    if owner_meta_name and owner_meta_name != meta_obj.name:
        return False
    return True

def payload_has_owner(raw_payload):
    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    return (
        "owner_pair_uid" in payload
        or "owner_meta_name" in payload
        or "owner_meta_uid" in payload
    )

def payload_rule_signature(raw_payload):
    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    comparable = {
        key: value
        for key, value in payload.items()
        if key not in {"owner_pair_uid", "owner_meta_name", "owner_meta_uid"}
    }
    return json.dumps(
        comparable,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )

def legacy_payload_canonical_meta(raw_payload):
    if not raw_payload or payload_has_owner(raw_payload):
        return None
    signature = payload_rule_signature(raw_payload)
    if not signature:
        return None
    candidates = [
        obj
        for obj in bpy.data.objects
        if (
            obj.type == "ARMATURE"
            and payload_rule_signature(
                obj.get(_m_common.RULE_STORAGE_KEY, "")
            )
            == signature
            and _m_pairing.linked_rig_for_meta(obj) is not None
        )
    ]
    if len(candidates) <= 1:
        return candidates[0] if candidates else None
    return min(candidates, key=lambda obj: obj.name)

def legacy_payload_allowed_for_meta(raw_payload, meta_obj):
    canonical_meta = legacy_payload_canonical_meta(raw_payload)
    return canonical_meta is None or canonical_meta == meta_obj

def stored_bone_rule_count(meta_obj):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return 0
    raw_payload = meta_obj.get(_m_common.RULE_STORAGE_KEY, "")
    return bone_rule_payload_count(raw_payload)

def meta_bone_rules_empty_confirmed(meta_obj):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return False
    return (
        stored_bone_rule_count(meta_obj) == 0
        and bool(meta_obj.get(_m_common.RULE_STORAGE_EMPTY_CONFIRMED_KEY, False))
    )

def bone_rule_payload_count(raw_payload):
    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return 0
    rules = payload.get("rules", [])
    return len(rules) if isinstance(rules, list) else 0

def backup_bone_rule_payload(meta_obj, payload, clear_empty=False):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return
    if bone_rule_payload_count(payload) > 0:
        _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_BACKUP_KEY, payload)
        _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_EMPTY_CONFIRMED_KEY, False)
    elif clear_empty:
        _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_BACKUP_KEY, payload)
        _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_EMPTY_CONFIRMED_KEY, True)

def meta_rule_cache_key(meta_obj):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return ""
    try:
        return f"ptr:{meta_obj.as_pointer()}:{meta_obj.name}"
    except ReferenceError:
        return ""

def cache_bone_rule_payload(meta_obj, payload):
    cache_key = meta_rule_cache_key(meta_obj)
    if cache_key:
        _m_common.RULE_STORAGE_CACHE[cache_key] = payload

def clear_bone_rule_payload_cache(meta_obj):
    cache_key = meta_rule_cache_key(meta_obj)
    if cache_key:
        _m_common.RULE_STORAGE_CACHE.pop(cache_key, None)
    try:
        _m_common.RULE_STORAGE_SIGNATURES.pop(meta_obj.as_pointer(), None)
        _m_common.RULE_STORAGE_INPUTS.pop(meta_obj.as_pointer(), None)
        _m_common.RULE_SYNC_SIGNATURES.pop(meta_obj.data.as_pointer(), None)
    except (AttributeError, ReferenceError):
        pass

def cached_bone_rule_payload(meta_obj):
    cache_key = meta_rule_cache_key(meta_obj)
    return _m_common.RULE_STORAGE_CACHE.get(cache_key, "") if cache_key else ""

def bone_rules_belong_to_meta(props, meta_obj):
    try:
        valid_meta = meta_obj is not None and meta_obj.type == "ARMATURE"
    except ReferenceError:
        return False
    if not valid_meta:
        return False

    loaded_meta = _m_common.LOADED_META_OBJECTS.get(props.id_data.as_pointer())
    if loaded_meta is not None:
        return loaded_meta == meta_obj

    if props.meta_object != meta_obj:
        return False
    loaded_name = getattr(props, "loaded_meta_name", "")
    if loaded_name and loaded_name != meta_obj.name:
        return False
    return True

def bone_rules_loaded_for_meta(props, meta_obj):
    try:
        valid_meta = meta_obj is not None and meta_obj.type == "ARMATURE"
    except ReferenceError:
        return False
    if not valid_meta:
        return False
    loaded_meta = _m_common.LOADED_META_OBJECTS.get(props.id_data.as_pointer())
    if loaded_meta is not None:
        return loaded_meta == meta_obj
    return (
        props.meta_object == meta_obj
        and getattr(props, "loaded_meta_name", "") == meta_obj.name
    )

def ensure_bone_rules_loaded_for_meta(props, meta_obj, rig_obj=None):
    if bone_rules_loaded_for_meta(props, meta_obj):
        if rig_obj is not None and props.rig_object != rig_obj:
            
            previous_switch_state = _m_common.IS_SWITCHING_RIG_CONTEXT
            _m_common.IS_SWITCHING_RIG_CONTEXT = True
            try:
                props.rig_object = rig_obj
            finally:
                _m_common.IS_SWITCHING_RIG_CONTEXT = previous_switch_state
        return False

    _m_pairing.switch_stored_rig_context(
        props,
        meta_obj=meta_obj,
        rig_obj=rig_obj,
        resolve_linked_rig=rig_obj is None,
    )
    return True

def sync_meta_bone_collections(meta_obj, rules):
    """Organize META by block ownership; preserve unrelated named collections."""
    data = meta_obj.data
    in_edit = meta_obj.mode == 'EDIT'
    bones = data.edit_bones if in_edit else data.bones

    def collection_signature():
        if in_edit:
            # Collection.bones is not available while editing an Armature.
            members = {}
            for bone in bones:
                for collection in bone.collections:
                    members.setdefault(collection.name, []).append(bone.name)
            return [(c.name, c.parent.name if c.parent else "", tuple(members.get(c.name, ())))
                    for c in data.collections_all]
        return [(c.name, c.parent.name if c.parent else "", tuple(b.name for b in c.bones))
                for c in data.collections_all]

    signature = ([(bone.name, bone.parent.name if bone.parent else "") for bone in bones],
                 [(rule.bone_name, rule.local_enabled, rule.is_collection_block, rule.collection_uid,
                   rule.parent_collection_uid, rule.collection_title, rule.block_label,
                   rule.collection_group, rule.subcollection_group) for rule in rules],
                 collection_signature())
    cache_key = data.as_pointer()
    if _m_common.META_COLLECTION_SYNC_CACHE.get(cache_key) == signature:
        return
    direct = {r.bone_name: r for r in rules if r.enabled and r.bone_name}
    managed_key = 'shot_rig_meta_collection_path'
    collections = data.collections_all
    managed = {c.get(managed_key): c for c in collections if c.get(managed_key)}
    used = set()

    def ensure(path, name, parent=None):
        collection = managed.get(path)
        if collection is None:
            collection = data.collections.new(name, parent=parent)
            collection[managed_key] = path
            managed[path] = collection
        elif collection.parent != parent:
            collection.parent = parent
        used.add(path)
        return collection

    for bone in bones:
        owner = bone
        while owner is not None and owner.name not in direct:
            owner = owner.parent
        rule = direct.get(owner.name) if owner else None
        group = (rule.collection_group.strip() or rule.block_label.strip() or rule.bone_name) if rule else 'Unassigned'
        sub = rule.subcollection_group.strip() if rule else ''
        ancestors = _m_blocks.collection_block_ancestors(rule, rules) if rule else []
        if ancestors:
            destination = None
            for folder in reversed(ancestors):
                destination = ensure("collection-block/" + folder.collection_uid,
                                     folder.collection_title, destination)
                if destination.name != folder.collection_title:
                    destination.name = folder.collection_title
        else:
            root = ensure(group, group)
            destination = ensure(group + '/' + sub, sub, root) if sub else root
        if destination not in list(bone.collections):
            destination.assign(bone)
        for old in list(bone.collections):
            if old == destination:
                continue
            if old.get(managed_key) or re.fullmatch(r'Layer \d+', old.name):
                old.unassign(bone)
    occupied = {c.as_pointer() for bone in bones for c in bone.collections}
    for collection in list(data.collections_all)[::-1]:
        path = collection.get(managed_key)
        if path and path not in used:
            data.collections.remove(collection)
        elif re.fullmatch(r'Layer \d+', collection.name) and collection.as_pointer() not in occupied:
            data.collections.remove(collection)
    # Re-read membership after reconciliation, so a layout-only save is cheap.
    signature = (signature[0], signature[1], collection_signature())
    if len(_m_common.META_COLLECTION_SYNC_CACHE) > 16:
        _m_common.META_COLLECTION_SYNC_CACHE.clear()
    _m_common.META_COLLECTION_SYNC_CACHE[cache_key] = signature

def rule_storage_inputs(meta_obj, rules):
    # Native IDProperty snapshots include arrays and nested switch parents.
    # Unlike serializing RNA fields they do not call dynamic Enum callbacks.
    return (storage_owner_payload(meta_obj), _m_shapes.shape_catalog_signature(),
            [rule.id_properties_ensure().to_dict() for rule in rules])


def save_bone_rules_to_meta(props, meta_obj=None, force=False, sync_collections=True):
    if _m_common.IS_UNDOING_SHOT_RIG:
        return False
    meta_obj = meta_obj or props.meta_object
    if not bone_rules_belong_to_meta(props, meta_obj):
        return False
    if not _m_common.id_data_is_editable(meta_obj):
        return False
    cache_key = meta_obj.as_pointer()
    previous = _m_common.RULE_STORAGE_INPUTS.get(cache_key)
    last_payload = _m_common.RULE_STORAGE_SIGNATURES.get(cache_key)
    reusable = (not force and previous and last_payload
                and last_payload == meta_obj.get(_m_common.RULE_STORAGE_KEY, ""))
    if reusable and previous == rule_storage_inputs(meta_obj, props.bone_rules):
        return False
    _m_blocks.migrate_collection_blocks(meta_obj, props.bone_rules)
    _m_common.mark_shot_rig_id_properties_overridable(meta_obj)
    owned_rules = rules_for_meta(props.bone_rules, meta_obj)

    if (
        not force
        and not owned_rules
        and stored_bone_rule_count(meta_obj) > 0
    ):
        return False

    for rule in owned_rules:
        mark_rule_owner(rule, meta_obj)
    inputs = rule_storage_inputs(meta_obj, props.bone_rules)
    unchanged = {}
    if reusable and previous[:2] == inputs[:2] and len(owned_rules) == len(inputs[2]) == len(previous[2]):
        # A folder may open automatically when selecting a bone. Only redo
        # RNA/enum conversion for changed rows of this exact normalized list.
        rows = json.loads(last_payload)["rules"]
        if len(rows) == len(owned_rules):
            unchanged = {i: rows[i] for i, values in enumerate(inputs[2]) if values == previous[2][i]}
    payload = bone_rule_storage_json(owned_rules, meta_obj, unchanged=unchanged)
    if force and not owned_rules:
        clear_bone_rule_payload_cache(meta_obj)
    _m_common.RULE_STORAGE_INPUTS[cache_key] = inputs
    if (
        not force
        and _m_common.RULE_STORAGE_SIGNATURES.get(cache_key) == payload
        and meta_obj.get(_m_common.RULE_STORAGE_KEY, "") == payload
    ):
        return False

    _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_KEY, payload)
    _m_common.RULE_STORAGE_SIGNATURES[cache_key] = payload
    cache_bone_rule_payload(meta_obj, payload)
    backup_bone_rule_payload(meta_obj, payload, clear_empty=force)
    if sync_collections:
        sync_meta_bone_collections(meta_obj, owned_rules)
    return True

def apply_stored_bone_rule_values(
    rule,
    stored_values,
    shape_collection_ready_cache=None,
):
    stored_values = dict(stored_values)
    _m_rules.migrate_keep_rig_payload(stored_values)
    _m_rules.discard_retired_parent_mode(stored_values)
    deferred_shape_values = {}
    deferred_switch_parents = None
    for identifier, value in stored_values.items():
        if identifier == "snap_links":
            restore_snap_links(rule, value)
            continue
        if identifier == "rna_type" or (
            identifier == "block_color" and not stored_values.get("is_collection_block")
        ):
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
        if identifier == "ik_fk_blend":
            value = _m_common.clamp_factor(value)
        try:
            setattr(rule, identifier, value)
        except (AttributeError, TypeError, ValueError):
            continue

    if deferred_switch_parents is not None:
        rule.switch_parents.clear()
        for stored_parent in deferred_switch_parents:
            if not isinstance(stored_parent, dict):
                continue
            item = rule.switch_parents.add()
            item.bone_name = str(stored_parent.get("bone_name", ""))
            item.bone_uid = str(stored_parent.get("bone_uid", ""))

    requested_shape_collection = deferred_shape_values.get(
        "shape_collection",
        getattr(rule, "shape_collection", "__NONE__"),
    )
    requested_shape_names = [
        value
        for identifier, value in deferred_shape_values.items()
        if identifier.endswith("_shape_object")
    ]
    if requested_shape_collection and requested_shape_collection != "__NONE__":
        # Loading stored UI state must not re-import widgets.blend for every
        # Bone Block. Resolve the already available collection first; only a
        # genuinely missing collection needs the library synchronization.
        shape_collection = _m_shapes.resolve_shape_collection_name(
            requested_shape_collection,
            requested_shape_names,
        )
        if shape_collection == "__NONE__":
            ready_cache = shape_collection_ready_cache
            cache_key = _m_shapes.datablock_base_name(requested_shape_collection)
            if ready_cache is not None and cache_key in ready_cache:
                collection_ready = ready_cache[cache_key]
            else:
                collection_ready = _m_shapes.ensure_shape_collection_ready(
                    bpy.context.scene,
                    requested_shape_collection,
                )
                if ready_cache is not None:
                    ready_cache[cache_key] = collection_ready
            if collection_ready:
                shape_collection = _m_shapes.resolve_shape_collection_name(
                    requested_shape_collection,
                    requested_shape_names,
                )

        if shape_collection != "__NONE__":
            try:
                rule.shape_collection = shape_collection
            except (AttributeError, TypeError, ValueError):
                rule.shape_collection = "__NONE__"
        else:
            rule.shape_collection = "__NONE__"
    elif "shape_collection" in deferred_shape_values:
        rule.shape_collection = "__NONE__"

    for identifier, value in deferred_shape_values.items():
        if identifier == "shape_collection":
            continue
        resolved_shape_name = _m_shapes.resolve_shape_object_name(
            rule.shape_collection,
            value,
        )
        try:
            setattr(rule, identifier, resolved_shape_name)
        except (AttributeError, TypeError, ValueError):
            continue

    if "subdivide_weights" not in stored_values and rule.subdivide > 0:
        rule.subdivide_weights = True
    rule.subdivide_weights_threshold_active = rule.subdivide > 0

    _m_rules.normalize_target_system_exclusion(rule)
    _m_rules.normalize_relations(rule)

def load_bone_rules_from_meta(props, meta_obj):
    
    props.bone_rules.clear()
    props.active_rule_index = -1
    props.active_meta_bone_name = ""
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return 0

    can_write_meta = _m_common.id_data_is_editable(meta_obj)
    if can_write_meta:
        _m_common.mark_shot_rig_id_properties_overridable(meta_obj)
    raw_payload = meta_obj.get(_m_common.RULE_STORAGE_KEY, "")
    cached_payload = cached_bone_rule_payload(meta_obj)
    backup_payload = meta_obj.get(_m_common.RULE_STORAGE_BACKUP_KEY, "")
    if (
        bone_rule_payload_count(raw_payload) > 0
        and not payload_owner_matches_meta(
            raw_payload,
            meta_obj,
            allow_legacy=True,
        )
    ):
        raw_payload = ""
        empty_payload = bone_rule_storage_json([], meta_obj)
        if can_write_meta:
            _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_KEY, empty_payload)
            _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_BACKUP_KEY, empty_payload)
            _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_EMPTY_CONFIRMED_KEY, True)
    if (
        bone_rule_payload_count(raw_payload) > 0
        and not payload_has_owner(raw_payload)
        and not legacy_payload_allowed_for_meta(raw_payload, meta_obj)
    ):
        raw_payload = ""
        empty_payload = bone_rule_storage_json([], meta_obj)
        if can_write_meta:
            _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_KEY, empty_payload)
            _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_BACKUP_KEY, empty_payload)
            _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_EMPTY_CONFIRMED_KEY, True)
    empty_confirmed = bool(
        meta_obj.get(_m_common.RULE_STORAGE_EMPTY_CONFIRMED_KEY, False)
    )
    if bone_rule_payload_count(raw_payload) == 0 and not empty_confirmed:
        if (
            bone_rule_payload_count(cached_payload) > 0
            and payload_owner_matches_meta(
                cached_payload,
                meta_obj,
                allow_legacy=False,
            )
        ):
            raw_payload = cached_payload
            if can_write_meta:
                _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_KEY, cached_payload)
        elif (
            bone_rule_payload_count(backup_payload) > 0
            and payload_owner_matches_meta(
                backup_payload,
                meta_obj,
                allow_legacy=False,
            )
        ):
            raw_payload = backup_payload
            if can_write_meta:
                _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_KEY, backup_payload)
    elif (
        not raw_payload
        and cached_payload
        and payload_owner_matches_meta(
            cached_payload,
            meta_obj,
            allow_legacy=False,
        )
    ):
        raw_payload = cached_payload
        if can_write_meta:
            _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_KEY, cached_payload)
    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        payload = {}
    stored_rules = payload.get("rules", [])
    if not isinstance(stored_rules, list):
        stored_rules = []

    repair_legacy_generated_ui_dissolve(stored_rules)
    previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    shape_collection_ready_cache = {}
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        for stored_values in stored_rules:
            if not isinstance(stored_values, dict):
                continue
            rule = props.bone_rules.add()
            apply_stored_bone_rule_values(
                rule,
                stored_values,
                shape_collection_ready_cache,
            )
            mark_rule_owner(rule, meta_obj)
            old_color = stored_values.get("block_color", "DEFAULT")
            if (not rule.is_collection_block and old_color != "DEFAULT" and can_write_meta
                    and _m_common.id_data_is_editable(meta_obj.data)):
                bone = _m_shapes.find_bone_by_name(meta_obj, _m_shapes.resolved_rule_bone_name(meta_obj, rule))
                # Only undo the palette written by the old Block Color action.
                if bone and bone.color.palette == old_color:
                    _m_rules.set_meta_bone_rule_color(meta_obj, rule)
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state

    _m_rules.sync_rule_references(meta_obj, props.bone_rules)
    if props.meta_object == meta_obj:
        from . import snap_mapping
        snap_mapping.migrate(meta_obj, props.rig_object, props.bone_rules)
    _m_common.RULE_SYNC_SIGNATURES[meta_obj.data.as_pointer()] = _m_handlers.rule_sync_signature(
        meta_obj, props.bone_rules,
    )
    _m_rules.sync_pole_target_search_items(props, meta_obj)
    normalized_payload = bone_rule_storage_json(props.bone_rules, meta_obj)
    if can_write_meta and meta_obj.get(_m_common.RULE_STORAGE_KEY, "") != normalized_payload:
        _m_common.set_id_property(meta_obj, _m_common.RULE_STORAGE_KEY, normalized_payload)
    _m_common.RULE_STORAGE_SIGNATURES[meta_obj.as_pointer()] = normalized_payload
    _m_common.RULE_STORAGE_INPUTS[meta_obj.as_pointer()] = rule_storage_inputs(meta_obj, props.bone_rules)
    cache_bone_rule_payload(
        meta_obj,
        normalized_payload,
    )
    if can_write_meta:
        backup_bone_rule_payload(
            meta_obj,
            normalized_payload,
        )
    return len(props.bone_rules)

def load_bone_rules_from_payload(props, raw_payload, owner_meta=None):
    
    props.bone_rules.clear()
    props.active_rule_index = -1
    props.active_meta_bone_name = ""

    try:
        payload = json.loads(raw_payload) if raw_payload else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        payload = {}
    stored_rules = payload.get("rules", [])
    if not isinstance(stored_rules, list):
        return 0

    repair_legacy_generated_ui_dissolve(stored_rules)
    previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    shape_collection_ready_cache = {}
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        for stored_values in stored_rules:
            if not isinstance(stored_values, dict):
                continue
            rule = props.bone_rules.add()
            apply_stored_bone_rule_values(
                rule,
                stored_values,
                shape_collection_ready_cache,
            )
            if owner_meta is not None:
                mark_rule_owner(rule, owner_meta)
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state

    if owner_meta is not None:
        _m_rules.sync_rule_references(owner_meta, props.bone_rules)
        _m_rules.sync_pole_target_search_items(props, owner_meta)
    return len(props.bone_rules)

def load_bone_rules_from_rig(props, rig_obj, owner_meta=None):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return 0
    raw_payload = runtime_rule_payload_from_rig(rig_obj)
    if not raw_payload:
        raw_payload = rig_obj.get(_m_common.RULE_STORAGE_KEY, "")
    return load_bone_rules_from_payload(props, raw_payload, owner_meta)

def runtime_rule_payload_from_rig(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return ""
    payload = rig_obj.get(_m_common.RIG_RUNTIME_RULE_STORAGE_KEY, "")
    if payload:
        return payload
    rig_data = getattr(rig_obj, "data", None)
    if rig_data is not None:
        return rig_data.get(_m_common.RIG_RUNTIME_RULE_STORAGE_KEY, "")
    return ""

def rig_has_runtime_rules(rig_obj):
    # The generator writes a nonempty JSON document or removes the key.
    # Avoid copying that entire document on each poll and frame callback.
    return (
        rig_obj is not None
        and rig_obj.type == "ARMATURE"
        and (_m_common.RIG_RUNTIME_RULE_STORAGE_KEY in rig_obj
             or _m_common.RIG_RUNTIME_RULE_STORAGE_KEY in rig_obj.data)
    )

def prepare_runtime_rule_chains(meta_obj, rules):
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return
    initialized_groups = set()
    for rule in rules:
        collection_name = str(
            getattr(rule, "collection_group", "") or ""
        ).strip()
        if collection_name and collection_name not in initialized_groups:
            if not str(
                getattr(rule, "generated_ui_group_name", "") or ""
            ).strip():
                rule.generated_ui_group_name = collection_name
            initialized_groups.add(collection_name)
        if not rule.enabled:
            rule.runtime_ik_chain = ""
            rule.runtime_follow_chain = ""
            continue
        if rule.fk and (rule.ik or rule.spline_ik) and not rule.target:
            rule.runtime_ik_chain = runtime_names_to_string(
                _m_visibility.rule_ik_chain_names(meta_obj, rule, rules)
            )
            rule.runtime_follow_chain = runtime_names_to_string(
                _m_posing.ik_follow_chain_names(meta_obj, rule, rules)
            )
        else:
            rule.runtime_ik_chain = ""
            rule.runtime_follow_chain = ""

def save_runtime_rules_to_rig(rig_obj, rules, meta_obj=None):
    
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return False
    previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        # Read the live RIG values instead of overwriting them with the META
        # copy when saving settings during a fast refresh or UI edit.
        for rule in rules:
            if _m_visibility.rule_uses_system_switch_property(rule):
                property_key = _m_visibility.ik_fk_property_key(rule)
                if property_key in rig_obj:
                    try:
                        rule.ik_fk_blend = _m_common.clamp_factor(rig_obj.get(property_key, 0.0))
                    except (TypeError, ValueError):
                        pass
            if _m_visibility.rule_uses_stretch_property(rule):
                stretch_key = _m_visibility.stretch_property_key(rule)
                if stretch_key in rig_obj:
                    rule.stretch_ik = bool(rig_obj[stretch_key])
                else:
                    _m_common.set_id_property(rig_obj, stretch_key, bool(rule.stretch_ik))
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state
    payload = bone_rule_storage_json(rules, meta_obj, runtime=True)
    object_saved = _m_common.set_id_property(rig_obj, _m_common.RIG_RUNTIME_RULE_STORAGE_KEY, payload)
    data_saved = _m_common.set_id_property(rig_obj.data, _m_common.RIG_RUNTIME_RULE_STORAGE_KEY, payload)
    return object_saved or data_saved


# Runtime dependencies are imported after definitions to break import cycles.
from . import blocks as _m_blocks
from . import common as _m_common
from . import handlers as _m_handlers
from . import pairing as _m_pairing
from . import posing as _m_posing
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import visibility as _m_visibility

from .common import bl_info
