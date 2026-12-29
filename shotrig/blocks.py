# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig blocks."""

import bpy
import json
import math
import uuid
from . import common as _m_common
from . import handlers as _m_handlers
from . import localization as _m_localization
from . import pairing as _m_pairing
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import visibility as _m_visibility

class ShotRigPoleTargetSearchItem(bpy.types.PropertyGroup):
    pass

class ShotRigSwitchParentOption(bpy.types.PropertyGroup):
    bone_name: bpy.props.StringProperty(
        name="Parent",
        description="META bone used as an additional parent",
        update=_m_rules.update_switch_parent_option,
    )
    bone_uid: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )

def collection_block_ancestors(rule, rules):
    if not rule.parent_collection_uid:
        return []
    folders = {item.collection_uid: item for item in rules if item.is_collection_block}
    result = []
    uid = rule.parent_collection_uid
    seen = set()
    while uid in folders and uid not in seen:
        seen.add(uid)
        folder = folders[uid]
        result.append(folder)
        uid = folder.parent_collection_uid
    return result

def bone_rename_skin_plan(meta, rig, old_name, name):
    """Plan exact, pair-scoped group/DEF renames before modifying any data."""
    group_map = {old_name: name}
    deform_map = {}
    segments = _m_weights.rig_deform_segment_map(rig).get(old_name, ()) if rig else ()
    if not segments and rig and _m_shapes.find_bone_by_name(rig, _m_common.DEF_PREFIX + old_name):
        segments = (_m_common.DEF_PREFIX + old_name,)
    for index, source in enumerate(segments):
        destination = _m_common.generated_segment_bone_name(_m_common.DEF_PREFIX, name, index, len(segments))
        deform_map[source] = destination
        group_map[source] = destination
        if source.startswith(_m_common.DEF_PREFIX):
            group_map[source[len(_m_common.DEF_PREFIX):]] = destination[len(_m_common.DEF_PREFIX):]
    meshes = [obj for obj in bpy.data.objects if obj.type == "MESH"
              and _m_weights.mesh_uses_armature_pair(obj, meta, rig)]
    pair_uid = str(meta.get(_m_common.PAIR_UID_KEY, ""))
    for mesh in meshes:
        _payload, entry = _m_weights.pair_vertex_group_entry(mesh, pair_uid)
        for binding in (entry or {}).get("bindings", ()):
            if not isinstance(binding, dict) or binding.get("source") != old_name:
                continue
            source = binding.get("meta", "")
            destination = deform_map.get(binding.get("rig", ""), "")
            if source and destination.startswith(_m_common.DEF_PREFIX):
                group_map[source] = destination[len(_m_common.DEF_PREFIX):]
    for source, destination in group_map.items():
        if len(destination.encode("utf-8")) > 63:
            raise ValueError("The new name is too long for its generated deform bones.")
        for mesh in meshes:
            group = mesh.vertex_groups.get(source)
            if group is None or source == destination:
                continue
            if not _m_common.id_data_is_editable(mesh) or _m_common.id_data_is_library_linked(mesh.data):
                raise ValueError(f"{mesh.name}: skin data is read-only; rename was cancelled.")
            conflict = mesh.vertex_groups.get(destination)
            if conflict is not None and conflict != group:
                raise ValueError(f"{mesh.name}: Vertex Group {destination} already exists; rename was cancelled.")
    for source, destination in deform_map.items():
        bone = _m_shapes.find_bone_by_name(rig, source)
        if bone is None:
            continue
        if not _m_common.id_data_is_editable(rig) or not _m_common.id_data_is_editable(rig.data):
            raise ValueError("Generated deform bones are read-only; rename was cancelled.")
        conflict = _m_shapes.find_bone_by_name(rig, destination)
        if conflict is not None and conflict != bone:
            raise ValueError(f"RIG bone {destination} already exists; rename was cancelled.")
    return meshes, group_map, deform_map

def apply_bone_rename_skin(meta, rig, old_name, name, plan):
    """Keep weights, subdivision proxies and Switch/Generate aliases consistent."""
    
    meshes, group_map, deform_map = plan
    pair_uid = str(meta.get(_m_common.PAIR_UID_KEY, ""))
    if rig:
        for source, destination in deform_map.items():
            bone = _m_shapes.find_bone_by_name(rig, source)
            if bone is not None:
                bone.name = destination
    for mesh in meshes:
        # Blender may already have renamed a group bound directly to META.
        for source, destination in group_map.items():
            group = mesh.vertex_groups.get(source)
            if group is not None and source != destination:
                group.name = destination
        _m_weights.remap_mesh_vertex_group_references(mesh, group_map)
        if not _m_common.id_data_is_editable(mesh):
            continue
        state = _m_weights.load_mesh_subdivide_weight_state(mesh)
        updated_state = {
            name if source == old_name else source:
                [deform_map.get(item, group_map.get(item, item)) for item in groups]
            for source, groups in state.items()
        }
        if updated_state != state:
            _m_common.set_id_property(mesh, _m_common.MESH_SUBDIVIDE_WEIGHT_GROUPS_KEY, json.dumps(updated_state))
        payload, entry = _m_weights.pair_vertex_group_entry(mesh, pair_uid)
        if entry is not None:
            for binding in entry.get("bindings", ()):
                if not isinstance(binding, dict):
                    continue
                if binding.get("source") == old_name:
                    binding["source"] = name
                binding["meta"] = group_map.get(binding.get("meta", ""), binding.get("meta", ""))
                binding["rig"] = deform_map.get(binding.get("rig", ""), binding.get("rig", ""))
            if "subdivide_proxies" in entry:
                entry["subdivide_proxies"] = [group_map.get(item, item)
                                               for item in entry["subdivide_proxies"]]
            _m_weights.save_mesh_vertex_group_bindings(mesh, payload)
    # Blender repairs native constraint/driver targets, but not our RNA strings.
    # Do not rebuild constraints while only repairing these recorded names.
    previous_retarget_sync = _m_common.IS_SYNCING_RETARGET_RULE
    _m_common.IS_SYNCING_RETARGET_RULE = True
    try:
        for owner in bpy.data.objects:
            if owner.type != "ARMATURE" or not _m_common.id_data_is_editable(owner):
                continue
            owner_map = {old_name: name} if owner == meta else (deform_map if owner == rig else {})
            for kind, target_property in (("ORIENTATION", "shot_rig_orientation_target"),
                                           ("RETARGET", "shot_rig_retarget_target")):
                target = getattr(owner, target_property, None)
                target_map = {old_name: name} if target == meta else (deform_map if target == rig else {})
                for mapping in _m_retarget.mapping_rules(owner, kind):
                    if mapping.owner_bone in owner_map:
                        mapping.owner_bone = owner_map[mapping.owner_bone]
                    if mapping.target_bone in target_map:
                        mapping.target_bone = target_map[mapping.target_bone]
    finally:
        _m_common.IS_SYNCING_RETARGET_RULE = previous_retarget_sync
    if rig is None:
        return
    for key in (_m_common.RIG_DRIVER_BONE_MAP_KEY, _m_common.RIG_DEFORM_SEGMENT_MAP_KEY, _m_common.RIG_ORG_SEGMENT_MAP_KEY):
        try:
            payload = json.loads(str(rig.get(key, "{}")))
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        updated = {
            name if source == old_name else source:
                ([deform_map.get(item, item) for item in destination]
                 if isinstance(destination, list) else deform_map.get(destination, destination))
            for source, destination in payload.items()
        }
        if updated != payload:
            _m_common.set_id_property(rig, key, json.dumps(updated))
    try:
        bindings = json.loads(str(rig.get(_m_drivers.SHAPE_KEY_DRIVER_BINDINGS_KEY, "[]")))
    except (TypeError, ValueError):
        bindings = []
    if isinstance(bindings, list):
        for binding in bindings:
            if not isinstance(binding, dict):
                continue
            if binding.get("meta_bone") == old_name:
                binding["meta_bone"] = name
            binding["meta_path"] = _m_drivers.remap_pose_bone_path(binding.get("meta_path", ""), {old_name: name})
            binding["rig_bone"] = deform_map.get(binding.get("rig_bone", ""), binding.get("rig_bone", ""))
            binding["rig_path"] = _m_drivers.remap_pose_bone_path(binding.get("rig_path", ""), deform_map)
        if bindings:
            _m_common.set_id_property(rig, _m_drivers.SHAPE_KEY_DRIVER_BINDINGS_KEY, json.dumps(bindings))

def rename_bone_block_from_list(rule, value):
    """An explicit list edit renames the META bone, never a generated control."""
    
    if _m_common.IS_UNDOING_SHOT_RIG:
        return
    name = str(value).strip()
    props = getattr(rule.id_data, "shot_rig_props", None)
    meta = props.meta_object if props else None
    if not name or meta is None or rule.is_collection_block:
        return
    bone = _m_shapes.resolve_rule_bone(meta, rule)
    if bone is None or not _m_common.id_data_is_editable(meta):
        return
    old_name = bone.name
    conflict = _m_shapes.find_bone_by_name(meta, name)
    if conflict is not None and conflict != bone:
        _m_common.set_status(bpy.context, f"A META bone named {name} already exists.", True)
        return
    rig = props.rig_object
    try:
        skin_plan = bone_rename_skin_plan(meta, rig, old_name, name) if name != old_name else None
    except ValueError as error:
        _m_common.set_status(bpy.context, str(error), True)
        return
    previous_sync = _m_common.IS_SYNCING_RULE_NAMES
    previous_dependencies = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_SYNCING_RULE_NAMES = _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        old_label = rule.block_label
        bone.name = name
        name = bone.name
        rule.bone_name = name
        rule.bone_uid = _m_shapes.ensure_unique_bone_uid(meta, bone)
        rule.block_label = name
        for identifier in ("rig_chain_name", "rig_chain_inherited_name", "switch_parent_ui_name"):
            if getattr(rule, identifier, "") in {"", old_name, old_label}:
                setattr(rule, identifier, name)
        props.active_meta_bone_name = name
        if skin_plan is not None:
            apply_bone_rename_skin(meta, rig, old_name, name, skin_plan)
            for other in props.bone_rules:
                for field in ("ik_pole_bone", "ik_pole_reference", "switch_parent_primary_name",
                              *_m_common.SNAP_REFERENCE_FIELDS):
                    if getattr(other, field, "") == old_name:
                        setattr(other, field, name)
        _m_shapes.sync_rule_bone_names(meta, props.bone_rules)
        _m_storage.save_bone_rules_to_meta(props, meta, force=True)
    finally:
        _m_common.IS_SYNCING_RULE_NAMES = previous_sync
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependencies
    redraw_view3d_areas(bpy.context)

def collection_block_rules(rule):
    props = getattr(rule.id_data, "shot_rig_props", None)
    return props.bone_rules if props is not None else ()

def collection_block_effective_enabled(rule):
    if rule.is_collection_block or not rule.get("_local_enabled", True):
        return False
    return all(folder.local_enabled for folder in
               collection_block_ancestors(rule, collection_block_rules(rule)))

def update_block_local_enabled(self, context):
    # Keep the checkbox responsive. Persistence is handled by the existing
    # storage timer; never rebuild META collections or serialize all rules
    # inside this UI callback.
    if (_m_common.IS_UNDOING_SHOT_RIG or _m_common.IS_UPDATING_RULE_DEPENDENCIES
            or _m_common.IS_SWITCHING_RIG_CONTEXT):
        return
    redraw_view3d_areas(context)

def collection_block_name_changed(self, context):
    if _m_common.IS_UNDOING_SHOT_RIG:
        return
    props = getattr(context.scene, "shot_rig_props", None)
    if props is None or not self.is_collection_block:
        return
    title = self.collection_title.strip() or "Collection"
    used = {item.collection_title for item in props.bone_rules
            if item.is_collection_block and item != self}
    candidate = title
    number = 1
    while candidate in used:
        candidate = f"{title}.{number:03d}"
        number += 1
    if self.collection_title != candidate:
        self.collection_title = candidate
    sync_collection_block_groups(props.bone_rules)

def sync_collection_block_groups(rules):
    
    previous = _m_common.IS_UPDATING_RULE_DEPENDENCIES
    _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        for rule in rules:
            if rule.is_collection_block or not rule.collection_tree_migrated:
                continue
            ancestors = collection_block_ancestors(rule, rules)
            parent_name = ancestors[-1].collection_title if ancestors else ""
            leaf_name = ancestors[0].collection_title if len(ancestors) > 1 else ""
            if rule.collection_group != parent_name:
                rule.collection_group = parent_name
            if rule.subcollection_group != leaf_name:
                rule.subcollection_group = leaf_name
    finally:
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous

def migrate_collection_blocks(meta_obj, rules):
    if not hasattr(rules, "add"):
        return
    # Adding RNA collection items may invalidate earlier item wrappers.
    # Keep only indices and plain strings until all new folders are created.
    legacy = [(index, rule.collection_group.strip(), rule.subcollection_group.strip())
              for index, rule in enumerate(rules) if not rule.is_collection_block
              and not rule.collection_tree_migrated]
    folders = {(item.parent_collection_uid, item.collection_title): item.collection_uid
               for item in rules if item.is_collection_block}
    for rule_index, group_name, subgroup_name in legacy:
        parent_uid = ""
        names = [group_name, subgroup_name]
        if names[1] == names[0]:
            names.pop()
        for name in names:
            if not name:
                continue
            key = (parent_uid, name)
            if key not in folders:
                folder = rules.add()
                folder.is_collection_block = True
                folder.collection_uid = uuid.uuid4().hex
                folder.parent_collection_uid = parent_uid
                _m_storage.mark_rule_owner(folder, meta_obj)
                folder.collection_title = name
                folders[key] = folder.collection_uid
            parent_uid = folders[key]
        rule = rules[rule_index]
        rule.parent_collection_uid = parent_uid
        rule.collection_tree_migrated = True
    sync_collection_block_groups(rules)

def collection_folder_clipboard_entry(folder):
    return {"folder": True, "uid": folder.collection_uid,
            "parent": folder.parent_collection_uid, "title": folder.collection_title,
            "enabled": folder.local_enabled, "expanded": folder.collection_expanded,
            "color": folder.block_color}

def collection_block_copy_payload(root, rules, meta):
    nodes = [item for item in rules
             if item == root or root in collection_block_ancestors(item, rules)]
    nodes.sort(key=lambda item: len(collection_block_ancestors(item, rules)))
    entries = []
    for item in nodes:
        if item.is_collection_block:
            entries.append(collection_folder_clipboard_entry(item))
        else:
            entry = _m_storage.bone_rule_copy_payload(item, meta)
            entry.update(folder=False, parent=item.parent_collection_uid,
                         enabled=item.local_enabled)
            entries.append(entry)
    return {"kind": "COLLECTION", "values": {"collection": True},
            "source_meta": meta.name, "source_pair_uid": str(meta.get(_m_common.PAIR_UID_KEY, "")),
            "root": root.collection_uid, "entries": entries,
            "ancestors": [collection_folder_clipboard_entry(folder)
                          for folder in reversed(collection_block_ancestors(root, rules))]}

