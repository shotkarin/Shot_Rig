# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig shapes."""

import bpy
import json
import os
import re
import uuid


def normalize_serialized_shape_values(values):
    normalized = dict(values)
    shape_fields = [f"{kind}_shape_object" for kind in ("fk", "ik", "spl", "tweak", "bb", "tgt")]
    collection = resolve_shape_collection_name(
        normalized.get("shape_collection", "__NONE__"),
        [normalized.get(field, "__NONE__") for field in shape_fields],
    )
    normalized["shape_collection"] = collection
    for field in shape_fields:
        if field in normalized:
            normalized[field] = resolve_shape_object_name(collection, normalized[field])
    return normalized


def shape_collection_enum_items(_self, _context):
    if _m_common.SHAPE_ENUM_BATCH_CACHE is not None and "collections" in _m_common.SHAPE_ENUM_BATCH_CACHE:
        return _m_common.SHAPE_ENUM_BATCH_CACHE["collections"]
    items = [
        (
            _m_common.cached_enum_string("__NONE__"),
            _m_common.cached_enum_string("None"),
            _m_common.cached_enum_string("Do not assign a Custom Shape"),
            "NONE",
            0,
        )
    ]
    items.extend(
        (
            _m_common.cached_enum_string(collection.name),
            _m_common.cached_enum_string(collection.name),
            _m_common.cached_enum_string("Use this collection as the source of custom shapes."),
            "OUTLINER_COLLECTION",
            _m_common.stable_enum_value("shape_collection", collection.name),
        )
        for collection in bpy.data.collections
    )
    if _m_common.SHAPE_ENUM_BATCH_CACHE is not None:
        _m_common.SHAPE_ENUM_BATCH_CACHE["collections"] = items
    return items

def shape_objects_for_collection(collection_name):
    key = ("objects", collection_name)
    if _m_common.SHAPE_ENUM_BATCH_CACHE is not None and key in _m_common.SHAPE_ENUM_BATCH_CACHE:
        return _m_common.SHAPE_ENUM_BATCH_CACHE[key]
    items = [
        (
            _m_common.cached_enum_string("__NONE__"),
            _m_common.cached_enum_string("None"),
            _m_common.cached_enum_string("Do not assign a Custom Shape"),
            "NONE",
            0,
        )
    ]
    collection = bpy.data.collections.get(collection_name)
    if collection:
        shape_objects = list(iter_shape_objects_in_collection(collection))
        items.extend(
            (
                _m_common.cached_enum_string(obj.name),
                _m_common.cached_enum_string(obj.name),
                _m_common.cached_enum_string("Use this object as the custom shape."),
                shape_object_icon(obj),
                _m_common.stable_enum_value(
                    f"shape_object:{collection.name}",
                    obj.name,
                ),
            )
            for obj in shape_objects
        )
    if _m_common.SHAPE_ENUM_BATCH_CACHE is not None:
        _m_common.SHAPE_ENUM_BATCH_CACHE[key] = items
    return items

def shape_object_icon(obj):
    return {
        "MESH": "MESH_DATA",
        "CURVE": "CURVE_DATA",
        "SURFACE": "SURFACE_DATA",
        "FONT": "FONT_DATA",
        "EMPTY": "EMPTY_DATA",
    }.get(getattr(obj, "type", ""), "OBJECT_DATA")

def object_can_be_custom_shape(obj):
    return obj is not None and obj.type not in {
        "ARMATURE",
        "CAMERA",
        "LIGHT",
        "SPEAKER",
    }

def iter_shape_objects_in_collection(collection):
    cache = _m_common.SHAPE_ENUM_BATCH_CACHE
    key = ("shape_tree", collection.as_pointer())
    if cache is not None and key in cache:
        yield from cache[key]
        return
    seen = set()

    def walk(current_collection):
        for obj in current_collection.objects:
            if obj.name in seen or not object_can_be_custom_shape(obj):
                continue
            seen.add(obj.name)
            yield obj
        for child in current_collection.children:
            yield from walk(child)

    objects = sorted(
        walk(collection),
        key=lambda obj: obj.name.lower(),
    )
    if cache is not None:
        cache[key] = objects
    yield from objects


def shape_catalog_signature():
    """Track renamed/relinked widgets, including nested collections, without keeping RNA."""
    return tuple((collection.name, tuple(child.name for child in collection.children),
                  tuple((obj.name, obj.type) for obj in collection.objects))
                 for collection in bpy.data.collections)

