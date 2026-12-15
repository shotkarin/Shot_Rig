# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Migration of generated control names during a full build."""

import json

import bpy

from . import common


def migrate_generated_control_names(rig):
    """Rename the old bones before snapshots so Blender retargets native paths."""
    if rig is None or rig.type != "ARMATURE":
        return
    bones = rig.data.bones
    poles = {
        constraint.pole_subtarget
        for bone in rig.pose.bones for constraint in bone.constraints
        if constraint.type == "IK" and constraint.pole_target == rig
    }
    legacy = {}
    for bone in bones:
        name = bone.name
        if name.startswith(common.LEGACY_TGT_PREFIX):
            legacy[name] = name.removeprefix(common.LEGACY_TGT_PREFIX)
        elif name in poles and name.startswith(common.IK_PREFIX) and common.is_automatic_pole_name(name):
            legacy[name] = name.removeprefix(common.IK_PREFIX)
    if not legacy:
        return

    # Keep the names of Simple Controls stable even if an automatic pole
    # happens to request the same name. Blender suffixes the later pole.
    renamed = {}
    for old in sorted(legacy, key=lambda name: name.startswith(common.IK_PREFIX)):
        bone = bones[old]
        bone.name = common.CTRL_PREFIX + legacy[old]
        renamed[old] = bone.name

    for key, remap_keys in (
        (common.RIG_META_CONSTRAINT_MAP_KEY, True),
        (common.RIG_DRIVER_BONE_MAP_KEY, False),
        (common.RIG_DRIVER_BONE_ALIAS_MAP_KEY, False),
    ):
        try:
            entries = json.loads(rig.get(key, "{}"))
        except (TypeError, ValueError):
            continue
        if isinstance(entries, dict) and entries:
            if remap_keys:
                entries = {renamed.get(name, name): value for name, value in entries.items()}
            else:
                entries = {name: renamed.get(value, value) if isinstance(value, str) else value
                           for name, value in entries.items()}
            common.set_id_property(rig, key, json.dumps(entries, ensure_ascii=False))

    from . import visibility

    # RNA and ID-property strings are not native bone links; update those too.
    collections = rig.data.collections_all
    collection_names = {}
    for collection in tuple(collections):
        name = collection.name
        if name.startswith(("TGT-", "Hidden (TGT-")) or name in {"TGT", "Hidden (TGT)"}:
            desired = name.replace("TGT", "CTRL", 1)
            if collections.get(desired) is None:
                collection.name = desired
                collection_names[name] = collection.name
    for bone in bones:
        for key in (common.BONE_VISIBILITY_COLLECTIONS_KEY,
                    visibility.BUILT_CONTROL_COLLECTIONS_KEY, visibility.AUTO_CONTROL_COLLECTIONS_KEY):
            names = bone.get(key)
            if isinstance(names, str):
                updated = "\n".join(collection_names.get(n, n) for n in names.splitlines())
                if updated != names:
                    common.set_id_property(bone, key, updated, overridable=False)

    for owner in bpy.data.objects:
        if owner.type != "ARMATURE" or not common.id_data_is_editable(owner):
            continue
        retarget_source = getattr(owner, "shot_rig_retarget_target", None) == rig
        orientation_source = getattr(owner, "shot_rig_orientation_target", None) == rig
        if owner == rig or retarget_source:
            for block in owner.shot_rig_retarget_rules:
                if owner == rig and block.owner_bone in renamed:
                    block.owner_bone = renamed[block.owner_bone]
                if retarget_source and block.target_bone in renamed:
                    block.target_bone = renamed[block.target_bone]
        if orientation_source:
            for block in owner.shot_rig_orientation_rules:
                if block.target_bone in renamed:
                    block.target_bone = renamed[block.target_bone]