def mirrored_collection_title(title):
    if _m_common.SIDE_SUFFIX_PATTERN.match(title):
        return _m_common.flip_side_name(title)
    word = _m_common.SIDE_WORD_PATTERN.match(title)
    if word:
        stem, separator, suffix = word.groups()
        # Accept explicit suffixes such as Foot_Left or FootLeft, not ordinary
        # words ending in the same letters (e.g. Bright).
        if not stem or separator or (stem[-1].islower() and suffix[0].isupper()):
            return _m_common.flip_side_name(title)
    return title

def collection_mirror_side(title):
    return _m_common.bone_name_side(title) if mirrored_collection_title(title) != title else ""

def block_clipboard_matches_meta(payload, meta):
    pair_uid = str(payload.get("source_pair_uid", ""))
    return (pair_uid == str(meta.get(_m_common.PAIR_UID_KEY, ""))
            if pair_uid else payload.get("source_meta") == meta.name)

def collection_clipboard_can_paste_here(props, meta, payload):
    if not block_clipboard_matches_meta(payload, meta):
        return True
    index = props.active_rule_index
    if not 0 <= index < len(props.bone_rules):
        return False
    selected = props.bone_rules[index]
    return selected.is_collection_block and selected.collection_uid == payload.get("root")

def plan_mirrored_collection_paths(rules, entries, same_pair):
    """Resolve a parent-first set of paths before mutating any RNA items."""
    by_title = {item.collection_title: item.collection_uid
                for item in rules if item.is_collection_block}
    parents = {item.collection_uid: item.parent_collection_uid
               for item in rules if item.is_collection_block}
    original = dict(parents)
    protected_sources = {entry["uid"] for entry in entries} if same_pair else set()
    mapping, created, requested = {}, [], {}
    for entry in entries:
        source_parent = entry["parent"]
        parent = mapping.get(source_parent, source_parent if same_pair and source_parent in original else "")
        title = entry["title"]
        mirrored_title = mirrored_collection_title(title)
        uid = by_title.get(mirrored_title)
        if title == mirrored_title:
            # Neutral wrappers can be reused, but are never cloned or moved.
            uid = uid if uid and parents[uid] == parent else parent
        else:
            if uid and uid in requested and requested[uid] != parent:
                raise ValueError(f"{mirrored_title} maps to more than one parent.")
            if uid is None:
                uid = uuid.uuid4().hex
                by_title[mirrored_title] = uid
                parents[uid] = parent
                created.append((entry, parent, mirrored_title, uid))
            elif parents[uid] != parent:
                if not same_pair or uid in protected_sources:
                    raise ValueError(f"{mirrored_title} cannot be moved without changing a source collection.")
                parents[uid] = parent
            requested[uid] = parent
        mapping[entry["uid"]] = uid

    moves = {uid: parents[uid] for uid in requested
             if uid in original and parents[uid] != original[uid]}
    for uid in requested:
        seen = set()
        current = uid
        while current in parents:
            if current in seen:
                raise ValueError("The mirrored collection path would create a cycle.")
            seen.add(current)
            current = parents[current]
    return mapping, created, moves

def apply_mirrored_collection_plan(rules, meta, created, moves, expanded_root=""):
    for entry, parent, title, uid in created:
        folder = rules.add()
        folder.is_collection_block = True
        folder.collection_uid = uid
        _m_storage.mark_rule_owner(folder, meta)
        folder.parent_collection_uid = parent
        folder.collection_title = title
        folder.local_enabled = entry["enabled"]
        folder.block_color = entry.get("color", "DEFAULT")
        folder.collection_expanded = entry["expanded"] or entry["uid"] == expanded_root
    if moves:
        for item in rules:
            if item.is_collection_block and item.collection_uid in moves:
                item.parent_collection_uid = moves[item.collection_uid]

def paste_collection_block_payload(context, props, meta, payload):
    rules = props.bone_rules
    entries = payload.get("entries", [])
    if not entries:
        return {"CANCELLED"}
    same_pair = block_clipboard_matches_meta(payload, meta)
    folders = {entry["uid"]: entry for entry in entries if entry["folder"]}
    root = folders.get(payload.get("root"))
    if not root:
        return {"CANCELLED"}
    ancestors = payload.get("ancestors", ()) if same_pair else ()
    root_side = next((side for entry in (root, *reversed(ancestors))
                      if (side := collection_mirror_side(entry["title"]))), "")
    source_names = {entry["source_bone"] for entry in entries if not entry["folder"]}
    # A sided source is authoritative even if its misplaced opposite is also
    # inside the copied folder. A neutral source still leaves complete pairs alone.
    # Validate the remaining mirror targets before changing anything.
    targets = {}
    target_names = set()
    for source in sorted(source_names):
        name = _m_common.flip_side_name(source)
        if (name == source or (root_side and _m_common.bone_name_side(source) != root_side)
                or (not root_side and same_pair and name in source_names)):
            continue
        if _m_shapes.find_bone_by_name(meta, name) is None:
            _m_common.set_status(context, f"Collection was not pasted: mirrored META bone for {source} is missing.", True)
            return {"CANCELLED"}
        if name in target_names:
            _m_common.set_status(context, f"Collection was not pasted: several Bone Blocks mirror to {name}.", True)
            return {"CANCELLED"}
        targets[source] = name
        target_names.add(name)
    required = {root["uid"]}
    for entry in entries:
        if not entry["folder"] and entry["source_bone"] in targets:
            parent = entry["parent"]
            while parent in folders and parent not in required:
                required.add(parent)
                parent = folders[parent]["parent"]
    skipped = set()
    paths = list(ancestors)
    for entry in folders.values():
        uid = entry["uid"]
        side = collection_mirror_side(entry["title"])
        if uid not in required and root_side and (
            entry["parent"] in skipped or (side and side != root_side)
        ):
            skipped.add(uid)
        else:
            paths.append(entry)
    try:
        mapping, to_create, moves = plan_mirrored_collection_paths(rules, paths, same_pair)
    except ValueError as error:
        _m_common.set_status(context, f"Collection was not pasted: {error}", True)
        return {"CANCELLED"}

    if not targets and not to_create and not moves:
        _m_common.set_status(context, "Nothing to mirror: the copied collection has no unpaired sided blocks or new mirrored collections.")
        return {"CANCELLED"}

    apply_mirrored_collection_plan(rules, meta, to_create, moves, expanded_root=root["uid"])
    for entry in entries:
        if entry["folder"] or entry["source_bone"] not in targets:
            continue
        source = entry["source_bone"]
        name = targets[source]
        index = next((index for index, item in enumerate(rules)
                      if not item.is_collection_block
                      and _m_shapes.resolved_rule_bone_name(meta, item) == name), -1)
        if index >= 0:
            rules.remove(index)
        rule = rules.add()
        _m_storage.mark_rule_owner(rule, meta)
        bone = _m_shapes.find_bone_by_name(meta, name)
        rule.bone_name = name
        rule.bone_uid = _m_shapes.ensure_unique_bone_uid(meta, bone)
        _m_pairing.apply_bone_rule_values(rule, entry["values"], source, name, meta)
        for identifier, value in entry["dependency_state"].items():
            if identifier in _m_common.BLOCK_COPY_DEPENDENCY_STATE_PROPERTIES:
                setattr(rule, identifier, value)
        rule.parent_collection_uid = mapping[entry["parent"]]
        rule.collection_tree_migrated = True
        rule.local_enabled = entry["enabled"]
        inherited_name = rule.block_label.strip() or name
        if entry["chain_name_is_inherited"]:
            rule.rig_chain_name = inherited_name
        rule.rig_chain_inherited_name = inherited_name
        _m_rules.update_meta_bone_color(rule, context)
    sync_collection_block_groups(rules)
    root_uid = mapping.get(payload["root"], "")
    props.active_rule_index = next((index for index, item in enumerate(rules)
                                   if item.is_collection_block and item.collection_uid == root_uid), -1)
    _m_storage.save_bone_rules_to_meta(props, meta, force=True)
    _m_common.set_status(context, f"Mirrored {len(targets)} Bone Blocks; created {len(to_create)} "
               f"and moved {len(moves)} Collection Blocks.")
    redraw_view3d_areas(context)
    return {"FINISHED"}

def collection_block_move_destinations(props):
    if not 0 <= props.active_rule_index < len(props.bone_rules):
        return []
    selected = props.bone_rules[props.active_rule_index]
    items = []
    if selected.parent_collection_uid:
        items.append(("__ROOT__", "Outside collections"))
    for folder in props.bone_rules:
        if not folder.is_collection_block:
            continue
        if folder.collection_uid == selected.parent_collection_uid:
            continue
        ancestors = collection_block_ancestors(folder, props.bone_rules)
        if selected.is_collection_block and (folder == selected or selected in ancestors):
            continue
        names = [item.collection_title for item in reversed(ancestors)]
        names.append(folder.collection_title)
        items.append((folder.collection_uid, ": ".join(names)))
    return items

class SHOTRIG_MT_collection_destination(bpy.types.Menu):
    bl_label = "Collection Block"
    bl_description = "Choose the collection to move the selected block to."

    def draw(self, context):
        for uid, title in collection_block_move_destinations(_m_common.get_props(context)):
            op = self.layout.operator("shot_rig.collection_block", text=title, translate=(uid == "__ROOT__"))
            op.action = "ASSIGN"
            op.destination_uid = uid

COLLECTION_DISSOLVE_ICON = "FILE_PARENT"

def dissolve_meta_collection(context, props, meta, index):
    rules = props.bone_rules
    if not (0 <= index < len(rules) and rules[index].is_collection_block):
        return {"CANCELLED"}
    folder = rules[index]
    uid, parent = folder.collection_uid, folder.parent_collection_uid
    if not uid:
        return {"CANCELLED"}
    children = [i for i, rule in enumerate(rules) if i != index and rule.parent_collection_uid == uid]
    generated_parent = folder.generated_ui_group_parent_uid
    if generated_parent == "__META__":
        generated_parent = parent
    for i in children:
        child = rules[i]
        child.parent_collection_uid = parent
        child.collection_tree_migrated = True
        if not folder.local_enabled:
            child["_local_enabled"] = False
    for item in rules:
        for kind in ("GROUP", "SYSTEM", "PARENT", "PROPERTIES"):
            attr = _m_generated_ui.generated_ui_parent_property(kind)
            if getattr(item, attr) == uid:
                fallback = item.is_collection_block and generated_parent == item.collection_uid
                setattr(item, attr, parent if fallback else generated_parent)
    # In the visual tree, direct children replace the folder at its old
    # position, even when the flat RNA rows originally lived elsewhere.
    remaining = [i for i in range(len(rules)) if i not in children]
    destination = remaining.index(index)
    desired = remaining[:destination] + children + remaining[destination:]
    current = list(range(len(rules)))
    for i, source in enumerate(desired):
        j = current.index(source)
        if i != j:
            rules.move(j, i)
            current.insert(i, current.pop(j))
    rules.remove(destination + len(children))
    props.active_rule_index = min(destination, len(rules) - 1)
    sync_collection_block_groups(rules)
    _m_storage.save_bone_rules_to_meta(props, meta, force=True)
    context.scene.update_tag()
    meta.update_tag()
    redraw_view3d_areas(context)
    return {"FINISHED"}