def datablock_base_name(name):
    return re.sub(r"\.\d{3}$", "", name or "")

def resolve_shape_collection_name(collection_name, object_names=()):
    if collection_name in {"", "__NONE__"}:
        return "__NONE__"

    base_name = datablock_base_name(collection_name)
    candidates = [
        collection
        for collection in bpy.data.collections
        if datablock_base_name(collection.name) == base_name
    ]
    if not candidates:
        return "__NONE__"
    if len(candidates) == 1:
        return candidates[0].name

    requested_bases = {
        datablock_base_name(name)
        for name in object_names
        if name not in {"", "__NONE__"}
    }

    def candidate_rank(collection):
        available_bases = {
            datablock_base_name(obj.name)
            for obj in iter_shape_objects_in_collection(collection)
        }
        matched_shapes = len(requested_bases & available_bases)
        return (
            -matched_shapes,
            collection.name != base_name,
            collection.library is not None,
            collection.name != collection_name,
            collection.name.lower(),
        )

    return min(candidates, key=candidate_rank).name

def resolve_shape_object_name(collection_name, object_name):
    if object_name in {"", "__NONE__"}:
        return object_name
    collection = bpy.data.collections.get(collection_name)
    if collection is None:
        return "__NONE__"

    objects = list(iter_shape_objects_in_collection(collection))
    for obj in objects:
        if obj.name == object_name:
            return obj.name

    target_base = datablock_base_name(object_name)
    matches = [
        obj.name
        for obj in objects
        if datablock_base_name(obj.name) == target_base
    ]
    if len(matches) == 1:
        return matches[0]
    return "__NONE__"

def ensure_shape_collection_ready(scene, collection_name):
    if datablock_base_name(collection_name) == _m_common.WGT_COLLECTION_NAME:
        try:
            ensure_widget_collection(scene)
        except RuntimeError:
            return False
    return resolve_shape_collection_name(collection_name) != "__NONE__"

def sanitize_shape_objects_for_collection(rule, collection_name):
    if collection_name in {"", "__NONE__"}:
        for shape_type in ("fk", "ik", "spl", "tweak", "bb", "tgt"):
            prop_name = f"{shape_type}_shape_object"
            if getattr(rule, prop_name, "__NONE__") != "__NONE__":
                setattr(rule, prop_name, "__NONE__")
        return
    for shape_type in ("fk", "ik", "spl", "tweak", "bb", "tgt"):
        prop_name = f"{shape_type}_shape_object"
        current_name = getattr(rule, prop_name, "__NONE__")
        resolved_name = resolve_shape_object_name(
            collection_name,
            current_name,
        )
        if resolved_name != current_name:
            try:
                setattr(rule, prop_name, resolved_name)
            except TypeError:
                setattr(rule, prop_name, "__NONE__")

def update_shape_collection(self, context):
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES:
        return
    collection_name = self.shape_collection
    if collection_name in {"", "__NONE__"}:
        sanitize_shape_objects_for_collection(self, "__NONE__")
        return
    scene = getattr(context, "scene", None) or bpy.context.scene
    ensure_shape_collection_ready(scene, collection_name)
    sanitize_shape_objects_for_collection(self, collection_name)

def fk_shape_object_items(self, _context):
    return shape_objects_for_collection(self.shape_collection)

def tweak_shape_object_items(self, _context):
    return shape_objects_for_collection(self.shape_collection)

def bb_shape_object_items(self, _context):
    return shape_objects_for_collection(self.shape_collection)

def tgt_shape_object_items(self, _context):
    return shape_objects_for_collection(self.shape_collection)

def ik_shape_object_items(self, _context):
    return shape_objects_for_collection(self.shape_collection)

def spl_shape_object_items(self, _context):
    return shape_objects_for_collection(self.shape_collection)

BONE_COLOR_ITEMS = [
    ("DEFAULT", "Default", "Use the default bone colors.", "COLOR", 0),
    *[
        (
            f"THEME{index:02d}",
            f"Theme {index:02d}",
            "Use this predefined bone color palette.",
            f"COLORSET_{index:02d}_VEC",
            index,
        )
        for index in range(1, 21)
    ],
    ("CUSTOM", "Custom Color", "Use the regular, selected, and active colors set below.", "COLOR", 21),
]

