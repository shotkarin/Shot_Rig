# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig collections."""



def remove_empty_bone_collections(armature_data):
    removed_names = []
    while True:
        collections = tuple(
            getattr(
                armature_data,
                "collections_all",
                armature_data.collections,
            )
        )
        empty_leaves = [
            collection
            for collection in collections
            if len(collection.bones) == 0
            and len(collection.children) == 0
        ]
        if not empty_leaves:
            break

        removed_in_pass = False
        for collection in empty_leaves:
            name = collection.name
            try:
                armature_data.collections.remove(collection)
            except (RuntimeError, TypeError, ValueError):
                continue
            removed_names.append(name)
            removed_in_pass = True

        if not removed_in_pass:
            break

    return removed_names

def is_hidden_rig_collection(collection):
    return collection.name.startswith("Hidden (") and collection.name.endswith(")")

def rig_collection_visibility_group(collection):
    if collection.name == _m_common.ROOT_BONE_NAME:
        return "CONTROLS"
    if is_hidden_rig_collection(collection):
        return "HIDDEN"
    kind = collection.name.split("-", 1)[0].upper()
    if kind in _m_common.INTERNAL_BONE_TYPES:
        return "HIDDEN"
    if kind in _m_common.CONTROL_VISIBILITY_TYPES:
        return "CONTROLS"
    if kind in _m_common.TWEAK_BB_VISIBILITY_TYPES:
        return "TWEAK_BB"
    return "DEF" if kind == "DEF" else ""

def rig_visibility_collections(armature_data):
    groups = {}
    for collection in armature_data.collections_all:
        group = rig_collection_visibility_group(collection)
        if group:
            groups.setdefault(group, []).append(collection)
    return groups

def rig_visibility_group_is_enabled(rig_obj, group, collections):
    if group == "CONTROLS":
        # Some control collections are intentionally inactive in each mode.
        return bool(collections) and bool(rig_obj.get(_m_common.BONE_TYPE_VISIBILITY_KEY + group, True))
    return bool(collections) and all(map(bone_collection_is_visible, collections))

def migrate_rig_visibility_groups(rig_obj):
    """Retire 0.53.6 gates whose controls are no longer in the panel."""
    retired = {
        kind: key for kind in _m_common.RETIRED_VISIBILITY_TYPES
        if (key := _m_common.BONE_TYPE_VISIBILITY_KEY + kind) in rig_obj
    }
    if not retired or not _m_common.id_data_is_editable(rig_obj.data):
        return
    unhide = set()
    for kind, key in retired.items():
        was_hidden = not rig_obj[key]
        if _m_common.delete_id_property(rig_obj, key) and was_hidden and kind not in _m_common.INTERNAL_BONE_TYPES:
            unhide.add(kind)
    if not unhide:
        return
    for collection in rig_obj.data.collections_all:
        if collection.name.split("-", 1)[0].upper() in unhide:
            group = rig_collection_visibility_group(collection)
            set_bone_collection_visible(collection, rig_obj.get(_m_common.BONE_TYPE_VISIBILITY_KEY + group, True))
    if unhide & _m_common.KINEMATIC_BONE_TYPES:
        _m_visibility.update_ik_fk_collection_visibility(rig_obj)

def bone_collection_is_visible(collection):
    if hasattr(collection, "is_visible"):
        try:
            return bool(collection.is_visible)
        except (AttributeError, RuntimeError):
            pass
    if hasattr(collection, "hide_viewport"):
        return not bool(collection.hide_viewport)
    return True

def set_bone_collection_visible(collection, visible):
    if collection is None:
        return
    visible = bool(visible)
    try:
        # Even a same-value RNA assignment tags the armature for evaluation.
        if bool(collection.is_visible) != visible:
            collection.is_visible = visible
    except (AttributeError, RuntimeError):
        pass
    if hasattr(collection, "hide_viewport") and bool(collection.hide_viewport) == visible:
        collection.hide_viewport = not visible