class SHOTRIG_OT_collection_block(bpy.types.Operator):
    bl_idname = "shot_rig.collection_block"
    bl_label = "Collection Block"
    bl_options = {"UNDO"}
    action: bpy.props.EnumProperty(items=(
        ("ADD", "Create Collection Block", "Create a collection in the selected collection"),
        ("TOGGLE", "Collapse / Expand Collection", "Toggle the selected Collection Block"),
        ("TOGGLE_ALL", "Collapse / Expand All Collections", "Toggle all Collection Blocks"),
        ("ASSIGN", "Move to Collection", "Move the selected block to the chosen collection"),
        ("DELETE", "Delete Collection and Contents", "Delete this collection and all nested blocks"),
        ("DISSOLVE", "Remove Collection Only", "Move its contents up one level without deleting them"),
    ))
    index: bpy.props.IntProperty(default=-1)
    destination_uid: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        return _m_localization.tooltip({
            "ADD": _m_common.ADD_COLLECTION_TIP,
            "TOGGLE": "Collapse or expand the selected Collection Block\nShortcut: H",
            "TOGGLE_ALL": "Collapse or expand all Collection Blocks.\nShortcut: Alt+H",
            "ASSIGN": "Move the selected block into the collection chosen in the menu",
            "DELETE": _m_common.REMOVE_BLOCK_TIP,
            "DISSOLVE": _m_common.DISSOLVE_BLOCK_TIP,
        }.get(properties.action, "Manage Collection Blocks"))

    def invoke(self, context, event):
        return self.execute(context)

    def execute(self, context):
        props = _m_common.get_props(context)
        rules = props.bone_rules
        meta = props.meta_object
        if meta is None or _m_common.IS_UNDOING_SHOT_RIG:
            return {"CANCELLED"}
        if self.action == "DISSOLVE" and (
            _m_mechanics.generation_running() or context.mode not in {"OBJECT", "EDIT_ARMATURE", "POSE"}
            or _m_pairing.get_context_armature(context) != meta or not _m_storage.bone_rules_loaded_for_meta(props, meta)
            or not _m_common.id_data_is_editable(meta) or not _m_common.id_data_is_editable(meta.data)
        ):
            return {"CANCELLED"}
        migrate_collection_blocks(meta, rules)
        if self.action == "DISSOLVE":
            return dissolve_meta_collection(context, props, meta, self.index)
        selected = rules[props.active_rule_index] if 0 <= props.active_rule_index < len(rules) else None
        if self.action == "TOGGLE":
            if selected is None or not selected.is_collection_block:
                return {"CANCELLED"}
            selected.collection_expanded = not selected.collection_expanded
        elif self.action == "TOGGLE_ALL":
            folders = [item for item in rules if item.is_collection_block]
            expand = not any(item.collection_expanded for item in folders)
            for folder in folders:
                folder.collection_expanded = expand
        elif self.action == "ADD":
            parent = (selected.collection_uid if selected.is_collection_block
                      else selected.parent_collection_uid) if selected else ""
            folder = rules.add()
            folder.is_collection_block = True
            folder.collection_uid = uuid.uuid4().hex
            folder.parent_collection_uid = parent
            _m_storage.mark_rule_owner(folder, meta)
            folder.collection_title = "Collection"
            props.active_rule_index = len(rules) - 1
        elif self.action == "ASSIGN":
            if selected is None:
                return {"CANCELLED"}
            uid = self.destination_uid
            destination = next((item for item in rules if item.is_collection_block
                                and item.collection_uid == uid), None)
            if uid != "__ROOT__" and destination is None:
                return {"CANCELLED"}
            if selected.is_collection_block and destination is not None and (
                selected == destination or selected in collection_block_ancestors(destination, rules)
            ):
                _m_common.set_status(context, "A collection cannot be moved inside itself or its descendants", severity="WARNING")
                return {"CANCELLED"}
            selected.parent_collection_uid = destination.collection_uid if destination else ""
            selected.collection_tree_migrated = True
            if destination:
                destination.collection_expanded = True
        elif self.action == "DELETE":
            if not 0 <= self.index < len(rules):
                return {"CANCELLED"}
            folder = rules[self.index]
            if not folder.is_collection_block:
                return {"CANCELLED"}
            indices = [index for index, item in enumerate(rules)
                       if item == folder or folder in collection_block_ancestors(item, rules)]
            for index in reversed(indices):
                if not rules[index].is_collection_block:
                    _m_rules.reset_meta_bone_color(meta, _m_shapes.resolved_rule_bone_name(meta, rules[index]))
                rules.remove(index)
            props.active_rule_index = min(self.index, len(rules) - 1)
        sync_collection_block_groups(rules)
        _m_storage.save_bone_rules_to_meta(props, meta, force=True)
        redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_set_collection_expanded(bpy.types.Operator):
    bl_idname = "shot_rig.set_collection_expanded"
    bl_label = "Collapse / Expand Collection"
    bl_description = "Collapse or expand only this Collection Block\nShortcut: H"
    bl_options = {"INTERNAL", "UNDO"}

    owner_name: bpy.props.StringProperty(options={"HIDDEN"})
    uid: bpy.props.StringProperty(options={"HIDDEN"})
    value: bpy.props.BoolProperty(options={"HIDDEN"})

    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
            return {"CANCELLED"}
        props = _m_common.get_props(context)
        meta = props.meta_object
        if meta is None or meta.name != self.owner_name or not _m_common.id_data_is_editable(meta):
            return {"CANCELLED"}
        folder = next((rule for rule in props.bone_rules
                       if rule.is_collection_block and rule.collection_uid == self.uid), None)
        if folder is None or folder.collection_expanded == self.value:
            return {"CANCELLED"}
        # A fixed target/value and an operator button avoid native Bool
        # drag-painting when folding reflows rows beneath the held pointer.
        folder.collection_expanded = self.value
        redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_set_block_enabled(bpy.types.Operator):
    bl_idname = "shot_rig.set_block_enabled"
    bl_label = "Enable / Disable Block"
    bl_options = {"INTERNAL", "UNDO"}

    owner_name: bpy.props.StringProperty(options={"HIDDEN"})
    uid: bpy.props.StringProperty(options={"HIDDEN"})
    index: bpy.props.IntProperty(default=-1, options={"HIDDEN"})
    folder: bpy.props.BoolProperty(options={"HIDDEN"})
    value: bpy.props.BoolProperty(options={"HIDDEN"})

    @classmethod
    def description(cls, _context, properties):
        if properties.folder:
            return _m_localization.tooltip("Include or exclude this collection and its nested blocks from generation.")
        return _m_localization.tooltip("Use this Bone Block's settings. When disabled, the bone inherits from the nearest enabled ancestor block.")

    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG or _m_common.IS_UPDATING_RULE_DEPENDENCIES:
            return {"CANCELLED"}
        props = _m_common.get_props(context)
        meta = props.meta_object
        if (meta is None or meta.name != self.owner_name
                or not _m_common.id_data_is_editable(meta)):
            return {"CANCELLED"}
        # Resolve fresh RNA by identity, not a pointer captured during draw.
        # A fixed desired value also makes duplicate execution idempotent.
        if self.uid:
            rule = next((item for item in props.bone_rules
                         if item.is_collection_block == self.folder
                         and (item.collection_uid if self.folder else item.bone_uid) == self.uid), None)
        else:
            rule = (props.bone_rules[self.index]
                    if 0 <= self.index < len(props.bone_rules) else None)
        if rule is None or rule.is_collection_block != self.folder:
            return {"CANCELLED"}
        if rule.local_enabled == self.value:
            return {"CANCELLED"}
        rule.local_enabled = self.value
        return {"FINISHED"}

class ShotRigSnapLink(bpy.types.PropertyGroup):
    snap_controller: bpy.props.StringProperty(
        name="Shared Control", options=set(), translation_context=_m_localization.CONTEXT,
        update=lambda self, context: _m_rules.update_snap_reference(self, context, "snap_controller"))
    snap_source: bpy.props.StringProperty(
        name="Rotation Source", options=set(), translation_context=_m_localization.CONTEXT,
        description="Optional. Leave empty to use existing constraints without adding drivers",
        update=lambda self, context: _m_rules.update_snap_reference(self, context, "snap_source"))
    snap_controller_uid: bpy.props.StringProperty(options={"HIDDEN"})
    snap_source_uid: bpy.props.StringProperty(options={"HIDDEN"})