# Blender theme palettes, ordered like the Outliner color tags.
BLOCK_COLORS = (
    ("DEFAULT", "Default", "X"), ("THEME01", "Red", "COLLECTION_COLOR_01"),
    ("THEME02", "Orange", "COLLECTION_COLOR_02"), ("THEME09", "Yellow", "COLLECTION_COLOR_03"),
    ("THEME03", "Green", "COLLECTION_COLOR_04"), ("THEME04", "Blue", "COLLECTION_COLOR_05"),
    ("THEME06", "Violet", "COLLECTION_COLOR_06"), ("THEME05", "Pink", "COLLECTION_COLOR_07"),
    ("THEME14", "Brown", "COLLECTION_COLOR_08"),
)

def block_icon(rule, icon, *, generated=False):
    if icon == "OUTLINER_COLLECTION" and rule.is_collection_block:
        color = (rule.generated_ui_collection_color or rule.block_color) if generated else rule.block_color
        if color != "DEFAULT":
            return {"icon": next((tag for palette, _label, tag in BLOCK_COLORS if palette == color), icon)}
    return {"icon": icon}

def sync_generated_collection_colors(rules):
    changed = False
    for rule in rules:
        if rule.is_collection_block and rule.generated_ui_collection_color != rule.block_color:
            rule.generated_ui_collection_color = rule.block_color
            changed = True
    return changed

def ensure_bone_uid(bone):
    uid = bone.get(_m_common.BONE_UID_KEY, "")
    if not uid:
        uid = uuid.uuid4().hex
        if not _m_common.set_bone_id_property(bone, _m_common.BONE_UID_KEY, uid):
            return ""
    return uid

def ensure_unique_bone_uid(meta_obj, bone):
    uid = ensure_bone_uid(bone)
    bone_collection = (
        meta_obj.data.edit_bones
        if meta_obj.mode == "EDIT"
        else meta_obj.data.bones
    )
    duplicate = any(
        other_bone != bone
        and other_bone.get(_m_common.BONE_UID_KEY, "") == uid
        for other_bone in bone_collection
    )
    if duplicate:
        uid = uuid.uuid4().hex
        if not _m_common.set_bone_id_property(bone, _m_common.BONE_UID_KEY, uid):
            return bone.get(_m_common.BONE_UID_KEY, "")
    return uid

def find_bone_by_uid(meta_obj, uid):
    if not meta_obj or not uid:
        return None

    if meta_obj.mode == "EDIT":
        try:
            for edit_bone in meta_obj.data.edit_bones:
                if edit_bone.get(_m_common.BONE_UID_KEY, "") == uid:
                    return edit_bone
        except (AttributeError, RuntimeError):
            pass

    for bone in meta_obj.data.bones:
        if bone.get(_m_common.BONE_UID_KEY, "") == uid:
            return bone
    return None

def meta_bone_collection(meta_obj):
    if meta_obj and meta_obj.mode == "EDIT":
        try:
            return meta_obj.data.edit_bones
        except (AttributeError, RuntimeError):
            pass
    return meta_obj.data.bones if meta_obj else ()

def bones_by_uid(meta_obj, uid):
    if not meta_obj or not uid:
        return []
    return [
        bone
        for bone in meta_bone_collection(meta_obj)
        if bone.get(_m_common.BONE_UID_KEY, "") == uid
    ]

def bone_uid_is_unique(meta_obj, uid):
    return bool(uid) and len(bones_by_uid(meta_obj, uid)) == 1

def resolve_rule_bone(meta_obj, rule):
    if not meta_obj:
        return None
    named_bone = find_bone_by_name(meta_obj, rule.bone_name)
    if (
        named_bone is not None
        and (
            not rule.bone_uid
            or named_bone.get(_m_common.BONE_UID_KEY, "") == rule.bone_uid
        )
    ):
        return named_bone
    matches = bones_by_uid(meta_obj, rule.bone_uid)
    if matches:
        named_match = next(
            (bone for bone in matches if bone.name == rule.bone_name),
            None,
        )
        return named_match or matches[0]
    return find_bone_by_name(meta_obj, rule.bone_name)