def initialize_rig_collection_visibility(rig_obj):
    for collection in rig_obj.data.collections_all:
        group = rig_collection_visibility_group(collection)
        is_visible = rig_obj.get(_m_common.BONE_TYPE_VISIBILITY_KEY + group)
        if is_visible is None:
            if group == "TWEAK_BB":
                # Preserve older rigs' separate settings until the user first
                # toggles the combined layer, including mixed visibility.
                legacy_kind = collection.name.split("-", 1)[0].upper()
                is_visible = rig_obj.get(_m_common.BONE_TYPE_VISIBILITY_KEY + legacy_kind, True)
            else:
                is_visible = group != "HIDDEN"
        set_bone_collection_visible(collection, is_visible)
        if hasattr(collection, "is_solo"):
            collection.is_solo = False

def reset_generated_visibility(rig_obj):
    """Defaults for a full build, without changing custom collection membership."""
    for kind in _m_common.RETIRED_VISIBILITY_TYPES | _m_common.TWEAK_BB_VISIBILITY_TYPES:
        _m_common.delete_id_property(rig_obj, _m_common.BONE_TYPE_VISIBILITY_KEY + kind)
    for group in _m_common.RIG_VISIBILITY_GROUPS:
        _m_common.set_id_property(rig_obj, _m_common.BONE_TYPE_VISIBILITY_KEY + group, group == "CONTROLS")
    for collection in rig_obj.data.collections_all:
        group = rig_collection_visibility_group(collection)
        if group:
            set_bone_collection_visible(collection, group == "CONTROLS")
        if collection.is_solo:
            collection.is_solo = False
    _m_common.IK_FK_VISIBILITY_CACHE.pop(rig_obj.as_pointer(), None)
    _m_visibility.update_ik_fk_collection_visibility(rig_obj)

def set_pose_bone_transform_locks(
    rig_obj,
    hidden_bone_names,
    forced_locked_names=(),
    forced_location_locked_names=(),
    forced_rotation_scale_locked_names=(),
):
    forced_locked_names = set(forced_locked_names)
    forced_location_locked_names = set(forced_location_locked_names)
    forced_rotation_scale_locked_names = set(
        forced_rotation_scale_locked_names
    )
    animatable_names = {_m_common.ROOT_BONE_NAME}
    animatable_prefixes = (
        _m_common.FK_PREFIX,
        _m_common.IK_PREFIX,
        _m_common.SPL_PREFIX,
        *_m_common.SIMPLE_CONTROL_PREFIXES,
        _m_common.BBSH_PREFIX,
        _m_common.BBEH_PREFIX,
        _m_common.TWEAK_START_PREFIX,
        _m_common.TWEAK_END_PREFIX,
        _m_common.TWEAK_MERGED_PREFIX,
    )
    for pose_bone in rig_obj.pose.bones:
        if pose_bone.name.startswith(animatable_prefixes):
            animatable_names.add(pose_bone.name)

    for pose_bone in rig_obj.pose.bones:
        if pose_bone.name in forced_locked_names:
            pose_bone.lock_location = (True, True, True)
            pose_bone.lock_rotation = (True, True, True)
            pose_bone.lock_rotation_w = True
            pose_bone.lock_rotations_4d = True
            pose_bone.lock_scale = (False, False, False)
            continue

        if pose_bone.name in forced_rotation_scale_locked_names:
            pose_bone.lock_location = (False, False, False)
            pose_bone.lock_rotation = (True, True, True)
            pose_bone.lock_rotation_w = True
            pose_bone.lock_rotations_4d = True
            pose_bone.lock_scale = (True, True, True)
            continue

        if pose_bone.name not in animatable_names:
            pose_bone.lock_location = (True, True, True)
            pose_bone.lock_rotation = (True, True, True)
            pose_bone.lock_rotation_w = True
            pose_bone.lock_rotations_4d = True
            pose_bone.lock_scale = (True, True, True)
        elif pose_bone.name.startswith((_m_common.BBSH_PREFIX, _m_common.BBEH_PREFIX)):
            pose_bone.lock_location = (True, True, True)
        elif pose_bone.name in forced_location_locked_names:
            pose_bone.lock_location = (True, True, True)

# Runtime dependencies are imported after definitions to break import cycles.
from . import common as _m_common
from . import visibility as _m_visibility

from .common import bl_info