class ShotRigBoneRule(bpy.types.PropertyGroup):
    snap_links: bpy.props.CollectionProperty(type=ShotRigSnapLink)
    snap_migrated: bpy.props.BoolProperty(options={"HIDDEN"})
    block_color: bpy.props.EnumProperty(
        name="Block Color",
        description="Color of the Collection Block icon",
        items=[(identifier, label, "", icon, i)
               for i, (identifier, label, icon) in enumerate(_m_shapes.BLOCK_COLORS)],
        default="DEFAULT", options=set(),
    )
    generated_ui_collection_color: bpy.props.StringProperty(options={"HIDDEN"})
    row_tooltip: bpy.props.StringProperty(
        description="Select this row to edit its block. Right-click for block actions.",
        name="Block", get=lambda self: "Collection Block" if self.is_collection_block else "Bone Block",
        options={"SKIP_SAVE"},
    )
    list_block_name: bpy.props.StringProperty(
        name="Block / META Bone Name",
        description="Rename this block, its META bone and skin groups; use Generate RIG to update generated control names",
        get=lambda self: self.block_label or self.bone_name,
        set=rename_bone_block_from_list,
    )
    is_collection_block: bpy.props.BoolProperty(default=False)
    collection_uid: bpy.props.StringProperty(default="")
    parent_collection_uid: bpy.props.StringProperty(default="")
    collection_tree_migrated: bpy.props.BoolProperty(default=False)
    collection_title: bpy.props.StringProperty(
        description="Rename this Collection Block.",
        name="Collection Name", translation_context=_m_localization.CONTEXT,
        default="Collection", update=collection_block_name_changed,
    )
    collection_expanded: bpy.props.BoolProperty(description="Show or hide the contents of this Collection Block.", name="Expand Collection", default=True)
    local_enabled: bpy.props.BoolProperty(
        description="Include this block when generating the rig.",
        name="Use Block", get=lambda self: self.get("_local_enabled", True),
        set=lambda self, value: self.__setitem__("_local_enabled", value),
        update=update_block_local_enabled,
    )
    owner_meta_uid: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )
    bone_name: bpy.props.StringProperty(name="META Bone", description="META bone from which this block starts.")
    bone_uid: bpy.props.StringProperty(default="")
    block_label: bpy.props.StringProperty(
        name="Block Label",
        description="Optional display name for this Bone Block",
        default="",
    )
    rig_chain_name: bpy.props.StringProperty(
        name="Chain Name",
        description="Display name of this IK/FK chain in the generated RIG panel",
        default="",
        update=_m_rules.update_generated_ui_setting,
    )
    rig_chain_property_name: bpy.props.StringProperty(default="", options={"HIDDEN"})
    generated_ui_order: bpy.props.IntProperty(
        name="Generated UI Order",
        default=-1,
        options={"HIDDEN"},
    )
    generated_ui_group_order: bpy.props.IntProperty(default=-1, options={"HIDDEN"})
    generated_ui_parent_uid: bpy.props.StringProperty(default="__META__", options={"HIDDEN"})
    generated_ui_group_parent_uid: bpy.props.StringProperty(default="__META__", options={"HIDDEN"})
    generated_ui_group_dissolved: bpy.props.BoolProperty(default=False, options={"HIDDEN"})
    generated_ui_built_collection_title: bpy.props.StringProperty(default="", options={"HIDDEN"})
    generated_ui_group_name_is_custom: bpy.props.BoolProperty(default=False, options={"HIDDEN"})
    switch_parent_ui_parent_uid: bpy.props.StringProperty(default="__META__", options={"HIDDEN"})
    custom_properties_ui_parent_uid: bpy.props.StringProperty(default="__META__", options={"HIDDEN"})
    generated_ui_hidden: bpy.props.BoolProperty(
        name="Hide Controls",
        description=(
            "Hide this chain's system slider and snap controls while keeping "
            "its compact header available"
        ),
        default=False,
    )
    generated_ui_group_name: bpy.props.StringProperty(
        name="Collection UI Name",
        description="Display name in Generated RIG. Generate uses the META name when the collection has been renamed",
        get=lambda self: _m_handlers.stored_generated_ui_group_name(self)
                         or (self.generated_ui_built_collection_title or self.collection_title
                             if self.is_collection_block else self.collection_group),
        set=_m_handlers.set_generated_ui_group_name,
        update=_m_rules.update_generated_ui_setting,
    )
    generated_ui_group_hidden: bpy.props.BoolProperty(
        name="Hide Collection UI Group",
        description="Hide all controls inside this Collection group while keeping its header visible",
        default=False,
    )
    custom_properties_ui_order: bpy.props.IntProperty(
        name="Custom Properties UI Order",
        default=-1,
        options={"HIDDEN"},
    )
    custom_properties_ui_name: bpy.props.StringProperty(
        description="Rename the custom properties group shown in Generated RIG.",
        name="Properties Block Name",
        get=lambda self: self.get('_properties_ui_title', '') or self.block_label or self.bone_name,
        set=lambda self, value: self.__setitem__('_properties_ui_title', value),
        update=_m_rules.update_generated_ui_setting,
    )
    custom_properties_ui_labels: bpy.props.StringProperty(
        default="{}", options={"HIDDEN"},
        update=_m_rules.update_generated_ui_setting,
    )
    custom_properties_ui_hidden: bpy.props.BoolProperty(
        name="Hide Custom Properties",
        description=(
            "Hide this block's custom properties while keeping its compact "
            "header available"
        ),
        default=False,
    )
    custom_properties_ui_available: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    rig_chain_inherited_name: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )
    runtime_ik_chain: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )
    runtime_follow_chain: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )
    collection_group: bpy.props.StringProperty(
        name="Collection",
        description="Parent Bone Collection shared by related Bone Blocks, for example Finger.L",
        default="",
        update=_m_rules.update_collection_group,
    )
    subcollection_group: bpy.props.StringProperty(
        name="Subcollection",
        description="Optional subgroup unique to this Bone Block; generated FK, IK and service collections use this name under Collection. When empty, Collection is used",
        default="",
    )
    enabled: bpy.props.BoolProperty(
        description="Enable this block and its settings.",
        name="Use", get=collection_block_effective_enabled,
        set=lambda self, value: self.__setitem__("_local_enabled", value),
        update=update_block_local_enabled,
    )
    collapsed: bpy.props.BoolProperty(description="Show or hide this block's settings.", name="Collapsed", default=False)
    include_children: bpy.props.BoolProperty(
        name="Legacy Chain",
        description="Legacy compatibility value; Bone Blocks now always inherit through descendants",
        default=True,
        options={"HIDDEN"},
    )
    children_depth: bpy.props.IntProperty(
        name="Legacy Chain Length",
        description="Legacy compatibility value; chain length is now always automatic",
        default=0,
        min=0,
        soft_max=32,
        step=1,
        options={"HIDDEN"},
    )
    copy_animation: bpy.props.BoolProperty(
        name="Copy Animation",
        description="Copy animation from the META bone to its generated FK, ORG, or CTRL control",
        default=True,
        options={"HIDDEN"},
    )
    deform: bpy.props.BoolProperty(
        description="Generate DEF bones that deform the mesh using its vertex weights.",
        name="Deform",
        default=True,
        update=_m_rules.update_deform,
    )
    deform_state_valid: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    deform_bb_handles_state: bpy.props.BoolProperty(
        default=True,
        options={"HIDDEN"},
    )
    deform_bbone_segments_state: bpy.props.IntProperty(
        default=1,
        min=1,
        max=64,
        options={"HIDDEN"},
    )
    deform_subdivide_state: bpy.props.IntProperty(
        default=0,
        min=0,
        max=64,
        options={"HIDDEN"},
    )
    fk: bpy.props.BoolProperty(
        name="FK",
        translation_context=_m_localization.CONTEXT,
        description="Generate forward kinematics controls: rotate each bone to pose the chain from parent to child",
        default=True,
        update=_m_rules.update_fk,
    )
    # Keep the original RNA keys so existing blocks, mirrors and presets migrate.
    damped_track: bpy.props.BoolProperty(
        name="FK Dynamics",
        translation_context=_m_localization.CONTEXT,
        description="Let FK segments swing behind moving controls and settle in real time",
        default=False,
    )
    damped_track_influence: bpy.props.FloatProperty(
        # Legacy storage only; generated dynamics use their own Influence.
        options={"HIDDEN"},
        description="Blend between the FK pose and the simulated motion",
        translation_context=_m_localization.CONTEXT,
        name="Influence",
        default=0.9,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
    )
    dynamics_stiffness: bpy.props.FloatProperty(
        name="Stiffness", default=.45, min=0., max=1., subtype="FACTOR",
        translation_context=_m_localization.CONTEXT,
        description="Set how strongly the chain springs back to the FK pose",
    )
    dynamics_damping: bpy.props.FloatProperty(
        name="Damping", default=.5, min=0., max=1., subtype="FACTOR",
        translation_context=_m_localization.CONTEXT,
        description="Increase damping to stop oscillation sooner",
    )
    dynamics_gravity: bpy.props.FloatProperty(
        name="Gravity", default=0., min=0., max=1., subtype="FACTOR",
        translation_context=_m_localization.CONTEXT,
        description="Pull the chain down along the world Z axis",
    )
    dynamics_fields: bpy.props.FloatProperty(
        name="Force Fields", default=0., min=0., max=1., subtype="FACTOR", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Scale the response to supported force fields. Zero ignores fields",
    )
    dynamics_field_collection: bpy.props.StringProperty(
        name="Collection", default="", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Use force fields in this collection and its children. Leave empty for the entire view layer",
    )
    dynamics_collision: bpy.props.BoolProperty(
        name="Collision", default=False, options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Keep dynamic FK links outside collision meshes",
    )
    dynamics_collection: bpy.props.StringProperty(
        name="Collection", default="", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Use meshes in this collection and its children. Leave empty for meshes with Blender Collision enabled in the view layer",
    )
    dynamics_radius: bpy.props.FloatProperty(
        name="Radius", default=.01, min=0., soft_max=.1, precision=4,
        subtype="DISTANCE", unit="LENGTH", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Distance to keep between the FK link and the mesh surface in world units",
    )
    ik: bpy.props.BoolProperty(
        name="IK",
        translation_context=_m_localization.CONTEXT,
        description="Generate inverse kinematics controls: move the target to pose the chain and use the pole to guide the bend",
        default=False,
        update=_m_rules.update_ik,
    )
    snap_mapping: bpy.props.BoolProperty(
        name="IK Target Setup", default=False, options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Configure the IK target parent and shared rotation for this system on META. Apply with Generate RIG",
    )
    snap_parent: bpy.props.StringProperty(
        name="IK Target Parent", default="", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Optional META bone generating a CTRL or mechanism-only MCH parent for the IK goal",
        update=lambda self, context: _m_rules.update_snap_reference(self, context, "snap_parent"),
    )
    snap_parent_uid: bpy.props.StringProperty(options={"HIDDEN"})
    snap_compensate: bpy.props.BoolProperty(
        name="Rotation Compensation", default=False, options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Keep the shared bend on the controller during FK/IK snaps and drive its source constraints in IK unless already driven",
    )
    snap_controller: bpy.props.StringProperty(
        name="Shared Control", default="", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Simple Control shared by FK and IK followers, for example the toe master",
        update=lambda self, context: _m_rules.update_snap_reference(self, context, "snap_controller"),
    )
    snap_controller_uid: bpy.props.StringProperty(options={"HIDDEN"})
    snap_source: bpy.props.StringProperty(
        name="Rotation Source", default="", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Optional. Leave empty to use existing constraints without adding drivers",
        update=lambda self, context: _m_rules.update_snap_reference(self, context, "snap_source"),
    )
    snap_source_uid: bpy.props.StringProperty(options={"HIDDEN"})
    spline_ik: bpy.props.BoolProperty(
        name="Spline IK",
        translation_context=_m_localization.CONTEXT,
        description=f"Generate a hidden curve-driven SPL controller chain. {_m_common.EXPORT_DEFORMATION_ADVICE}",
        default=False,
        update=_m_rules.update_spline_ik,
    )
    spline_control_count: bpy.props.IntProperty(
        name="SPL Controls",
        description=(
            "Number of intermediate curve controls; start and end controls "
            "are always generated, 0 means no intermediate controls"
        ),
        default=0,
        min=0,
        soft_max=32,
    )
    ik_pole_bone: bpy.props.StringProperty(
        name="Pole",
        description=(
            "Search for a META bone whose enabled Bone Block is marked "
            "as a Simple Control"
        ),
        default="",
        update=_m_rules.update_pole_uid,
    )
    ik_pole_uid: bpy.props.StringProperty(default="")
    ik_pole_reference: bpy.props.StringProperty(
        name="Pole Reference",
        default="",
        options={"HIDDEN"},
    )
    ik_fk_blend: bpy.props.FloatProperty(
        description="Blend between the enabled kinematics systems for this chain.",
        name="FK / IK",
        translation_context=_m_localization.CONTEXT,
        min=0.0,
        max=1.0,
        default=0.0,
        subtype="FACTOR",
        update=_m_visibility.update_ik_fk_blend,
    )
    stretch_ik: bpy.props.BoolProperty(
        name="Stretch",
        translation_context=_m_localization.CONTEXT,
        description=_m_common.IK_STRETCH_TIP,
        default=False,
        update=_m_visibility.update_ik_stretch,
    )
    copy_constraints: bpy.props.BoolProperty(
        name="Copy Constraint",
        default=True,
        options={"HIDDEN"},
    )
    switch_direction: bpy.props.BoolProperty(
        name="Switch Direction",
        translation_context=_m_localization.CONTEXT,
        description="Reverse generated ORG, CTRL, FK, and IK control bones",
        default=False,
    )
    target: bpy.props.BoolProperty(
        name="Simple Control",
        translation_context=_m_localization.CONTEXT,
        description="Generate an independent CTRL control for this block instead of an FK, IK, or spline chain.",
        default=False,
        update=_m_rules.update_target,
    )
    snap_shared_rotation: bpy.props.BoolProperty(
        name="Snap Shared Rotation", default=False, options={"HIDDEN"},
        translation_context=_m_localization.CONTEXT,
        description="Keep the evaluated local rotation on this shared control when snapping FK/IK followers that use it in both systems",
    )
    target_state_valid: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    target_fk_state: bpy.props.BoolProperty(
        default=True,
        options={"HIDDEN"},
    )
    target_ik_state: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    target_spline_state: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    tweak: bpy.props.BoolProperty(
        name="Tweak",
        translation_context=_m_localization.CONTEXT,
        description=f"Add local controls for fine adjustments to deformation. {_m_common.EXPORT_DEFORMATION_ADVICE}",
        default=True,
    )
    tweak_dynamics: bpy.props.BoolProperty(
        name="Tweak Dynamics", default=False, options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Add inertia to Tweak joints, including subdivided segments and links without Deform",
    )
    tweak_stiffness: bpy.props.FloatProperty(
        name="Stiffness", default=.45, min=0., max=1., subtype="FACTOR", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Set how strongly the joints return to the animated Tweak curve",
    )
    tweak_damping: bpy.props.FloatProperty(
        name="Damping", default=.5, min=0., max=1., subtype="FACTOR", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Reduce the swing past the target after a change of direction",
    )
    tweak_gravity: bpy.props.FloatProperty(
        name="Gravity", default=0., min=0., max=1., subtype="FACTOR", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Pull the chain down along the world Z axis",
    )
    tweak_fields: bpy.props.FloatProperty(
        name="Force Fields", default=0., min=0., max=1., subtype="FACTOR", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Scale the response to supported force fields. Zero ignores fields",
    )
    tweak_field_collection: bpy.props.StringProperty(
        name="Collection", default="", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Use force fields in this collection and its children. Leave empty for the entire view layer",
    )
    tweak_collision: bpy.props.BoolProperty(
        name="Collision", default=False, options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Keep dynamic Tweak segments outside meshes without requiring FK Dynamics",
    )
    tweak_collection: bpy.props.StringProperty(
        name="Collection", default="", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Use meshes in this collection and its children. Leave empty for meshes with Blender Collision enabled in the view layer",
    )
    tweak_radius: bpy.props.FloatProperty(
        name="Radius", default=.01, min=0., soft_max=.1, precision=4,
        subtype="DISTANCE", unit="LENGTH", options=set(),
        translation_context=_m_localization.CONTEXT,
        description="Distance to keep between the Tweak chain and the mesh surface in world units",
    )
    # Keep the stored key (and polarity) used by existing META and copy payloads.
    bb_handles: bpy.props.BoolProperty(
        default=True,
        options={"HIDDEN"},
    )
    smooth_bb_angle: bpy.props.BoolProperty(
        name="Automatic BB Angle",
        translation_context=_m_localization.CONTEXT,
        description=(
            "Guide B-Bone handle rotation using the active rig system. Matching endpoints can form a smoother bend. "
            f"{_m_common.EXPORT_DEFORMATION_ADVICE}"
        ),
        default=False,
        get=lambda rule: not rule.bb_handles,
        set=lambda rule, enabled: setattr(rule, "bb_handles", not enabled),
        options=set(),
    )
    bb_handles_threshold_active: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    subdivide: bpy.props.IntProperty(
        name="Subdivide Bones",
        translation_context=_m_localization.CONTEXT,
        description=(
            "Split generated ORG and DEF bones into extra deform segments; "
            "FK and IK keep one control per META bone, while Spline IK bends "
            "through every generated segment. "
            f"{_m_common.EXPORT_DEFORMATION_ADVICE}"
        ),
        default=0,
        min=0,
        max=64,
        update=_m_rules.update_subdivide,
    )
    subdivide_weights: bpy.props.BoolProperty(
        name="Weights",
        description=(
            "Redistribute each source bone's vertex weights across its "
            "generated DEF segments; locked vertex groups are preserved"
        ),
        default=False,
    )
    subdivide_weights_threshold_active: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    target_connector: bpy.props.BoolProperty(
        name="Connector",
        description=(
            "Insert a hidden ORG bridge between this bone and its parent; "
            "this setting affects only the block bone and is not inherited "
            "through descendants"
        ),
        default=False,
        update=_m_rules.update_target_connector,
    )
    relations: bpy.props.BoolProperty(
        name="Relations",
        translation_context=_m_localization.CONTEXT,
        description=(
            "Set relationships for this block only. Child bones do not inherit these settings; Hide Children explicitly affects descendants."
        ),
        default=False,
        update=_m_rules.update_relations,
    )
    hide_generated: bpy.props.BoolProperty(
        name="Legacy Hide",
        description=(
            "Exclude DEF bones from either the block bone or its descendants "
            "while preserving functional rig mechanisms"
        ),
        default=False,
        options={"HIDDEN"},
        update=_m_rules.update_hide_generated,
    )
    hide_parent: bpy.props.BoolProperty(
        name="Only Children",
        description=(
            "Hide the block bone's controls while keeping child controls. Keep Deform Bones retains its deformation."
        ),
        default=False,
        update=_m_rules.update_hide_parent,
    )
    hide_children: bpy.props.BoolProperty(
        name="Hide Children",
        description=(
            "Hide descendant controls. Keep Deform Bones retains their deformation."
        ),
        default=False,
        update=_m_rules.update_hide_children,
    )
    exclude_hidden_def: bpy.props.BoolProperty(
        name="Exclude Hidden DEF",
        description=(
            "Skip DEF bones and their BB handles for the part hidden by Only "
            "Children or Hide Children. Disable to retain deform bones and "
            "their segments while the generated controls remain hidden. "
            "Requires Deform; applied when generating RIG"
        ),
        default=True,
        options={"HIDDEN"},
    )
    keep_deform_bones: bpy.props.BoolProperty(
        name="Keep Deform Bones",
        description=(
            "Generate deform bones and their segments for the part hidden by "
            "Only Children or Hide Children, keeping its controls hidden. "
            "Requires Deform; applied when generating RIG"
        ),
        default=False,
        # Invert the persisted legacy flag so saved RNA, JSON and old
        # clipboards retain exactly the same generation behavior.
        get=lambda self: not self.exclude_hidden_def,
        set=lambda self, value: setattr(self, "exclude_hidden_def", not value),
    )
    switch_parent: bpy.props.BoolProperty(
        name="Switch Parent",
        description=(
            "Enable switching between parents without changing the DEF hierarchy."
        ),
        default=False,
        update=_m_rules.update_switch_parent,
    )
    remove_parent: bpy.props.BoolProperty(
        name="Remove Parent",
        description=(
            "Remove parents from this block bone's generated bones except DEF bones."
        ),
        default=False,
        update=_m_rules.update_remove_parent,
    )
    switch_parent_ui_name: bpy.props.StringProperty(
        name="Parent Block Name",
        description="Editable title of this Parent block in the generated RIG panel",
        default="",
        update=_m_rules.update_generated_ui_setting,
    )
    switch_parent_ui_inherited_name: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )
    switch_parent_ui_order: bpy.props.IntProperty(
        name="Parent UI Order",
        default=-1,
        options={"HIDDEN"},
    )
    switch_parent_ui_hidden: bpy.props.BoolProperty(
        name="Hide Parent Controls",
        description=(
            "Hide this Parent block's buttons while keeping its compact "
            "header available"
        ),
        default=False,
    )
    switch_parent_original_display: bpy.props.StringProperty(
        name="Parent-1",
        default="",
        options={"HIDDEN"},
    )
    switch_parent_primary_name: bpy.props.StringProperty(
        name="Parent-1",
        description=(
            "Primary META parent; filled from the bone hierarchy or selected "
            "manually when the META bone has no parent"
        ),
        default="",
        update=_m_rules.update_switch_parent_primary,
    )
    switch_parent_primary_uid: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )
    switch_parent_root_display: bpy.props.StringProperty(
        description="Show the fallback parent used by this switch.",
        name="Parent-2",
        default=_m_common.ROOT_BONE_NAME,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    switch_parents: bpy.props.CollectionProperty(
        type=ShotRigSwitchParentOption,
    )
    connector_deform_state: bpy.props.BoolProperty(
        name="Connector Deform State",
        default=True,
        options={"HIDDEN"},
    )
    connector_deform_state_valid: bpy.props.BoolProperty(
        name="Connector Deform State Valid",
        default=False,
        options={"HIDDEN"},
    )
    connector_fk_state: bpy.props.BoolProperty(
        default=True,
        options={"HIDDEN"},
    )
    connector_ik_state: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN"},
    )
    target_hide: bpy.props.BoolProperty(
        name="Legacy Hide",
        description="Compatibility value from Shot_Rig 0.17.0",
        default=False,
        options={"HIDDEN"},
    )
    shapes_collapsed: bpy.props.BoolProperty(description="Show or hide custom shape settings for the enabled controls.", name="Bone Shapes", default=True)
    keep_rig_overrides: bpy.props.BoolProperty(
        name="Keep RIG Overrides",
        translation_context=_m_localization.CONTEXT,
        description=(
            "Preserve the selected categories of manual changes on the generated RIG."
        ),
        default=False,
        get=_m_rules.keep_rig_master_value,
        set=_m_rules.set_keep_rig_master_value,
    )
    keep_rig_constraints: bpy.props.BoolProperty(
        name="Constraints",
        translation_context=_m_localization.CONTEXT,
        description="Keep edited or added constraints, the system name, dynamics influence and per-bone collision radii on the RIG.",
        default=True,
        get=lambda self: _m_rules.keep_rig_option_value(self, "constraints"),
        set=lambda self, value: self.__setitem__("keep_rig_constraints", bool(value)),
    )
    keep_rig_shapes: bpy.props.BoolProperty(
        name="Bone Shapes",
        translation_context=_m_localization.CONTEXT,
        description="Keep manual widget shapes, transforms, colors, display settings and Bone Collection assignments.",
        default=True,
        get=lambda self: _m_rules.keep_rig_option_value(self, "shapes"),
        set=lambda self, value: self.__setitem__("keep_rig_shapes", bool(value)),
    )
    keep_rig_relations: bpy.props.BoolProperty(
        options={"HIDDEN"},
        name="Relations",
        translation_context=_m_localization.CONTEXT,
        description="Keep a manually assigned IK target parent when it is a compatible CTRL or MCH bone.",
        default=True,
        get=lambda self: _m_rules.keep_rig_option_value(self, "relations"),
        set=lambda self, value: self.__setitem__("keep_rig_relations", bool(value)),
    )
    keep_rig_weights: bpy.props.BoolProperty(
        name="Weights",
        translation_context=_m_localization.CONTEXT,
        description="Keep painted RIG vertex weights when rebuilding the same deform groups. Turn off to change their subdivision layout.",
        default=True,
        get=lambda self: _m_rules.keep_rig_option_value(self, "weights"),
        set=lambda self, value: self.__setitem__("keep_rig_weights", bool(value)),
    )
    preserve_generated_constraints: bpy.props.BoolProperty(
        options={"HIDDEN"},
        get=lambda self: _m_rules.keeps_rig_override(self, "constraints"),
        set=lambda self, value: _m_rules.set_legacy_keep_rig_override(self, "constraints", value),
    )
    preserve_generated_shapes: bpy.props.BoolProperty(
        options={"HIDDEN"},
        get=lambda self: _m_rules.keeps_rig_override(self, "shapes"),
        set=lambda self, value: _m_rules.set_legacy_keep_rig_override(self, "shapes", value),
    )
    shape_collection: bpy.props.EnumProperty(
        description="Choose the collection that supplies the custom shape objects.",
        name="Collection",
        items=_m_shapes.shape_collection_enum_items,
        default=0,
        update=_m_shapes.update_shape_collection,
    )

    fk_shape_object: bpy.props.EnumProperty(description="Choose the mesh object displayed as this control's shape.", name="Shape", items=_m_shapes.fk_shape_object_items, default=0)
    fk_shape_transforms_collapsed: bpy.props.BoolProperty(description="Show or hide the shape transform settings.", name="Transforms", default=True)
    fk_shape_color: bpy.props.EnumProperty(description="Choose a color palette for this control.", name="Color", items=_m_shapes.BONE_COLOR_ITEMS)
    fk_shape_color_normal: bpy.props.FloatVectorProperty(description="Set the color of an unselected control.", name="Regular", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))
    fk_shape_color_select: bpy.props.FloatVectorProperty(description="Set the color of a selected control.", name="Select", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.55, 0.1))
    fk_shape_color_active: bpy.props.FloatVectorProperty(description="Set the color of the active control.", name="Active", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.8, 0.2))
    fk_shape_translation: bpy.props.FloatVectorProperty(description="Offset the displayed shape without moving the bone.", name="Translation", size=3)
    fk_shape_rotation: bpy.props.FloatVectorProperty(description="Rotate the displayed shape without rotating the bone.", name="Rotation", size=3, subtype="EULER")
    fk_shape_scale: bpy.props.FloatVectorProperty(description="Scale the displayed shape independently on each axis.", name="Scale", size=3, default=(1.0, 1.0, 1.0), min=0.001)
    fk_shape_uniform_scale: bpy.props.FloatProperty(description="Scale the displayed shape uniformly on all axes.", name="Scale", default=1.0, min=0.001)
    fk_shape_translation_y: bpy.props.FloatProperty(description="Offset the displayed shape along the bone's local Y axis.", name="Translation Y", default=0.5)

    ik_shape_object: bpy.props.EnumProperty(description="Choose the mesh object displayed as this control's shape.", name="Shape", items=_m_shapes.ik_shape_object_items, default=0)
    ik_shape_transforms_collapsed: bpy.props.BoolProperty(description="Show or hide the shape transform settings.", name="Transforms", default=True)
    ik_shape_color: bpy.props.EnumProperty(description="Choose a color palette for this control.", name="Color", items=_m_shapes.BONE_COLOR_ITEMS)
    ik_shape_color_normal: bpy.props.FloatVectorProperty(description="Set the color of an unselected control.", name="Regular", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))
    ik_shape_color_select: bpy.props.FloatVectorProperty(description="Set the color of a selected control.", name="Select", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.55, 0.1))
    ik_shape_color_active: bpy.props.FloatVectorProperty(description="Set the color of the active control.", name="Active", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.8, 0.2))
    ik_shape_translation: bpy.props.FloatVectorProperty(description="Offset the displayed shape without moving the bone.", name="Translation", size=3)
    ik_shape_rotation: bpy.props.FloatVectorProperty(description="Rotate the displayed shape without rotating the bone.", name="Rotation", size=3, subtype="EULER")
    ik_shape_scale: bpy.props.FloatVectorProperty(description="Scale the displayed shape independently on each axis.", name="Scale", size=3, default=(1.0, 1.0, 1.0), min=0.001)
    ik_shape_uniform_scale: bpy.props.FloatProperty(description="Scale the displayed shape uniformly on all axes.", name="Scale", default=1.0, min=0.001)
    ik_shape_translation_y: bpy.props.FloatProperty(description="Offset the displayed shape along the bone's local Y axis.", name="Translation Y", default=0.0)

    spl_shape_object: bpy.props.EnumProperty(description="Choose the mesh object displayed as this control's shape.", name="Shape", items=_m_shapes.spl_shape_object_items, default=0)
    spl_shape_transforms_collapsed: bpy.props.BoolProperty(description="Show or hide the shape transform settings.", name="Transforms", default=True)
    spl_shape_color: bpy.props.EnumProperty(description="Choose a color palette for this control.", name="Color", items=_m_shapes.BONE_COLOR_ITEMS, default=_m_common.DEFAULT_SHAPE_SETTINGS["spl"][1])
    spl_shape_color_normal: bpy.props.FloatVectorProperty(description="Set the color of an unselected control.", name="Regular", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))
    spl_shape_color_select: bpy.props.FloatVectorProperty(description="Set the color of a selected control.", name="Select", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.55, 0.1))
    spl_shape_color_active: bpy.props.FloatVectorProperty(description="Set the color of the active control.", name="Active", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.8, 0.2))
    spl_shape_translation: bpy.props.FloatVectorProperty(description="Offset the displayed shape without moving the bone.", name="Translation", size=3)
    spl_shape_rotation: bpy.props.FloatVectorProperty(description="Rotate the displayed shape without rotating the bone.", name="Rotation", size=3, subtype="EULER", default=(math.pi / 2.0, 0.0, 0.0))
    spl_shape_scale: bpy.props.FloatVectorProperty(description="Scale the displayed shape independently on each axis.", name="Scale", size=3, default=(1.0, 1.0, 1.0), min=0.001)
    spl_shape_uniform_scale: bpy.props.FloatProperty(description="Scale the displayed shape uniformly on all axes.", name="Scale", default=1.0, min=0.001)
    spl_shape_translation_y: bpy.props.FloatProperty(description="Offset the displayed shape along the bone's local Y axis.", name="Translation Y", default=0.0)

    tweak_shape_object: bpy.props.EnumProperty(description="Choose the mesh object displayed as this control's shape.", name="Shape", items=_m_shapes.tweak_shape_object_items, default=0)
    tweak_shape_transforms_collapsed: bpy.props.BoolProperty(description="Show or hide the shape transform settings.", name="Transforms", default=True)
    tweak_shape_color: bpy.props.EnumProperty(description="Choose a color palette for this control.", name="Color", items=_m_shapes.BONE_COLOR_ITEMS)
    tweak_shape_color_normal: bpy.props.FloatVectorProperty(description="Set the color of an unselected control.", name="Regular", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))
    tweak_shape_color_select: bpy.props.FloatVectorProperty(description="Set the color of a selected control.", name="Select", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.55, 0.1))
    tweak_shape_color_active: bpy.props.FloatVectorProperty(description="Set the color of the active control.", name="Active", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.8, 0.2))
    tweak_shape_translation: bpy.props.FloatVectorProperty(description="Offset the displayed shape without moving the bone.", name="Translation", size=3)
    tweak_shape_rotation: bpy.props.FloatVectorProperty(description="Rotate the displayed shape without rotating the bone.", name="Rotation", size=3, subtype="EULER")
    tweak_shape_scale: bpy.props.FloatVectorProperty(description="Scale the displayed shape independently on each axis.", name="Scale", size=3, default=(1.0, 1.0, 1.0), min=0.001)
    tweak_shape_uniform_scale: bpy.props.FloatProperty(description="Scale the displayed shape uniformly on all axes.", name="Scale", default=1.0, min=0.001)
    tweak_shape_translation_y: bpy.props.FloatProperty(description="Offset the displayed shape along the bone's local Y axis.", name="Translation Y", default=0.0)

    bb_shape_object: bpy.props.EnumProperty(description="Choose the mesh object displayed as this control's shape.", name="Shape", items=_m_shapes.bb_shape_object_items, default=0)
    bb_shape_transforms_collapsed: bpy.props.BoolProperty(description="Show or hide the shape transform settings.", name="Transforms", default=True)
    bb_shape_color: bpy.props.EnumProperty(description="Choose a color palette for this control.", name="Color", items=_m_shapes.BONE_COLOR_ITEMS)
    bb_shape_color_normal: bpy.props.FloatVectorProperty(description="Set the color of an unselected control.", name="Regular", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))
    bb_shape_color_select: bpy.props.FloatVectorProperty(description="Set the color of a selected control.", name="Select", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.55, 0.1))
    bb_shape_color_active: bpy.props.FloatVectorProperty(description="Set the color of the active control.", name="Active", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.8, 0.2))
    bb_shape_translation: bpy.props.FloatVectorProperty(description="Offset the displayed shape without moving the bone.", name="Translation", size=3)
    bb_shape_rotation: bpy.props.FloatVectorProperty(description="Rotate the displayed shape without rotating the bone.", name="Rotation", size=3, subtype="EULER")
    bb_shape_scale: bpy.props.FloatVectorProperty(description="Scale the displayed shape independently on each axis.", name="Scale", size=3, default=(1.0, 1.0, 1.0), min=0.001)
    bb_shape_uniform_scale: bpy.props.FloatProperty(description="Scale the displayed shape uniformly on all axes.", name="Scale", default=1.0, min=0.001)
    bb_shape_translation_y: bpy.props.FloatProperty(description="Offset the displayed shape along the bone's local Y axis.", name="Translation Y", default=0.0)

    tgt_shape_object: bpy.props.EnumProperty(description="Choose the mesh object displayed as this control's shape.", name="Shape", items=_m_shapes.tgt_shape_object_items, default=0)
    tgt_shape_transforms_collapsed: bpy.props.BoolProperty(description="Show or hide the shape transform settings.", name="Transforms", default=True)
    tgt_shape_color: bpy.props.EnumProperty(description="Choose a color palette for this control.", name="Color", items=_m_shapes.BONE_COLOR_ITEMS, default=_m_common.DEFAULT_SHAPE_SETTINGS["tgt"][1])
    tgt_shape_color_normal: bpy.props.FloatVectorProperty(description="Set the color of an unselected control.", name="Regular", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(0.8, 0.8, 0.8))
    tgt_shape_color_select: bpy.props.FloatVectorProperty(description="Set the color of a selected control.", name="Select", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.55, 0.1))
    tgt_shape_color_active: bpy.props.FloatVectorProperty(description="Set the color of the active control.", name="Active", subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0, default=(1.0, 0.8, 0.2))
    tgt_shape_translation: bpy.props.FloatVectorProperty(description="Offset the displayed shape without moving the bone.", name="Translation", size=3)
    tgt_shape_rotation: bpy.props.FloatVectorProperty(description="Rotate the displayed shape without rotating the bone.", name="Rotation", size=3, subtype="EULER")
    tgt_shape_scale: bpy.props.FloatVectorProperty(description="Scale the displayed shape independently on each axis.", name="Scale", size=3, default=(1.0, 1.0, 1.0), min=0.001)
    tgt_shape_uniform_scale: bpy.props.FloatProperty(description="Scale the displayed shape uniformly on all axes.", name="Scale", default=1.0, min=0.001)
    tgt_shape_translation_y: bpy.props.FloatProperty(description="Offset the displayed shape along the bone's local Y axis.", name="Translation Y", default=0.0)
    bbone_segments: bpy.props.IntProperty(
        description=f"Set the number of B-Bone segments used for smooth deformation. {_m_common.EXPORT_DEFORMATION_ADVICE}",
        name="BB-Segments",
        translation_context=_m_localization.CONTEXT,
        default=1,
        min=1,
        max=64,
        update=_m_rules.update_bbone_segments,
    )