def reconcile_duplicate_bone_uids(meta_obj, rules):
    if not meta_obj or meta_obj.type != "ARMATURE":
        return

    uid_groups = {}
    for bone in meta_bone_collection(meta_obj):
        uid = bone.get(_m_common.BONE_UID_KEY, "")
        if uid:
            uid_groups.setdefault(uid, []).append(bone)

    for uid, bones in uid_groups.items():
        if len(bones) < 2:
            continue
        matching_rules = [rule for rule in rules if rule.bone_uid == uid]
        preserved_names = set()
        for rule in matching_rules:
            named = next(
                (bone for bone in bones if bone.name == rule.bone_name),
                None,
            )
            chosen = named or next(
                (bone for bone in bones if bone.name not in preserved_names),
                bones[0],
            )
            preserved_names.add(chosen.name)
            rule.bone_name = chosen.name

        if not preserved_names:
            preserved_names.add(bones[0].name)

        for bone in bones:
            if bone.name in preserved_names:
                continue
            _m_common.set_bone_id_property(bone, _m_common.BONE_UID_KEY, uuid.uuid4().hex)
            if bone.color.palette in {"THEME01", "THEME03", "THEME07"}:
                try:
                    bone.color.palette = "DEFAULT"
                except (AttributeError, TypeError, ValueError, RuntimeError):
                    pass

def find_bone_by_name(meta_obj, bone_name):
    if not meta_obj or not bone_name:
        return None
    if meta_obj.mode == "EDIT":
        try:
            edit_bone = meta_obj.data.edit_bones.get(bone_name)
            if edit_bone:
                return edit_bone
        except (AttributeError, RuntimeError):
            pass
    return meta_obj.data.bones.get(bone_name)

def sync_rule_bone_names(meta_obj, rules):
    if not meta_obj or meta_obj.type != "ARMATURE":
        return

    reconcile_duplicate_bone_uids(meta_obj, rules)
    used_uids = set()
    for rule in rules:
        bone = resolve_rule_bone(meta_obj, rule)
        if bone is None:
            continue

        bone_uid = ensure_unique_bone_uid(meta_obj, bone)
        if bone_uid in used_uids:
            bone_uid = uuid.uuid4().hex
            if not _m_common.set_bone_id_property(bone, _m_common.BONE_UID_KEY, bone_uid):
                bone_uid = bone.get(_m_common.BONE_UID_KEY, "")

        used_uids.add(bone_uid)
        rule.bone_name = bone.name
        rule.bone_uid = bone_uid
        for link in (rule, *rule.snap_links):
            for field in _m_common.SNAP_REFERENCE_FIELDS:
                uid = getattr(link, field + "_uid", "")
                if uid and (reference := find_bone_by_uid(meta_obj, uid)):
                    if getattr(link, field) != reference.name:
                        setattr(link, field, reference.name)
        if not rule.rig_chain_name:
            rule.rig_chain_name = bone.name
        if not getattr(rule, "switch_parent_ui_name", ""):
            rule.switch_parent_ui_name = (
                rule.block_label
                or rule.rig_chain_name
                or bone.name
            )
        resolve_switch_parent_primary(meta_obj, rule)
        for option in getattr(rule, "switch_parents", ()):
            parent_bone = resolve_switch_parent_option(meta_obj, option)
            if parent_bone is None:
                continue
            option.bone_name = parent_bone.name
            option.bone_uid = ensure_unique_bone_uid(
                meta_obj,
                parent_bone,
            )

def remove_orphaned_bone_rules(props, meta_obj):
    if not meta_obj or meta_obj.type != "ARMATURE":
        return False

    bone_names = {
        bone.name
        for bone in meta_bone_collection(meta_obj)
    }
    bone_uids = {
        bone.get(_m_common.BONE_UID_KEY, "")
        for bone in meta_bone_collection(meta_obj)
        if bone.get(_m_common.BONE_UID_KEY, "")
    }
    removed = False
    for index in range(len(props.bone_rules) - 1, -1, -1):
        rule = props.bone_rules[index]
        if rule.is_collection_block:
            continue
        if (
            rule.bone_name in bone_names
            or (rule.bone_uid and rule.bone_uid in bone_uids)
        ):
            continue
        props.bone_rules.remove(index)
        removed = True

    if removed:
        props.active_rule_index = (
            min(props.active_rule_index, len(props.bone_rules) - 1)
            if props.bone_rules
            else -1
        )
    return removed

def resolved_rule_bone_name(meta_obj, rule):
    bone = resolve_rule_bone(meta_obj, rule)
    if bone:
        return bone.name
    return rule.bone_name