class ShotRigProperties(bpy.types.PropertyGroup):
    meta_object: bpy.props.PointerProperty(
        name="META",
        description="Meta armature used as the rig source",
        type=bpy.types.Object,
        poll=_m_common.armature_object_poll,
        update=_m_pairing.update_meta_object,
    )

    rig_object: bpy.props.PointerProperty(
        name="RIG",
        description="Generated rig armature",
        type=bpy.types.Object,
        poll=_m_common.armature_object_poll,
        update=_m_pairing.update_rig_object,
    )
    retarget_owner_object: bpy.props.PointerProperty(
        name="Retarget Owner",
        type=bpy.types.Object,
        poll=_m_common.armature_object_poll,
        options={"HIDDEN"},
    )

    bone_rules: bpy.props.CollectionProperty(type=ShotRigBoneRule)
    loaded_meta_name: bpy.props.StringProperty(
        default="",
        options={"HIDDEN"},
    )
    pole_target_search_items: bpy.props.CollectionProperty(
        type=ShotRigPoleTargetSearchItem,
        options={"HIDDEN"},
    )
    active_rule_index: bpy.props.IntProperty(
        name="Selected Block",
        description="Select a Bone Block or Collection Block",
        default=-1,
        min=-1,
        options=set(),
        update=_m_handlers.update_active_rule_index,
    )
    active_meta_bone_name: bpy.props.StringProperty(default="")
    bone_list_selection_cleared: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    bone_list_auto_collection: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    bone_list_selection_revision: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    generated_ui_active_rule_index: bpy.props.IntProperty(
        name="Selected Generated UI Block",
        default=-1,
        options={"HIDDEN"},
    )
    generated_ui_active_block_kind: bpy.props.StringProperty(
        name="Selected Generated UI Block Type",
        default="",
        options={"HIDDEN"},
    )
    status_message: bpy.props.StringProperty(default="")
    status_is_error: bpy.props.BoolProperty(default=False)
    status_severity: bpy.props.EnumProperty(
        items=(
            ("INFO", "Info", "Standard action information"),
            ("WARNING", "Warning", "A non-blocking warning"),
            ("ERROR", "Error", "A blocking error"),
        ),
        default="INFO",
        options={"HIDDEN"},
    )
    messages_collapsed: bpy.props.BoolProperty(
        description="Show or hide progress and operation messages",
        default=False,
    )

def active_edit_bone_name(context):
    obj = _m_pairing.get_context_armature(context)
    if obj and context.mode == "EDIT_ARMATURE":
        try:
            bone = obj.data.edit_bones.active
            if bone:
                return bone.name
            for edit_bone in obj.data.edit_bones:
                if edit_bone.select:
                    return edit_bone.name
        except (AttributeError, RuntimeError):
            pass

    bone = context.active_bone
    return bone.name if bone else ""

def redraw_view3d_areas(context):
    screen = context.screen
    if not screen:
        return

    for area in screen.areas:
        if area.type == "VIEW_3D":
            area.tag_redraw()

def find_active_rule_index(meta_obj, rules, active_bone_name):
    if not active_bone_name:
        return -1

    for index, rule in enumerate(rules):
        if rule.bone_name == active_bone_name:
            return index

    return -1

BONE_BLOCK_KEEP_OPTIONS = {"keep_rig_" + option for option in _m_rules.KEEP_RIG_OPTIONS}
BONE_BLOCK_RELATION_FLAGS = {"hide_children", "hide_parent", "remove_parent", "switch_parent"}


def bone_shape_is_enabled(rule, kind):
    if kind in {"fk", "ik", "spl"}:
        return not rule.target and getattr(rule, "spline_ik" if kind == "spl" else kind)
    if kind == "bb":
        return rule.deform and rule.bbone_segments > 1
    if kind == "tweak":
        return rule.tweak
    return kind == "tgt" and rule.target


def bone_shape_scale_is_available(rule, kind):
    return (bone_shape_is_enabled(rule, kind) and rule.shape_collection != "__NONE__"
            and getattr(rule, f"{kind}_shape_object") != "__NONE__")


def bone_block_flag_is_available(rule, flag):
    if flag == "snap_mapping":
        return rule.ik and not rule.target
    if flag == "snap_compensate":
        return rule.snap_mapping and rule.ik and rule.fk and not rule.target
    if flag == "snap_shared_rotation":
        return rule.target
    if flag == "tweak_dynamics":
        return rule.tweak
    if flag in BONE_BLOCK_KEEP_OPTIONS:
        return rule.keep_rig_overrides
    if flag == "smooth_bb_angle":
        return rule.deform and rule.bbone_segments > 1
    if flag == "subdivide_weights":
        return rule.deform and rule.subdivide > 0
    if flag in BONE_BLOCK_RELATION_FLAGS:
        return rule.relations
    if flag == "keep_deform_bones":
        return rule.deform and rule.relations and (rule.hide_children or rule.hide_parent)
    if flag == "target":
        return not (rule.fk or rule.ik or rule.spline_ik)
    if flag in {"fk", "ik", "spline_ik", "damped_track"}:
        return not rule.target and (flag != "damped_track" or rule.fk)
    return True


def selected_meta_bones_without_blocks(context, meta, rules):
    if meta is None or _m_pairing.get_context_armature(context) != meta:
        return []
    existing_names = {rule.bone_name for rule in rules if not rule.is_collection_block}
    existing_uids = {rule.bone_uid for rule in rules
                     if not rule.is_collection_block and rule.bone_uid}
    if context.mode == "EDIT_ARMATURE":
        bones = [bone for bone in meta.data.edit_bones if bone.select]
        active = meta.data.edit_bones.active
        if not bones and active is not None and (active.select_head or active.select_tail):
            bones = [active]
    else:
        bones = [meta.data.bones[bone.name] for bone in meta.pose.bones
                 if bone.select and bone.name in meta.data.bones]
    return [bone for bone in bones if bone.name not in existing_names
            and (not bone.get(_m_common.BONE_UID_KEY, "")
                 or bone.get(_m_common.BONE_UID_KEY, "") not in existing_uids)]

class SHOTRIG_OT_add_bone_rule(bpy.types.Operator):
    bl_idname = "shot_rig.add_bone_rule"
    bl_label = "Add Bone Block"
    bl_description = _m_common.sidebar_shortcut_description(
        "Add Bone Blocks to selected META bones that do not already have a block",
        "ADD",
    ) + "\n" + _m_common.sidebar_shortcut_description(
        "Add Bone Blocks with the settings copied from a Bone Block", "ADD_COPIED",
    )
    bl_options = {"UNDO"}

    from_clipboard: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        obj = _m_pairing.get_context_armature(context)
        return (
            context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}
            and obj is not None
            and _m_pairing.linked_rig_for_meta(obj) is not None
            and obj == _m_common.get_props(context).meta_object
            and bool(selected_meta_bones_without_blocks(context, obj, _m_common.get_props(context).bone_rules))
        )

    def execute(self, context):
        clipboard = _m_common.BONE_RULE_CLIPBOARD if self.from_clipboard else None
        if clipboard is not None and (
            clipboard.get("kind") == "COLLECTION"
            or not clipboard.get("source_bone")
            or not isinstance(clipboard.get("values"), dict)
            or not clipboard["values"]
        ):
            _m_common.set_status(context, "Copy a Bone Block with Ctrl+C before using Ctrl+B.")
            return {"CANCELLED"}
        try:
            return self.add_rule(context, clipboard)
        except Exception as error:
            message = f"Could not add Bone Block: {error}"
            _m_common.set_status(context, message, True)
            return {"CANCELLED"}

    def add_rule(self, context, clipboard):
        
        props = _m_common.get_props(context)
        active = _m_pairing.get_context_armature(context)
        if active is None or active.type != "ARMATURE":
            raise RuntimeError("Select a META Armature.")
        linked_rig = _m_pairing.linked_rig_for_meta(active)
        if linked_rig is None:
            raise RuntimeError("Create a Shot_Rig META/RIG pair first.")

        _m_storage.ensure_bone_rules_loaded_for_meta(
            props,
            active,
            linked_rig,
        )

        bone_source = active.data.edit_bones if active.mode == "EDIT" else active.data.bones
        active_bone = bone_source.active
        selected_bones = selected_meta_bones_without_blocks(context, active, props.bone_rules)
        if not selected_bones:
            return {"CANCELLED"}
        # A click on Add can arrive before the viewport selection timer.
        _m_handlers.sync_active_rule_index(active, props)

        if clipboard is None:
            try:
                _m_shapes.ensure_widget_collection(context.scene)
            except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                _m_common.set_status(context, f"Default Bone Shapes could not be initialized: {error}", True)
        else:
            source_name = clipboard["source_bone"]
            mirrored_name = _m_common.flip_side_name(source_name)
            values = dict(clipboard["values"])
            values["enabled"] = clipboard.get("local_enabled", values.get("enabled", True))
            values.pop("collection_group", None)
            values.pop("subcollection_group", None)

        existing_by_uid = {
            rule.bone_uid: index
            for index, rule in enumerate(props.bone_rules)
            if rule.bone_uid
        }
        existing_by_name = {
            rule.bone_name: index
            for index, rule in enumerate(props.bone_rules)
            if rule.bone_name
        }
        added_names = []
        selected_rule_indices = {}
        destination_uid = (
            props.bone_rules[props.active_rule_index].collection_uid
            if 0 <= props.active_rule_index < len(props.bone_rules)
            and props.bone_rules[props.active_rule_index].is_collection_block
            else ""
        )

        for bone in selected_bones:
            bone_uid = _m_shapes.ensure_unique_bone_uid(active, bone)
            existing_index = (
                existing_by_uid.get(bone_uid)
                if bone_uid
                else None
            )
            if existing_index is None:
                existing_index = existing_by_name.get(bone.name)
            if existing_index is not None:
                selected_rule_indices[bone.name] = existing_index
                continue

            rule = props.bone_rules.add()
            _m_storage.mark_rule_owner(rule, active)
            rule.parent_collection_uid = destination_uid
            rule.collection_tree_migrated = True
            rule.bone_name = bone.name
            rule.bone_uid = bone_uid
            if clipboard is not None:
                previous = _m_common.IS_UPDATING_RULE_DEPENDENCIES
                _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
                try:
                    _m_pairing.apply_bone_rule_values(rule, values, source_name, bone.name, active)
                    for identifier, value in (clipboard.get("dependency_state") or {}).items():
                        if identifier in _m_common.BLOCK_COPY_DEPENDENCY_STATE_PROPERTIES:
                            setattr(rule, identifier, value)
                    if mirrored_name == source_name or mirrored_name != bone.name:
                        rule.block_label = ""
                    inherited_name = rule.block_label.strip() or bone.name
                    if clipboard.get("chain_name_is_inherited") or not rule.rig_chain_name:
                        rule.rig_chain_name = inherited_name
                    rule.rig_chain_inherited_name = inherited_name
                finally:
                    _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous
            else:
                rule.rig_chain_name = bone.name
                rule.enabled = True
                rule.include_children = True
                rule.deform = bone.use_deform
                rule.fk = True
                rule.bbone_segments = max(1, bone.bbone_segments)

                try:
                    rule.shape_collection = _m_common.WGT_COLLECTION_NAME
                    for shape_type, (shape_object, shape_color) in _m_common.DEFAULT_SHAPE_SETTINGS.items():
                        setattr(rule, f"{shape_type}_shape_object", shape_object)
                        setattr(rule, f"{shape_type}_shape_color", shape_color)
                    rule.fk_shape_translation_y = 0.5
                except (AttributeError, RuntimeError, TypeError, ValueError):
                    pass

            _m_rules.update_meta_bone_color(rule, context)
            rule_index = len(props.bone_rules) - 1
            selected_rule_indices[bone.name] = rule_index
            existing_by_uid[bone_uid] = rule_index
            existing_by_name[bone.name] = rule_index
            added_names.append(bone.name)

        preferred_name = (
            active_bone.name
            if active_bone and active_bone.name in selected_rule_indices
            else selected_bones[-1].name
        )
        props.active_rule_index = selected_rule_indices[preferred_name]
        props.active_meta_bone_name = preferred_name

        if added_names:
            _m_common.set_status(
                context,
                (
                    f"Added {len(added_names)} Bone Block"
                    f"{'' if len(added_names) == 1 else 's'}: "
                    + ", ".join(added_names)
                    + (f" (settings from {source_name})" if clipboard is not None else "")
                ),
            )
        else:
            _m_common.set_status(context, "All selected bones already have Bone Blocks.")

        _m_storage.save_bone_rules_to_meta(props, active, force=True)
        redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_copy_bone_rule(bpy.types.Operator):
    bl_idname = "shot_rig.copy_bone_rule"
    bl_label = "Copy Bone Block"
    bl_description = _m_common.sidebar_shortcut_description(
        "Copy the selected Bone Block or a Collection Block with its nested contents",
        "COPY",
    )
    bl_options = {"INTERNAL"}

    index: bpy.props.IntProperty()
    rule_uid: bpy.props.StringProperty(default="")

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}

    def execute(self, context):
        
        props = _m_common.get_props(context)
        meta_obj = _m_pairing.get_context_armature(context) or props.meta_object
        if meta_obj is None or meta_obj.type != "ARMATURE":
            _m_common.set_status(context, "The META Armature was not found.", True)
            return {"CANCELLED"}
        linked_rig = _m_pairing.linked_rig_for_meta(meta_obj)
        if linked_rig is None:
            _m_common.set_status(context, "Open a paired META Armature.", True)
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(
            props,
            meta_obj,
            linked_rig,
        )

        rule = next(
            (
                candidate
                for candidate in props.bone_rules
                if self.rule_uid
                and candidate.bone_uid == self.rule_uid
            ),
            None,
        )
        if rule is None and 0 <= self.index < len(props.bone_rules):
            rule = props.bone_rules[self.index]
        if rule is None:
            _m_common.set_status(context, "Bone Block was not found.", True)
            return {"CANCELLED"}

        if rule.is_collection_block:
            _m_common.BONE_RULE_CLIPBOARD = collection_block_copy_payload(rule, props.bone_rules, meta_obj)
            _m_common.set_status(context, f"Copied Collection Block: {rule.collection_title}")
            return {"FINISHED"}
        if rule.shape_collection == _m_common.WGT_COLLECTION_NAME:
            _m_shapes.ensure_widget_collection(context.scene)
        _m_common.BONE_RULE_CLIPBOARD = _m_storage.bone_rule_copy_payload(rule, meta_obj)
        _m_common.set_status(context, f"Copied Bone Block: {_m_common.BONE_RULE_CLIPBOARD['source_bone']}")
        return {"FINISHED"}

class SHOTRIG_OT_paste_bone_rule(bpy.types.Operator):
    bl_idname = "shot_rig.paste_bone_rule"
    bl_label = "Paste Bone Block"
    bl_description = "Paste copied settings into this Bone Block"
    bl_options = {"INTERNAL", "UNDO"}

    index: bpy.props.IntProperty()
    rule_uid: bpy.props.StringProperty(default="")

    @classmethod
    def poll(cls, context):
        return bool(
            context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}
            and _m_common.BONE_RULE_CLIPBOARD.get("values")
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        meta_obj = _m_pairing.get_context_armature(context) or props.meta_object
        if meta_obj is None or meta_obj.type != "ARMATURE":
            _m_common.set_status(context, "The META Armature was not found.", True)
            return {"CANCELLED"}
        linked_rig = _m_pairing.linked_rig_for_meta(meta_obj)
        if linked_rig is None:
            _m_common.set_status(context, "Open a paired META Armature.", True)
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(
            props,
            meta_obj,
            linked_rig,
        )

        rule = next(
            (
                candidate
                for candidate in props.bone_rules
                if self.rule_uid
                and candidate.bone_uid == self.rule_uid
            ),
            None,
        )
        if rule is None and 0 <= self.index < len(props.bone_rules):
            rule = props.bone_rules[self.index]
        if rule is None:
            _m_common.set_status(context, "Target Bone Block was not found.", True)
            return {"CANCELLED"}
        if not _m_storage.rule_belongs_to_meta(rule, meta_obj):
            _m_common.set_status(context, "Target Bone Block belongs to another META.", True)
            return {"CANCELLED"}

        values = _m_common.BONE_RULE_CLIPBOARD.get("values")
        if not isinstance(values, dict):
            _m_common.set_status(context, "The Bone Block clipboard is invalid.", True)
            return {"CANCELLED"}

        bone_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        bone = _m_shapes.find_bone_by_name(meta_obj, bone_name)
        if bone is None:
            _m_common.set_status(context, "The bone linked to this Bone Block was not found.", True)
            return {"CANCELLED"}

        bone_uid = _m_shapes.ensure_unique_bone_uid(meta_obj, bone)
        preserved_label = rule.block_label
        source_name = str(_m_common.BONE_RULE_CLIPBOARD.get("source_bone", ""))
        is_mirror_target = bool(
            source_name
            and _m_common.flip_side_name(source_name) != source_name
            and _m_common.flip_side_name(source_name) == bone_name
        )
        _m_pairing.apply_bone_rule_values(
            rule,
            values,
            source_name,
            bone_name,
            meta_obj,
        )
        if not is_mirror_target:
            rule.block_label = preserved_label
        rule.bone_name = bone_name
        rule.bone_uid = bone_uid
        inherited_name = rule.block_label.strip() or bone_name
        if _m_common.BONE_RULE_CLIPBOARD.get("chain_name_is_inherited", False):
            rule.rig_chain_name = inherited_name
        rule.rig_chain_inherited_name = inherited_name

        _m_rules.update_meta_bone_color(rule, context)
        _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True)
        _m_common.set_status(context, f"Pasted Bone Block to: {bone_name}")
        redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_copy_bone_rule_set(bpy.types.Operator):
    bl_idname = "shot_rig.copy_bone_rule_set"
    bl_label = "Copy Enabled Bone Blocks"
    bl_description = "Copy enabled Bone Blocks and Collection Blocks, including hierarchy and icon colors"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}

    def execute(self, context):
        
        props = _m_common.get_props(context)
        meta_obj = _m_pairing.get_context_armature(context) or props.meta_object
        if meta_obj is None or meta_obj.type != "ARMATURE":
            _m_common.set_status(context, "The META Armature was not found.", True)
            return {"CANCELLED"}
        linked_rig = _m_pairing.linked_rig_for_meta(meta_obj)
        if linked_rig is None:
            _m_common.set_status(context, "Open a paired META Armature.", True)
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(
            props,
            meta_obj,
            linked_rig,
        )

        _m_storage.save_bone_rules_to_meta(props, meta_obj)
        if any(
            rule.enabled
            and rule.shape_collection == _m_common.WGT_COLLECTION_NAME
            for rule in props.bone_rules
        ):
            _m_shapes.ensure_widget_collection(context.scene)
        blocks = []
        rules = props.bone_rules
        for rule in rules:
            if rule.is_collection_block:
                if not rule.local_enabled or any(not f.local_enabled for f in collection_block_ancestors(rule, rules)):
                    continue
                entry = collection_folder_clipboard_entry(rule)
                entry.update(
                    group_name=_m_handlers.stored_generated_ui_group_name(rule)
                    if rule.generated_ui_group_name_is_custom else "",
                    group_order=rule.generated_ui_group_order,
                    group_hidden=rule.generated_ui_group_hidden,
                    dissolved=rule.generated_ui_group_dissolved,
                )
            elif rule.enabled:
                entry = _m_storage.bone_rule_copy_payload(rule, meta_obj)
                entry.update(folder=False, parent=rule.parent_collection_uid)
            else:
                continue
            entry["ui_parents"] = {
                attr: getattr(rule, attr)
                for attr in ("generated_ui_group_parent_uid", "generated_ui_parent_uid",
                             "switch_parent_ui_parent_uid", "custom_properties_ui_parent_uid")
            }
            blocks.append(entry)

        if not blocks:
            _m_common.set_status(
                context,
                "No enabled Bone Blocks to copy.",
                True,
            )
            return {"CANCELLED"}

        _m_common.BONE_RULE_SET_CLIPBOARD = {
            "blocks": blocks,
            "source_meta": meta_obj.name,
        }
        folders = sum(entry["folder"] for entry in blocks)
        _m_common.set_status(context, f"Copied {len(blocks) - folders} Bone Blocks and "
                             f"{folders} Collection Blocks from {meta_obj.name}.")
        return {"FINISHED"}