def resolve_switch_parent_option(meta_obj, option):
    if not meta_obj or not option:
        return None
    named_bone = find_bone_by_name(meta_obj, option.bone_name)
    if (
        named_bone is not None
        and (
            not option.bone_uid
            or named_bone.get(_m_common.BONE_UID_KEY, "") == option.bone_uid
        )
    ):
        return named_bone
    uid_bone = find_bone_by_uid(meta_obj, option.bone_uid)
    return uid_bone or named_bone

def resolved_switch_parent_names(meta_obj, rule):
    names = []
    for option in getattr(rule, "switch_parents", ()):
        bone = resolve_switch_parent_option(meta_obj, option)
        name = bone.name if bone else str(option.bone_name or "")
        if name and name not in names:
            names.append(name)
    return names

def resolve_switch_parent_primary(meta_obj, rule):
    source_bone = resolve_rule_bone(meta_obj, rule)
    if source_bone is not None and source_bone.parent is not None:
        parent_bone = source_bone.parent
        try:
            rule.switch_parent_primary_name = parent_bone.name
            rule.switch_parent_primary_uid = ensure_unique_bone_uid(
                meta_obj,
                parent_bone,
            )
        except (AttributeError, TypeError, ValueError, RuntimeError):
            pass
        return parent_bone
    named_bone = find_bone_by_name(
        meta_obj,
        getattr(rule, "switch_parent_primary_name", ""),
    )
    if (
        named_bone is not None
        and (
            not getattr(rule, "switch_parent_primary_uid", "")
            or named_bone.get(_m_common.BONE_UID_KEY, "")
            == rule.switch_parent_primary_uid
        )
    ):
        return named_bone
    return find_bone_by_uid(
        meta_obj,
        getattr(rule, "switch_parent_primary_uid", ""),
    )

def switch_parent_display_names(meta_obj, rule):
    primary_bone = resolve_switch_parent_primary(meta_obj, rule)
    original_parent = (
        primary_bone.name
        if primary_bone is not None
        else str(
            getattr(rule, "switch_parent_primary_name", "")
            or ""
        ).strip()
    )
    try:
        rule.switch_parent_original_display = original_parent
        rule.switch_parent_root_display = _m_common.ROOT_BONE_NAME
    except (AttributeError, TypeError, ValueError):
        pass
    return [
        original_parent,
        _m_common.ROOT_BONE_NAME,
        *resolved_switch_parent_names(meta_obj, rule),
    ]

def rule_supports_switch_parent(rule):
    return bool(
        rule
        and (
            getattr(rule, "target", False)
            or getattr(rule, "fk", False)
        )
    )

def find_layer_collection(layer_collection, collection):
    if layer_collection.collection == collection:
        return layer_collection
    for child in layer_collection.children:
        found = find_layer_collection(child, collection)
        if found:
            return found
    return None

def widget_library_candidates():
    directories = []
    explicit_files = []

    def add_directory(path):
        if not path:
            return
        if ".blend" in os.path.normpath(path).lower().split(os.sep):
            return
        normalized = os.path.normpath(os.path.abspath(path))
        if normalized not in directories:
            directories.append(normalized)

    module_file = os.path.abspath(__file__)
    if os.path.isfile(module_file):
        add_directory(os.path.dirname(os.path.dirname(module_file)))

    # Published extensions are self-contained. Avoid environment overrides
    # and searches outside the installed package in that context.
    if (__package__ or "").startswith("bl_ext."):
        return tuple(
            os.path.join(directory, _m_common.WIDGET_LIBRARY_FILENAME)
            for directory in directories
        )

    env_library = os.environ.get("SHOT_RIG_WIDGETS_BLEND", "")
    if env_library:
        explicit_files.append(os.path.abspath(env_library))

    for text in bpy.data.texts:
        filepath = getattr(text, "filepath", "")
        if filepath:
            add_directory(os.path.dirname(bpy.path.abspath(filepath)))

    blend_filepath = bpy.data.filepath
    if blend_filepath:
        add_directory(os.path.dirname(blend_filepath))

    add_directory(os.getcwd())

    for script_path in bpy.utils.script_paths():
        add_directory(os.path.join(script_path, "addons", "Shot_Rig"))
        add_directory(os.path.join(script_path, "addons_core", "Shot_Rig"))
        add_directory(os.path.join(script_path, "extensions", "Shot_Rig"))

    return tuple(explicit_files) + tuple(
        os.path.join(directory, _m_common.WIDGET_LIBRARY_FILENAME)
        for directory in directories
    )

def resolve_widget_library_path():
    candidates = widget_library_candidates()
    for filepath in candidates:
        if os.path.isfile(filepath):
            return filepath

    searched_paths = "\n".join(candidates)
    raise RuntimeError(
        "Widget library not found. Place widgets.blend next to the addon "
        f"script or package.\nSearched paths:\n{searched_paths}"
    )

def sync_object_modifiers(source_obj, destination_obj):
    destination_obj.modifiers.clear()
    for source_modifier in source_obj.modifiers:
        destination = destination_obj.modifiers.new(
            name=source_modifier.name,
            type=source_modifier.type,
        )
        for prop in source_modifier.bl_rna.properties:
            identifier = prop.identifier
            if (
                identifier in {"rna_type", "name", "type"}
                or prop.is_readonly
            ):
                continue
            try:
                setattr(
                    destination,
                    identifier,
                    getattr(source_modifier, identifier),
                )
            except (AttributeError, TypeError, ValueError):
                continue

def sync_widget_library(collection):
    library_path = resolve_widget_library_path()

    try:
        with bpy.data.libraries.load(
            library_path,
            link=False,
        ) as (data_from, data_to):
            widget_names = tuple(
                name
                for name in data_from.objects
            )
            data_to.objects = list(widget_names)
    except (OSError, RuntimeError) as error:
        raise RuntimeError(
            f"Unable to load widget library: {library_path}"
        ) from error

    loaded_names = set()

    for source_name, imported_obj in zip(widget_names, data_to.objects):
        if imported_obj is None or imported_obj.type != "MESH":
            if imported_obj is not None:
                bpy.data.objects.remove(imported_obj, do_unlink=True)
            continue

        loaded_names.add(source_name)
        existing_obj = bpy.data.objects.get(source_name)
        if existing_obj and existing_obj != imported_obj:
            old_data = existing_obj.data
            existing_obj.data = imported_obj.data
            existing_obj.location = imported_obj.location
            existing_obj.rotation_mode = imported_obj.rotation_mode
            existing_obj.rotation_euler = imported_obj.rotation_euler
            existing_obj.scale = imported_obj.scale
            existing_obj.display_type = imported_obj.display_type
            existing_obj.hide_render = True
            sync_object_modifiers(imported_obj, existing_obj)
            bpy.data.objects.remove(imported_obj, do_unlink=True)
            if old_data and old_data.users == 0:
                bpy.data.meshes.remove(old_data)
            if collection.objects.get(existing_obj.name) is None:
                collection.objects.link(existing_obj)
            continue

        imported_obj.name = source_name
        imported_obj.hide_render = True
        if collection.objects.get(imported_obj.name) is None:
            collection.objects.link(imported_obj)

    if not loaded_names:
        raise RuntimeError(
            f"No mesh widgets found in library: {library_path}"
        )

    return loaded_names

def ensure_widget_collection(scene):
    collection = bpy.data.collections.get(_m_common.WGT_COLLECTION_NAME)
    if collection is None:
        collection = bpy.data.collections.new(_m_common.WGT_COLLECTION_NAME)
    elif collection.library:
        try:
            collection = collection.make_local() or collection
        except RuntimeError:
            pass
    for obj in list(iter_shape_objects_in_collection(collection)):
        if obj.library:
            try:
                obj.make_local()
            except RuntimeError:
                continue
        if obj.data and obj.data.library:
            try:
                obj.data.make_local()
            except RuntimeError:
                pass
    sync_widget_library(collection)

    if scene.collection.children.get(collection.name) is None:
        scene.collection.children.link(collection)
    collection.hide_render = True
    for obj in collection.objects:
        obj.hide_render = True
    for view_layer in scene.view_layers:
        layer_collection = find_layer_collection(view_layer.layer_collection, collection)
        if layer_collection:
            layer_collection.exclude = True

    return collection

def copy_edit_bone_transform(edit_bone, source):
    edit_bone.head = source["head"]
    edit_bone.tail = source["tail"]
    edit_bone.roll = source["roll"]