class SHOTRIG_OT_paste_bone_rule_set(bpy.types.Operator):
    bl_idname = "shot_rig.paste_bone_rule_set"
    bl_label = "Paste Bone Blocks"
    bl_description = "Match META bones and collections by name, restoring hierarchy and icon colors"
    bl_options = {"INTERNAL", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(
            context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}
            and _m_common.BONE_RULE_SET_CLIPBOARD.get("blocks")
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        meta_obj = _m_pairing.get_context_armature(context)
        blocks = _m_common.BONE_RULE_SET_CLIPBOARD.get("blocks")
        if meta_obj is None or meta_obj.type != "ARMATURE":
            _m_common.set_status(context, "Open the target META Armature.", True)
            return {"CANCELLED"}
        if not isinstance(blocks, list) or not blocks:
            _m_common.set_status(context, "The Bone Blocks clipboard is empty.", True)
            return {"CANCELLED"}
        linked_rig = _m_pairing.linked_rig_for_meta(meta_obj)
        if linked_rig is None:
            _m_common.set_status(context, "Open a paired META Armature.", True)
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(
            props,
            meta_obj,
            linked_rig,
        )

        rules = props.bone_rules
        # Folders and bones have separate namespaces (e.g. a folder and a
        # bone both named Head). Never import source IDs into the new META.
        folders = {r.collection_title: i for i, r in enumerate(rules) if r.is_collection_block}
        bones = {_m_shapes.resolved_rule_bone_name(meta_obj, r): i
                 for i, r in enumerate(rules) if not r.is_collection_block}
        destinations, skipped = [], []
        mapping = {"": "", "__META__": "__META__"}
        previous = _m_common.IS_UPDATING_RULE_DEPENDENCIES
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
        try:
            # Allocate all rows before resolving parents or pole references.
            # Adding RNA rows can invalidate existing wrappers, so keep indices.
            for entry in blocks:
                folder = entry.get("folder")
                name = entry["title"] if folder else entry["source_bone"]
                lookup = folders if folder else bones
                if not folder:
                    bone = _m_shapes.find_bone_by_name(meta_obj, name)
                    if bone is None:
                        skipped.append(name)
                        continue
                if name not in lookup:
                    lookup[name] = len(rules)
                    rule = rules.add()
                    _m_storage.mark_rule_owner(rule, meta_obj)
                    if folder:
                        rule.is_collection_block = True
                        rule.collection_uid = uuid.uuid4().hex
                        rule.collection_title = name
                    else:
                        rule.bone_name = name
                index = lookup[name]
                rule = rules[index]
                if folder:
                    mapping[entry["uid"]] = rule.collection_uid
                else:
                    rule.bone_uid = _m_shapes.ensure_unique_bone_uid(meta_obj, bone)
                    rule.target = bool(entry["values"].get("target"))
                destinations.append((entry, index))

            for entry, index in destinations:
                rule = rules[index]
                if entry.get("folder"):
                    rule.block_color = entry["color"]
                    rule.collection_expanded = entry["expanded"]
                    rule.generated_ui_group_order = entry["group_order"]
                    rule.generated_ui_group_hidden = entry["group_hidden"]
                    rule.generated_ui_group_dissolved = entry["dissolved"]
                    rule.generated_ui_group_name = entry["group_name"]
                    rule.generated_ui_group_name_is_custom = bool(entry["group_name"])
                    rule.generated_ui_built_collection_title = rule.collection_title
                else:
                    name = entry["source_bone"]
                    _m_pairing.apply_bone_rule_values(rule, entry["values"], name, name, meta_obj)
                    for key, value in entry["dependency_state"].items():
                        setattr(rule, key, value)
                    inherited = rule.block_label.strip() or name
                    if entry["chain_name_is_inherited"]:
                        rule.rig_chain_name = inherited
                    rule.rig_chain_inherited_name = inherited
                rule.local_enabled = True
                rule.collection_tree_migrated = True
                rule.parent_collection_uid = mapping.get(entry["parent"], "")
                for attr, uid in entry["ui_parents"].items():
                    setattr(rule, attr, mapping.get(uid, "__META__"))

            # Preserve the source order even when updating existing rows,
            # without changing the slots of unrelated destination blocks.
            order = [index for _, index in destinations]
            current = list(range(len(rules)))
            desired = current.copy()
            for position, index in zip(sorted(order), order):
                desired[position] = index
            for position, index in enumerate(desired):
                if current[position] != index:
                    source = current.index(index)
                    rules.move(source, position)
                    current.insert(position, current.pop(source))
            if 0 <= props.active_rule_index < len(rules):
                props.active_rule_index = desired.index(props.active_rule_index)
            sync_collection_block_groups(rules)
        finally:
            _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous
        _m_rules.sync_rule_references(meta_obj, rules)
        _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True)
        folder_count = sum(bool(entry["folder"]) for entry, _ in destinations)
        message = (f"Pasted {len(destinations) - folder_count} Bone Blocks and "
                   f"{folder_count} Collection Blocks into {meta_obj.name}.")
        if skipped:
            message += "\nSkipped missing META bones: " + ", ".join(skipped)
        _m_common.set_status(context, message, bool(skipped))
        redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_remove_bone_rule(bpy.types.Operator):
    bl_idname = "shot_rig.remove_bone_rule"
    bl_label = "Remove"
    bl_description = _m_common.REMOVE_BLOCK_TIP
    bl_options = {"UNDO"}

    index: bpy.props.IntProperty()

    def execute(self, context):
        props = _m_common.get_props(context)
        meta_obj = _m_pairing.get_context_armature(context) or props.meta_object
        if meta_obj is None or meta_obj.type != "ARMATURE":
            _m_common.set_status(context, "The META Armature was not found.", True)
            return {"CANCELLED"}
        linked_rig = _m_pairing.linked_rig_for_meta(meta_obj)
        if linked_rig is None:
            _m_common.set_status(context, "Open a paired META Armature.", True)
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(
            props,
            meta_obj,
            linked_rig,
        )

        if 0 <= self.index < len(props.bone_rules):
            rule = props.bone_rules[self.index]
            if rule.is_collection_block:
                return bpy.ops.shot_rig.collection_block(
                    "INVOKE_DEFAULT", action="DELETE", index=self.index,
                )
            if not _m_storage.rule_belongs_to_meta(rule, meta_obj):
                _m_common.set_status(context, "Bone Block belongs to another META.", True)
                return {"CANCELLED"}
            bone_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
            props.bone_rules.remove(self.index)
            _m_rules.reset_meta_bone_color(meta_obj, bone_name)
            props.active_rule_index = (
                min(self.index, len(props.bone_rules) - 1)
                if props.bone_rules
                else -1
            )
            if not props.bone_rules:
                props.active_meta_bone_name = ""
                _m_storage.clear_bone_rule_payload_cache(meta_obj)
            _m_storage.save_bone_rules_to_meta(
                props,
                meta_obj,
                force=True,
            )
        return {"FINISHED"}

def bone_block_move_plan(rules, index, direction):
    """One read-only source of truth for button availability and execution."""
    if not 0 <= index < len(rules):
        return None
    selected = rules[index]
    parent = selected.parent_collection_uid
    siblings = [i for i, item in enumerate(rules) if item.parent_collection_uid == parent]
    position = siblings.index(index)
    if direction in {"FIRST", "LAST"}:
        destination = siblings[0 if direction == "FIRST" else -1]
        return (destination, parent) if destination != index else None
    if direction in {"UP", "DOWN"}:
        position += -1 if direction == "UP" else 1
        return (siblings[position], parent) if 0 <= position < len(siblings) else None
    if direction == "LEFT":
        parent_index = next((i for i, item in enumerate(rules)
                             if item.is_collection_block and item.collection_uid == parent), -1)
        if parent_index < 0:
            return None
        return parent_index + (index > parent_index), rules[parent_index].parent_collection_uid
    if direction == "RIGHT" and position > 0:
        destination_index = siblings[position - 1]
        destination = rules[destination_index]
        if destination.is_collection_block:
            children = [i for i, item in enumerate(rules)
                        if i != index and item.parent_collection_uid == destination.collection_uid]
            last = max(children, default=destination_index)
            return (last if index < last else last + 1), destination.collection_uid
    return None

def move_meta_bone_block(context, props, meta_obj, index, direction):
    rules = props.bone_rules
    plan = bone_block_move_plan(rules, index, direction)
    if plan is None:
        return {"CANCELLED"}
    new_index, parent_uid = plan
    selected = rules[index]
    if direction in {"LEFT", "RIGHT"}:
        selected.parent_collection_uid = parent_uid
        selected.collection_tree_migrated = True
        if direction == "RIGHT":
            destination = next(item for item in rules
                               if item.is_collection_block and item.collection_uid == parent_uid)
            destination.collection_expanded = True
    rules.move(index, new_index)
    props.active_rule_index = new_index
    _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True)
    redraw_view3d_areas(context)
    return {"FINISHED"}

def block_context_entry(context):
    """Resolve the row under the event, never the previous list selection."""
    props = getattr(context.scene, "shot_rig_props", None)
    if props is None or _m_mechanics.generation_running() or _m_common.IS_UNDOING_SHOT_RIG:
        return None
    item = getattr(context, "shot_rig_bone_block_row", None)
    if item is not None:
        owner = props.meta_object
        if (owner != _m_pairing.get_context_armature(context) or not _m_common.id_data_is_editable(owner)
                or not _m_common.id_data_is_editable(owner.data) or not _m_storage.bone_rules_loaded_for_meta(props, owner)):
            return None
        for index, row in enumerate(props.bone_rules):
            if row == item:
                return "META", owner, index, row
    for kind in ("ORIENTATION", "RETARGET"):
        item = getattr(context, f"shot_rig_{kind.lower()}_block_row", None)
        if item is None:
            continue
        owner = item.id_data
        current = _m_orientation.orientation_context_meta(context) if kind == "ORIENTATION" else _m_retarget.retarget_context_rig(context)
        valid_modes = {"OBJECT", "EDIT_ARMATURE"} if kind == "ORIENTATION" else {"OBJECT", "POSE"}
        if owner != current or context.mode not in valid_modes or not _m_common.id_data_is_editable(owner):
            return None
        for index, row in enumerate(_m_retarget.mapping_rules(owner, kind)):
            if row == item:
                return kind, owner, index, row
    if context.mode == "POSE":
        rig = _m_pairing.current_pose_rig(context, props)
        if _m_common.id_data_is_editable(rig):
            for kind in ("GROUP", "SYSTEM", "PARENT", "PROPERTIES"):
                item = getattr(context, f"shot_rig_generated_{kind.lower()}_row", None)
                if item is not None:
                    for index, row in enumerate(props.bone_rules):
                        if row == item:
                            return kind, rig, index, row
    return None

class SHOTRIG_OT_block_menu_action(bpy.types.Operator):
    bl_idname = "shot_rig.block_menu_action"
    bl_label = "Edit Shot_Rig Block"
    bl_options = {"INTERNAL", "UNDO"}

    action: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    kind: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    owner_name: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    index: bpy.props.IntProperty(default=-1, options={"HIDDEN", "SKIP_SAVE"})
    uid: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, _context, properties):
        if properties.action == "DISSOLVE":
            return _m_localization.tooltip(_m_common.DISSOLVE_BLOCK_TIP)
        if properties.action in {"FIRST", "LAST"}:
            return _m_localization.tooltip(
                "Move to the start of this list" if properties.action == "FIRST" else "Move to the end of this list"
            )
        name = next((label for key, label, _icon in _m_shapes.BLOCK_COLORS if key == properties.action), "")
        return (_m_localization.tooltip("Set block color: {name}", name=_m_localization.tooltip(name))
                if name else _m_localization.tooltip("Edit Shot_Rig Block"))

    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
            return {"CANCELLED"}
        props = _m_common.get_props(context)
        owner = bpy.data.objects.get(self.owner_name)
        if not _m_common.id_data_is_editable(owner):
            return {"CANCELLED"}
        if self.kind in {"ORIENTATION", "RETARGET"}:
            current = _m_orientation.orientation_context_meta(context) if self.kind == "ORIENTATION" else _m_retarget.retarget_context_rig(context)
            modes = {"OBJECT", "EDIT_ARMATURE"} if self.kind == "ORIENTATION" else {"OBJECT", "POSE"}
            if owner != current or context.mode not in modes:
                return {"CANCELLED"}
            rules = _m_retarget.mapping_rules(owner, self.kind)
            index = next((i for i, item in enumerate(rules) if item.uid == self.uid), -1) if self.uid else self.index
            target = 0 if self.action == "FIRST" else len(rules) - 1
            if self.action not in {"FIRST", "LAST"} or not 0 <= index < len(rules) or index == target:
                return {"CANCELLED"}
            rules.move(index, target)
            setattr(owner, _m_retarget.mapping_index_property(self.kind), target)
            redraw_view3d_areas(context)
            return {"FINISHED"}
        rules = props.bone_rules
        index = (next((i for i, item in enumerate(rules)
                       if (item.collection_uid if item.is_collection_block else item.bone_uid) == self.uid), -1)
                 if self.uid else self.index)
        if not 0 <= index < len(rules):
            return {"CANCELLED"}
        if self.kind != "META":
            if (context.mode != "POSE" or owner != _m_pairing.get_context_armature(context) or owner != _m_pairing.current_pose_rig(context, props)
                    or self.kind not in {"GROUP", "SYSTEM", "PARENT", "PROPERTIES"}
                    or self.action not in {"FIRST", "LAST"}):
                return {"CANCELLED"}
            return _m_generated_ui.move_generated_ui_block(context, props, owner, (self.kind, index), self.action)
        if (owner != props.meta_object or owner != _m_pairing.get_context_armature(context)
                or not _m_common.id_data_is_editable(owner.data) or not _m_storage.bone_rules_loaded_for_meta(props, owner)
                or not _m_storage.rule_belongs_to_meta(rules[index], owner)):
            return {"CANCELLED"}
        if self.action in {"FIRST", "LAST"}:
            return move_meta_bone_block(context, props, owner, index, self.action)
        if self.action == "DISSOLVE":
            return dissolve_meta_collection(context, props, owner, index)
        rule = rules[index]
        if not rule.is_collection_block or self.action not in {key for key, _label, _icon in _m_shapes.BLOCK_COLORS}:
            return {"CANCELLED"}
        rule.block_color = self.action
        _m_storage.save_bone_rules_to_meta(props, owner, force=True, sync_collections=False)
        redraw_view3d_areas(context)
        return {"FINISHED"}