def copy_control_bone_transform(edit_bone, source, switch_direction=False):
    if switch_direction:
        edit_bone.head = source["tail"]
        edit_bone.tail = source["head"]
    else:
        edit_bone.head = source["head"]
        edit_bone.tail = source["tail"]
    edit_bone.roll = source["roll"]

def disable_inherit_rotation_from_switched_parent(
    edit_bone,
    spec,
    spec_by_source,
):
    if not spec.get("use_ik"):
        return
    parent_spec = spec_by_source.get(spec.get("parent"))
    if (
        parent_spec
        and parent_spec.get("switch_direction")
        and (
            spec["head"] - parent_spec["tail"]
        ).length <= 10 ** (-_m_common.POINT_KEY_PRECISION)
    ):
        edit_bone.use_inherit_rotation = False

def custom_shape_scale(pose_bone, settings, scale_factor=1.0, segment_length=None):
    if segment_length is not None:
        # Blender normally multiplies the widget by the control's rest length.
        # Compensate for that basis without changing the actual solver bone.
        bone_scale = pose_bone.bone.length if pose_bone.use_custom_shape_bone_size else 1.0
        scale_factor *= _m_common.POINT_WIDGET_SEGMENT_SCALE * segment_length / max(bone_scale, 1e-8)
    return tuple(value * scale_factor for value in settings.get("scale", (1.0, 1.0, 1.0)))


SHAPE_COLOR_DEFAULTS = {
    "normal": (0.8, 0.8, 0.8),
    "select": (1.0, 0.55, 0.1),
    "active": (1.0, 0.8, 0.2),
}


def apply_custom_shape(pose_bone, spec, shape_type, rotate_x=0.0, *, segment_length=None):
    if pose_bone is None:
        return
    recipe = dict(source=spec.get("shape_rule_source", spec.get("source_name", "")),
                  transform_source=spec.get("source_name", ""),
                  mode=spec.get("shape_recipe_mode", ""), kind=shape_type,
                  rotate_x=rotate_x, scale_factor=1.0)
    pose_bone[_m_common.FAST_SHAPE_BINDING_KEY] = json.dumps(recipe)
    shape_settings = spec.get("shapes", {}).get(shape_type, {})
    color_palette = shape_settings.get("color", "DEFAULT")
    pose_bone.color.palette = color_palette
    if color_palette == "CUSTOM":
        for channel, default in SHAPE_COLOR_DEFAULTS.items():
            setattr(pose_bone.color.custom, channel, shape_settings.get("color_" + channel, default))

    shape_name = shape_settings.get("object", "__NONE__")
    if not shape_name or shape_name == "__NONE__":
        pose_bone.custom_shape = None
        return
    shape = bpy.data.objects.get(shape_name)
    if shape is None:
        return

    try:
        pose_bone.custom_shape = shape
    except (TypeError, ValueError, RuntimeError):
        return
    pose_bone.custom_shape_wire_width = _m_common.DEFAULT_CUSTOM_SHAPE_WIRE_WIDTH
    source_length = max((spec["tail"] - spec["head"]).length, 0.000001)
    translation_y = (
        shape_settings.get("translation_y_factor", 0.0)
        * source_length
    )
    pose_bone.custom_shape_translation = (0.0, translation_y, 0.0)
    rotation = list(shape_settings.get("rotation", (0.0, 0.0, 0.0)))
    rotation[0] += rotate_x
    pose_bone.custom_shape_rotation_euler = rotation
    pose_bone.custom_shape_scale_xyz = custom_shape_scale(
        pose_bone, shape_settings, segment_length=segment_length,
    )

def multiply_custom_shape_scale(pose_bone, factor):
    if pose_bone is None:
        return
    if _m_common.FAST_SHAPE_BINDING_KEY in pose_bone:
        recipe = json.loads(pose_bone[_m_common.FAST_SHAPE_BINDING_KEY])
        recipe["scale_factor"] *= factor
        pose_bone[_m_common.FAST_SHAPE_BINDING_KEY] = json.dumps(recipe)
    if pose_bone.custom_shape is None:
        return
    pose_bone.custom_shape_scale_xyz = tuple(
        value * factor
        for value in pose_bone.custom_shape_scale_xyz
    )

def ik_target_shape_spec(root_spec, successor_spec=None, *, kind="ik"):
    if successor_spec is None:
        return root_spec

    shape_spec = dict(successor_spec)
    shape_spec["shape_rule_source"] = root_spec["source_name"]
    shape_spec["shape_recipe_mode"] = "ik_target" if kind == "ik" else "spl_follow"
    shape_spec["shapes"] = dict(root_spec.get("shapes", {}))
    settings = dict(
        root_spec.get("shapes", {}).get(kind, {})
    )
    successor_fk_settings = (
        successor_spec.get("shapes", {}).get("fk", {})
    )
    # This target takes the place of the successor's FK control. Match its
    # widget and offsets while retaining the system palette to distinguish modes.
    for key in ("object", "scale", "rotation", "translation_y_factor"):
        if key in successor_fk_settings:
            settings[key] = successor_fk_settings[key]
    shape_spec["shapes"][kind] = settings
    return shape_spec

def spline_target_shape_spec(root_spec, successor_spec=None):
    if successor_spec is None:
        return root_spec
    shape_spec = dict(successor_spec)
    shape_spec["shape_rule_source"] = root_spec["source_name"]
    shape_spec["shape_recipe_mode"] = "spl_target"
    shape_spec["shapes"] = dict(root_spec.get("shapes", {}))
    spline_settings = dict(
        root_spec.get("shapes", {}).get("spl", {})
    )
    successor_fk_settings = (
        successor_spec.get("shapes", {}).get("fk", {})
    )
    for property_name in ("scale", "translation_y_factor"):
        if property_name in successor_fk_settings:
            spline_settings[property_name] = successor_fk_settings[property_name]
    shape_spec["shapes"]["spl"] = spline_settings
    return shape_spec

def follow_ik_shape_spec(spec):
    shape_spec = dict(spec)
    shape_spec["shape_recipe_mode"] = "follow"
    shape_spec["shapes"] = dict(spec.get("shapes", {}))
    ik_settings = dict(spec.get("shapes", {}).get("ik", {}))
    fk_settings = spec.get("shapes", {}).get("fk", {})
    for property_name in (
        "scale",
        "translation_y_factor",
        "rotation",
    ):
        if property_name in fk_settings:
            ik_settings[property_name] = fk_settings[property_name]
    shape_spec["shapes"]["ik"] = ik_settings
    return shape_spec

def reconcile_fk_ik_widget_sizes(rig_obj, rule_map, keep_names=()):
    """Repair mismatched sizes of paired widgets after shape restoration."""
    changed = set()
    bones = rig_obj.pose.bones
    for ik in bones:
        if not ik.name.startswith(_m_common.IK_PREFIX) or ik.custom_shape is None or ik.name in keep_names:
            continue
        raw = ik.get(_m_common.FAST_SHAPE_BINDING_KEY)
        if not raw:
            continue
        recipe = json.loads(raw)
        if recipe.get("mode") not in {"ik_target", "follow"}:
            continue
        source = recipe.get("transform_source")
        rule = rule_map.get(source)
        if rule is None:
            continue
        fk = bones.get(_m_common.existing_control_bone_name(rig_obj, _m_common.FK_PREFIX, source))
        if (fk is None or fk.name in keep_names or fk.custom_shape != ik.custom_shape
                or fk.custom_shape_transform is not None or ik.custom_shape_transform is not None
                or fk.use_custom_shape_bone_size != ik.use_custom_shape_bone_size):
            continue
        fk_length = fk.bone.length if fk.use_custom_shape_bone_size else 1.0
        ik_length = ik.bone.length if ik.use_custom_shape_bone_size else 1.0
        if min(fk_length, ik_length) <= 1e-8:
            continue
        # Edit Mode roundoff must not cause repeated writes on fast refresh.
        ratio = ik_length / fk_length
        if abs(ratio - 1.0) <= 1e-5:
            ratio = 1.0
        if all(abs(f - i * ratio) <= 1e-6
               for f, i in zip(fk.custom_shape_scale_xyz, ik.custom_shape_scale_xyz)):
            continue
        # Match generated widgets using their META size, never a protected override.
        scale = rule.fk_shape_uniform_scale
        for bone, value in ((fk, scale), (ik, scale / ratio)):
            if any(abs(axis - value) > 1e-6 for axis in bone.custom_shape_scale_xyz):
                bone.custom_shape_scale_xyz = (value,) * 3
                changed.add(bone.name)
    return changed


# Runtime dependencies are imported after definitions to break import cycles.
from . import common as _m_common

from .common import bl_info