def draw_block_menu(layout, context, entry):
    kind, owner, index, rule = entry
    props = _m_common.get_props(context)
    layout.operator_context = "EXEC_DEFAULT"

    def action(row, command, label, icon, **kwargs):
        op = row.operator("shot_rig.block_menu_action", text=label, icon=icon, **kwargs)
        op.action, op.kind, op.owner_name, op.index = command, kind, owner.name, index
        op.uid = (rule.uid if kind in {"ORIENTATION", "RETARGET"} else
                  rule.collection_uid if rule.is_collection_block else rule.bone_uid)

    nodes = None
    if kind in {"GROUP", "SYSTEM", "PARENT", "PROPERTIES"}:
        entries = _m_generated_ui.visible_generated_entries(props, props.rig_object)
        nodes = _m_generated_ui.generated_ui_tree(props.bone_rules, entries)
    for command, label, icon in (("FIRST", "Move to First", "TRIA_UP_BAR"),
                                 ("LAST", "Move to Last", "TRIA_DOWN_BAR")):
        row = layout.row()
        if kind == "META":
            row.enabled = bone_block_move_plan(props.bone_rules, index, command) is not None
        elif nodes is not None:
            row.enabled = _m_generated_ui.generated_ui_move_plan(nodes, (kind, index), command) is not None
        else:
            row.enabled = index != (0 if command == "FIRST" else len(_m_retarget.mapping_rules(owner, kind)) - 1)
        action(row, command, label, icon, text_ctxt=_m_localization.CONTEXT)
    if kind == "META" and rule.is_collection_block:
        layout.separator()
        button = layout.operator("shot_rig.dissolve", text="Dissolve",
                                 text_ctxt=_m_localization.CONTEXT, icon=COLLECTION_DISSOLVE_ICON)
        button.kind = "META"
        button.index = index
        button.owner_name = owner.name
        button.uid = rule.collection_uid
        layout.separator()
        layout.label(text="Block Color")
        row = layout.row(align=True)
        for command, _label, icon in _m_shapes.BLOCK_COLORS:
            action(row, command, "", icon, depress=rule.block_color == command)

def draw_native_block_context(self, context):
    entry = block_context_entry(context)
    if entry is not None and entry[0] in {"META", "ORIENTATION", "RETARGET"}:
        self.layout.label(text="Shot_Rig Block Actions")
        draw_block_menu(self.layout, context, entry)

def draw_generated_block_context(self, context):
    # Generated RIG headers are ordinary controls, not template_list rows.
    entry = block_context_entry(context)
    if entry is not None and entry[0] in {"GROUP", "SYSTEM", "PARENT", "PROPERTIES"}:
        self.layout.separator()
        self.layout.label(text="Shot_Rig Block Actions")
        draw_block_menu(self.layout, context, entry)

def register_block_context_menus():
    pairs = (
        (bpy.types.UI_MT_list_item_context_menu, draw_native_block_context),
        (bpy.types.UI_MT_button_context_menu, draw_generated_block_context),
    )
    for menu, callback in pairs:
        # Blender retains Python menu draw callbacks after reloading a script
        # under a different module name. Remove old Shot_Rig instances only.
        for previous in tuple(getattr(menu.draw, "_draw_funcs", ())):
            namespace = getattr(previous, "__globals__", {})
            if (getattr(previous, "__name__", "") == callback.__name__
                    and namespace.get("bl_info", {}).get("name") == "Shot_Rig"):
                menu.remove(previous)
        menu.prepend(callback)

class SHOTRIG_OT_move_bone_rule(bpy.types.Operator):
    bl_idname = "shot_rig.move_bone_rule"
    bl_label = "Move Block"
    bl_description = "Move the selected block or collection\nShortcut: Ctrl Arrow Keys"
    bl_options = {"UNDO"}

    index: bpy.props.IntProperty()
    direction: bpy.props.EnumProperty(items=(
        ("FIRST", "Move to First", "Move to the start of this Collection Block"),
        ("LAST", "Move to Last", "Move to the end of this Collection Block"),
        ("UP", "Up", "Move up among siblings"),
        ("DOWN", "Down", "Move down among siblings"),
        ("LEFT", "Outdent", "Move one level out, after the parent collection"),
        ("RIGHT", "Indent", "Move inside the immediately preceding sibling collection"),
    ))

    @classmethod
    def description(cls, context, properties):
        return _m_localization.tooltip(
            _m_common.move_block_tooltip(properties.direction) if properties.direction in _m_common.MOVE_BLOCK_BUTTONS
            else "Move the selected block or collection."
        )

    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG:
            return {"CANCELLED"}
        props = _m_common.get_props(context)
        meta_obj = _m_pairing.get_context_armature(context) or props.meta_object
        if meta_obj is None or meta_obj.type != "ARMATURE":
            _m_common.set_status(context, "The META Armature was not found.", True)
            return {"CANCELLED"}
        if meta_obj != props.meta_object or not _m_common.id_data_is_editable(meta_obj) or not _m_common.id_data_is_editable(meta_obj.data):
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(props, meta_obj, _m_pairing.linked_rig_for_meta(meta_obj))

        if not 0 <= self.index < len(props.bone_rules):
            return {"CANCELLED"}
        selected = props.bone_rules[self.index]
        if not _m_storage.rule_belongs_to_meta(selected, meta_obj):
            _m_common.set_status(context, "Bone Block belongs to another META.", True)
            return {"CANCELLED"}
        return move_meta_bone_block(context, props, meta_obj, self.index, self.direction)

def rule_has_generated_system_ui(rule, enabled=None):
    if not rule or not (rule.enabled if enabled is None else enabled):
        return False
    if getattr(rule, "tweak_dynamics", False) and rule.tweak:
        return True
    if rule.target:
        return False
    enabled_count = sum(
        bool(value)
        for value in (
            getattr(rule, "fk", False),
            getattr(rule, "ik", False),
            getattr(rule, "spline_ik", False),
        )
    )
    return enabled_count >= 2 or bool(
        getattr(rule, "ik", False)
        or getattr(rule, "spline_ik", False)
        or (getattr(rule, "fk", False) and getattr(rule, "damped_track", False))
    )

def rule_has_generated_parent_ui(rule, enabled=None):
    return bool(
        rule
        and (rule.enabled if enabled is None else enabled)
        and _m_shapes.rule_supports_switch_parent(rule)
        and rule.switch_parent
    )

def rule_has_custom_properties_ui(rule, enabled=None):
    return bool(
        rule
        and (rule.enabled if enabled is None else enabled)
        and getattr(rule, "custom_properties_ui_available", False)
    )

def generated_ui_order_property(block_kind):
    return {
        "GROUP": "generated_ui_group_order",
        "PARENT": "switch_parent_ui_order",
        "PROPERTIES": "custom_properties_ui_order",
    }.get(block_kind, "generated_ui_order")

def generated_ui_hidden_property(block_kind):
    return {
        "PARENT": "switch_parent_ui_hidden",
        "PROPERTIES": "custom_properties_ui_hidden",
    }.get(block_kind, "generated_ui_hidden")

def generated_ui_block_entries(rules):
    folders = {rule.collection_uid: rule for rule in rules if rule.is_collection_block}
    folder_enabled = {}
    def enabled_parent(uid, seen=None):
        if uid not in folders:
            return True
        if uid in folder_enabled:
            return folder_enabled[uid]
        seen = set() if seen is None else seen
        if uid in seen:
            return False
        seen.add(uid)
        folder = folders[uid]
        result = folder.local_enabled and enabled_parent(folder.parent_collection_uid, seen)
        folder_enabled[uid] = result
        return result
    enabled_rows = [(index, rule) for index, rule in enumerate(rules)
                    if not rule.is_collection_block and rule.local_enabled and enabled_parent(rule.parent_collection_uid)]
    parent_entries = [
        ("PARENT", index, rule)
        for index, rule in enabled_rows
        if rule_has_generated_parent_ui(rule, True)
    ]
    system_entries = [
        ("SYSTEM", index, rule)
        for index, rule in enabled_rows
        if rule_has_generated_system_ui(rule, True)
    ]
    property_entries = [
        ("PROPERTIES", index, rule)
        for index, rule in enabled_rows
        if rule_has_custom_properties_ui(rule, True)
    ]
    entries = parent_entries + property_entries + system_entries
    pre_system_entries = parent_entries + property_entries
    has_pre_system_order = any(
        int(getattr(rule, generated_ui_order_property(kind))) >= 0
        for kind, _index, rule in pre_system_entries
    )

    def entry_order(entry):
        kind, source_index, rule = entry
        order = int(
            getattr(rule, generated_ui_order_property(kind))
        )
        if order >= 0:
            if kind == "SYSTEM" and not has_pre_system_order:
                return len(pre_system_entries) + order, source_index
            return order, source_index
        default_position = entries.index(entry)
        return default_position, source_index

    return sorted(entries, key=entry_order)

def generated_system_ui_groups(entries):
    groups = {}
    for entry in entries:
        block_kind, _source_index, rule = entry
        if block_kind != "SYSTEM":
            continue
        collection_name = str(
            getattr(rule, "collection_group", "") or ""
        ).strip()
        if not collection_name:
            continue
        groups.setdefault(collection_name, []).append(entry)
    return groups

def generated_system_ui_group_representative(group_entries):
    return min(group_entries, key=lambda entry: entry[1])

def generated_ui_display_units(entries):
    groups = generated_system_ui_groups(entries)
    emitted_groups = set()
    units = []
    for entry in entries:
        block_kind, source_index, rule = entry
        collection_name = str(
            getattr(rule, "collection_group", "") or ""
        ).strip()
        group_entries = groups.get(collection_name, ())
        if block_kind == "SYSTEM" and len(group_entries) > 1:
            if collection_name in emitted_groups:
                continue
            emitted_groups.add(collection_name)
            _kind, representative_index, representative = (
                generated_system_ui_group_representative(group_entries)
            )
            units.append(
                (
                    "GROUP",
                    representative_index,
                    representative,
                    list(group_entries),
                )
            )
            continue
        units.append((block_kind, source_index, rule, [entry]))
    return units

def generated_ui_valid_selection_keys(entries, rules=None):
    if rules is not None:
        return set(_m_generated_ui.generated_ui_tree(rules))
    keys = {
        (kind, source_index)
        for kind, source_index, _rule in entries
    }
    keys.update(
        (kind, source_index)
        for kind, source_index, _rule, _members
        in generated_ui_display_units(entries)
        if kind == "GROUP"
    )
    return keys

def resolved_generated_ui_active_block(props, entries, nodes=None):
    """Return the selected block without writing ID data during UI draw."""
    active_key = (
        props.generated_ui_active_block_kind,
        props.generated_ui_active_rule_index,
    )
    valid_keys = generated_ui_valid_selection_keys(entries, props.bone_rules) if nodes is None else nodes
    if active_key in valid_keys:
        return active_key
    return "", -1

class SHOTRIG_OT_set_all_blocks_enabled(bpy.types.Operator):
    bl_idname = "shot_rig.set_all_blocks_enabled"
    bl_label = "Enable or Disable All Blocks"
    bl_description = "Enable or disable every block in the selected list."
    bl_options = {"UNDO"}

    target: bpy.props.EnumProperty(
        items=(
            ("BONE", "Bone Blocks", "Change every Bone Block"),
            ("RETARGET", "Retarget Blocks", "Change every Retarget Block"),
            (
                "ORIENTATION",
                "Orientation Blocks",
                "Change every Orientation Block",
            ),
        )
    )
    enabled: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        if self.target == "BONE":
            props = _m_common.get_props(context)
            if props is None:
                return {"CANCELLED"}
            for rule in props.bone_rules:
                rule.enabled = self.enabled
            if props.meta_object is not None:
                _m_storage.save_bone_rules_to_meta(
                    props,
                    props.meta_object,
                    force=True,
                )
            return {"FINISHED"}

        if self.target == "ORIENTATION":
            meta_obj = _m_orientation.orientation_context_meta(context)
            if meta_obj is None:
                return {"CANCELLED"}
            for rule in meta_obj.shot_rig_orientation_rules:
                rule.enabled = self.enabled
            _m_retarget.set_retarget_status(
                meta_obj,
                (
                    "All Orientation Blocks enabled."
                    if self.enabled
                    else "All Orientation Blocks disabled."
                ),
            )
            return {"FINISHED"}

        rig_obj = _m_retarget.retarget_context_rig(context)
        if rig_obj is None:
            return {"CANCELLED"}
        for rule in rig_obj.shot_rig_retarget_rules:
            rule.enabled = self.enabled
        _m_retarget.sync_all_retarget_constraints(rig_obj, context)
        _m_retarget.set_retarget_status(
            rig_obj,
            (
                "All Retarget Blocks enabled."
                if self.enabled
                else "All Retarget Blocks disabled; constraints remain muted."
            ),
        )
        return {"FINISHED"}


# Runtime dependencies are imported after definitions to break import cycles.
from . import drivers as _m_drivers
from . import generated_ui as _m_generated_ui
from . import mechanics as _m_mechanics
from . import orientation as _m_orientation
from . import retarget as _m_retarget
from . import storage as _m_storage
from . import weights as _m_weights

from .common import bl_info
