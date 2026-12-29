# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig drivers."""

import bpy
import json
import re

def remap_pose_bone_path(data_path, bone_map):
    def replace(match):
        source_name = (
            match.group(1)
            .replace(r"\"", '"')
            .replace(r"\\", "\\")
        )
        destination_name = bone_map.get(source_name)
        if not destination_name:
            return match.group(0)
        return (
            f'pose.bones["'
            f'{bpy.utils.escape_identifier(destination_name)}'
            f'"]'
        )

    return _m_weights.POSE_BONE_PATH_PATTERN.sub(replace, data_path or "")

def pose_bone_names_from_path(data_path):
    return [
        match.group(1).replace(r'\"', '"').replace(r"\\", "\\")
        for match in _m_weights.POSE_BONE_PATH_PATTERN.finditer(data_path or "")
    ]

def recover_meta_bone_name(meta_obj, generated_name):
    if not generated_name or meta_obj is None:
        return ""
    if meta_obj.data.bones.get(generated_name):
        return generated_name
    prefixes = (
        _m_common.MCH_STRETCH_PREFIX,
        _m_common.BBSH_PREFIX,
        _m_common.BBEH_PREFIX,
        _m_common.TWEAK_MERGED_PREFIX,
        *_m_common.SIMPLE_CONTROL_PREFIXES,
        _m_common.ORG_PREFIX,
        _m_common.MCH_PREFIX,
        _m_common.IK_PREFIX,
        _m_common.FK_PREFIX,
        _m_common.SPL_PREFIX,
        _m_common.DEF_PREFIX,
    )
    suffixes = (
        "_Target",
        "_PoleTarget",
        "_Parent",
        "_Connector",
        "_End",
        "_SD",
    )
    for prefix in prefixes:
        if not generated_name.startswith(prefix):
            continue
        source_name = _m_common.source_name_from_generated(
            generated_name,
            prefix,
            suffixes,
        )
        base_name, side_suffix = _m_common.split_side_suffix(source_name)
        base_name = re.sub(r"\.\d{3}$", "", base_name)
        source_name = f"{base_name}{side_suffix}"
        if meta_obj.data.bones.get(source_name):
            return source_name
    return ""

def build_driver_bone_map(rig_obj):
    priority_prefixes = (
        _m_common.DEF_PREFIX,
        _m_common.MCH_PREFIX,
        *_m_common.SIMPLE_CONTROL_PREFIXES,
        _m_common.ORG_PREFIX,
        _m_common.IK_PREFIX,
        _m_common.FK_PREFIX,
    )
    bone_map = {}
    for prefix in priority_prefixes:
        for bone in rig_obj.data.bones:
            if not bone.name.startswith(prefix):
                continue
            source_name = _m_common.source_name_from_generated(
                bone.name,
                prefix,
                (
                    "_Target",
                    "_PoleTarget",
                    "_Parent",
                    "_Connector",
                    "_End",
                    "_SD",
                ),
            )
            bone_map.setdefault(source_name, bone.name)
    try:
        stored_map = json.loads(
            str(rig_obj.get(_m_common.RIG_DRIVER_BONE_MAP_KEY, "{}"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        stored_map = {}
    if isinstance(stored_map, dict):
        for source_name, destination_name in stored_map.items():
            source_name = str(source_name)
            destination_name = str(destination_name)
            if rig_obj.data.bones.get(destination_name):
                bone_map[source_name] = destination_name
    try:
        alias_map = json.loads(
            str(rig_obj.get(_m_common.RIG_DRIVER_BONE_ALIAS_MAP_KEY, "{}"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        alias_map = {}
    if isinstance(alias_map, dict):
        for previous_name, destination_name in alias_map.items():
            previous_name = str(previous_name)
            destination_name = str(destination_name)
            if (
                previous_name not in bone_map
                and rig_obj.data.bones.get(destination_name)
            ):
                bone_map[previous_name] = destination_name
    return bone_map

def rebind_driver_fcurves(
    fcurves,
    meta_obj,
    rig_obj,
    bone_map,
    remap_driven_paths=False,
):
    updated_drivers = 0
    updated_targets = 0
    deferred_targets = 0
    unresolved_targets = 0
    for fcurve in fcurves:
        data_path = str(getattr(fcurve, "data_path", ""))
        # A previous IK-only block can leave IK→FK aliases for user drivers.
        # The new solver still owns its own stretch and rotation channels.
        if remap_driven_paths and _m_mechanics.is_solver_driver(rig_obj, fcurve):
            continue
        if (
            '.constraints["Switch Parent"].targets[' in data_path
            and data_path.endswith(".weight")
        ):
            # Generated Parent Switch weight drivers already point at the
            # generated RIG property and must not be treated as META drivers.
            continue
        driver_changed = False
        if remap_driven_paths:
            remapped_path = remap_pose_bone_path(
                fcurve.data_path,
                bone_map,
            )
            if (
                remapped_path != fcurve.data_path
                or _m_weights.POSE_BONE_PATH_PATTERN.search(fcurve.data_path or "")
            ):
                fcurve.data_path = remapped_path
                driver_changed = True

        for variable in fcurve.driver.variables:
            for target in variable.targets:
                target_changed = False
                bone_target = getattr(target, "bone_target", "")
                destination_bone = bone_map.get(bone_target)
                data_path = getattr(target, "data_path", "")
                if (
                    variable.type != "CONTEXT_PROP"
                    and getattr(target, "id", None) is None
                ):
                    unresolved_targets += 1
                    continue
                path_bone_names = pose_bone_names_from_path(data_path)
                unresolved_path_bones = [
                    name for name in path_bone_names if name not in bone_map
                ]
                source_is_meta = target.id in {meta_obj, meta_obj.data}
                unresolved_bone_target = bool(
                    bone_target and not destination_bone
                )

                if source_is_meta and (
                    unresolved_bone_target or unresolved_path_bones
                ):
                    deferred_targets += 1
                    continue

                target_is_rig = target.id in {rig_obj, rig_obj.data}
                missing_rig_bone = bool(
                    bone_target
                    and target.id == rig_obj
                    and rig_obj.data.bones.get(bone_target) is None
                    and not destination_bone
                )
                missing_rig_path_bones = [
                    name
                    for name in path_bone_names
                    if rig_obj.data.bones.get(name) is None
                    and name not in bone_map
                ] if target.id == rig_obj else []
                if target_is_rig and (
                    missing_rig_bone or missing_rig_path_bones
                ):
                    recovered_bone = recover_meta_bone_name(
                        meta_obj,
                        bone_target,
                    )
                    recovered_paths = {
                        name: recover_meta_bone_name(meta_obj, name)
                        for name in missing_rig_path_bones
                    }
                    if (
                        (not missing_rig_bone or recovered_bone)
                        and all(recovered_paths.values())
                    ):
                        target.id = (
                            meta_obj.data
                            if target.id == rig_obj.data
                            else meta_obj
                        )
                        if recovered_bone:
                            target.bone_target = recovered_bone
                        if recovered_paths:
                            target.data_path = remap_pose_bone_path(
                                data_path,
                                recovered_paths,
                            )
                        target_changed = True
                        deferred_targets += 1
                        updated_targets += 1
                        driver_changed = True
                        continue

                if target.id == meta_obj:
                    target.id = rig_obj
                    target_changed = True
                elif target.id == meta_obj.data:
                    target.id = rig_obj.data
                    target_changed = True

                if (
                    destination_bone
                    and target.bone_target != destination_bone
                ):
                    target.bone_target = destination_bone
                    target_changed = True

                remapped_target_path = remap_pose_bone_path(
                    data_path,
                    bone_map,
                )
                if (
                    remapped_target_path != data_path
                    or (
                        data_path
                        and _m_weights.POSE_BONE_PATH_PATTERN.search(data_path)
                        and target.id in {rig_obj, rig_obj.data}
                    )
                ):
                    target.data_path = remapped_target_path
                    target_changed = True

                if target_changed:
                    updated_targets += 1
                    driver_changed = True

        if driver_changed:
            try:
                fcurve.driver.expression = fcurve.driver.expression
            except (AttributeError, TypeError, ValueError):
                pass
            updated_drivers += 1
    return (
        updated_drivers,
        updated_targets,
        deferred_targets,
        unresolved_targets,
    )

def clear_copied_meta_pose_drivers(rig_obj):
    try:
        stored_paths = json.loads(
            str(rig_obj.get(_m_common.RIG_META_POSE_DRIVER_PATHS_KEY, "[]"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        stored_paths = []
    stored_keys = {
        (str(item.get("data_path", "")), int(item.get("array_index", 0)))
        for item in stored_paths
        if isinstance(item, dict) and item.get("data_path")
    }
    animation_data = rig_obj.animation_data
    drivers = getattr(animation_data, "drivers", None) if animation_data else None
    if drivers is not None and stored_keys:
        for fcurve in list(drivers):
            if (fcurve.data_path, fcurve.array_index) not in stored_keys:
                continue
            try:
                drivers.remove(fcurve)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                try:
                    rig_obj.driver_remove(
                        fcurve.data_path,
                        fcurve.array_index,
                    )
                except (AttributeError, RuntimeError, TypeError, ValueError):
                    pass
    _m_common.set_id_property(rig_obj, _m_common.RIG_META_POSE_DRIVER_PATHS_KEY, "[]")

def copy_driver_target(
    source_target,
    destination_target,
    meta_obj,
    rig_obj,
    bone_map,
):
    source_id = getattr(source_target, "id", None)
    source_is_meta = source_id in {meta_obj, meta_obj.data}
    if source_id == meta_obj:
        destination_id = rig_obj
    elif source_id == meta_obj.data:
        destination_id = rig_obj.data
    else:
        destination_id = source_id

    if hasattr(destination_target, "id_type"):
        try:
            destination_target.id_type = source_target.id_type
        except (AttributeError, TypeError, ValueError):
            pass
    try:
        destination_target.id = destination_id
    except (AttributeError, TypeError, ValueError):
        pass

    for identifier in (
        "bone_target",
        "transform_type",
        "transform_space",
        "rotation_mode",
        "context_property",
    ):
        if not hasattr(source_target, identifier):
            continue
        value = getattr(source_target, identifier)
        if identifier == "bone_target" and source_is_meta:
            value = bone_map.get(value, value)
        try:
            setattr(destination_target, identifier, value)
        except (AttributeError, TypeError, ValueError):
            pass

    if hasattr(source_target, "data_path"):
        try:
            destination_target.data_path = (
                remap_pose_bone_path(source_target.data_path, bone_map)
                if source_is_meta
                else source_target.data_path
            )
        except (AttributeError, TypeError, ValueError):
            pass

def copy_driver_variables(
    source_driver,
    destination_driver,
    meta_obj,
    rig_obj,
    bone_map,
):
    while destination_driver.variables:
        destination_driver.variables.remove(destination_driver.variables[0])
    for source_variable in source_driver.variables:
        destination_variable = destination_driver.variables.new()
        destination_variable.name = source_variable.name
        destination_variable.type = source_variable.type
        for source_target, destination_target in zip(
            source_variable.targets,
            destination_variable.targets,
        ):
            copy_driver_target(
                source_target,
                destination_target,
                meta_obj,
                rig_obj,
                bone_map,
            )

def copy_fcurve_modifiers(source_fcurve, destination_fcurve):
    while destination_fcurve.modifiers:
        destination_fcurve.modifiers.remove(destination_fcurve.modifiers[0])
    for source_modifier in source_fcurve.modifiers:
        try:
            destination_modifier = destination_fcurve.modifiers.new(
                source_modifier.type
            )
        except (AttributeError, RuntimeError, TypeError, ValueError):
            continue
        for prop in source_modifier.bl_rna.properties:
            identifier = prop.identifier
            if identifier in {"rna_type", "type"} or prop.is_readonly:
                continue
            try:
                setattr(
                    destination_modifier,
                    identifier,
                    getattr(source_modifier, identifier),
                )
            except (AttributeError, RuntimeError, TypeError, ValueError):
                continue

def copy_meta_pose_drivers(meta_obj, rig_obj):
    clear_copied_meta_pose_drivers(rig_obj)
    source_animation = meta_obj.animation_data
    source_drivers = (
        getattr(source_animation, "drivers", None)
        if source_animation
        else None
    )
    if source_drivers is None:
        return 0

    bone_map = build_driver_bone_map(rig_obj)
    copied_paths = []
    copied_count = 0
    destination_animation = rig_obj.animation_data_create()
    destination_drivers = getattr(destination_animation, "drivers", None)

    for source_fcurve in source_drivers:
        source_bones = pose_bone_names_from_path(source_fcurve.data_path)
        if not source_bones or any(name not in bone_map for name in source_bones):
            continue
        destination_path = remap_pose_bone_path(
            source_fcurve.data_path,
            bone_map,
        )
        if destination_path == source_fcurve.data_path:
            continue
        if (
            destination_drivers is not None
            and destination_drivers.find(
                destination_path,
                index=source_fcurve.array_index,
            )
            is not None
        ):
            continue
        try:
            destination_fcurve = rig_obj.driver_add(
                destination_path,
                source_fcurve.array_index,
            )
        except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
            continue

        for identifier in (
            "mute",
            "lock",
            "select",
            "color_mode",
            "color",
            "extrapolation",
        ):
            if not hasattr(source_fcurve, identifier):
                continue
            try:
                setattr(
                    destination_fcurve,
                    identifier,
                    getattr(source_fcurve, identifier),
                )
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass

        destination_driver = destination_fcurve.driver
        source_driver = source_fcurve.driver
        try:
            destination_driver.type = source_driver.type
            destination_driver.use_self = source_driver.use_self
        except (AttributeError, TypeError, ValueError):
            pass
        copy_driver_variables(
            source_driver,
            destination_driver,
            meta_obj,
            rig_obj,
            bone_map,
        )
        try:
            destination_driver.expression = source_driver.expression
        except (AttributeError, TypeError, ValueError):
            pass
        copy_fcurve_modifiers(source_fcurve, destination_fcurve)
        copied_paths.append(
            {
                "data_path": destination_path,
                "array_index": source_fcurve.array_index,
            }
        )
        copied_count += 1

    _m_common.set_id_property(
        rig_obj,
        _m_common.RIG_META_POSE_DRIVER_PATHS_KEY,
        json.dumps(copied_paths, ensure_ascii=False, sort_keys=True),
    )
    rig_obj.update_tag()
    return copied_count

def iter_animation_driver_owners():
    """Yield every editable Blender data-block that currently owns drivers."""
    seen = set()
    for prop in bpy.data.bl_rna.properties:
        if prop.identifier == "rna_type" or prop.type != "COLLECTION":
            continue
        try:
            data_blocks = getattr(bpy.data, prop.identifier)
        except (AttributeError, ReferenceError, TypeError):
            continue
        for owner in data_blocks:
            try:
                pointer = owner.as_pointer()
                animation_data = getattr(owner, "animation_data", None)
                drivers = (
                    getattr(animation_data, "drivers", None)
                    if animation_data
                    else None
                )
            except (AttributeError, ReferenceError, TypeError):
                continue
            if pointer in seen or drivers is None or not len(drivers):
                continue
            seen.add(pointer)
            yield owner, drivers

SHAPE_KEY_DRIVER_BINDINGS_KEY = "shot_rig_shape_key_driver_bindings"

def shape_key_driver_bindings(owner, drivers, meta_obj, rig_obj, bone_map):
    """Persist exact source paths so swaps need no scene-wide driver search."""
    if not isinstance(owner, bpy.types.Key):
        return []
    reverse_map = {
        destination: source for source, destination in bone_map.items()
        if meta_obj.data.bones.get(source) is not None
    }
    bindings = []
    for curve in drivers:
        for variable in curve.driver.variables:
            for index, target in enumerate(variable.targets):
                target_id = getattr(target, "id", None)
                if target_id not in {meta_obj, meta_obj.data, rig_obj, rig_obj.data}:
                    continue
                bone = str(getattr(target, "bone_target", ""))
                path = str(getattr(target, "data_path", ""))
                if target_id in {rig_obj, rig_obj.data}:
                    bone = reverse_map.get(bone, bone)
                    path = remap_pose_bone_path(path, reverse_map)
                if (
                    (bone and bone not in bone_map)
                    or any(name not in bone_map for name in pose_bone_names_from_path(path))
                ):
                    continue
                bindings.append({
                    "owner": owner.name,
                    "curve": curve.data_path,
                    "array_index": curve.array_index,
                    "variable": variable.name,
                    "target": index,
                    "data": target_id in {meta_obj.data, rig_obj.data},
                    "meta_bone": bone,
                    "meta_path": path,
                    "rig_bone": bone_map.get(bone, bone),
                    "rig_path": remap_pose_bone_path(path, bone_map),
                })
    return bindings

def switch_shape_key_driver_bindings(meta_obj, rig_obj, mode):
    """Touch only recorded Shape Key targets; do not scan meshes or scene IDs."""
    try:
        bindings = json.loads(str(rig_obj.get(SHAPE_KEY_DRIVER_BINDINGS_KEY, "[]")))
    except (TypeError, ValueError):
        return 0
    changed = 0
    owners = set()
    for binding in bindings:
        owner = bpy.data.shape_keys.get(binding["owner"])
        animation = getattr(owner, "animation_data", None)
        if animation is None or not _m_common.id_data_is_editable(owner):
            continue
        curve = animation.drivers.find(binding["curve"], index=binding["array_index"])
        if curve is None:
            continue
        variable = curve.driver.variables.get(binding["variable"])
        if variable is None or binding["target"] >= len(variable.targets):
            continue
        target = variable.targets[binding["target"]]
        meta_id = meta_obj.data if binding["data"] else meta_obj
        rig_id = rig_obj.data if binding["data"] else rig_obj
        current = (target.id, target.bone_target, target.data_path)
        meta_values = (meta_id, binding["meta_bone"], binding["meta_path"])
        rig_values = (rig_id, binding["rig_bone"], binding["rig_path"])
        desired = meta_values if mode == "META" else rig_values
        # Respect user edits and targets belonging to another pair.
        if current not in (meta_values, rig_values) or current == desired:
            continue
        target.id, target.bone_target, target.data_path = desired
        curve.driver.expression = curve.driver.expression
        owners.add(owner)
        changed += 1
    for owner in owners:
        owner.update_tag()
    return changed

def rebind_shape_key_drivers(meta_obj, rig_obj):
    bone_map = build_driver_bone_map(rig_obj)
    shape_bindings = []
    updated_targets = 0
    updated_drivers = 0
    deferred_targets = 0
    unresolved_targets = 0
    updated_owners = set()

    for owner, drivers in iter_animation_driver_owners():
        if owner in {meta_obj, meta_obj.data}:
            # META remains the editable source of truth. Only consumers and
            # copied RIG-side drivers are rebound.
            continue
        if not _m_common.id_data_is_editable(owner):
            continue
        shape_bindings.extend(
            shape_key_driver_bindings(owner, drivers, meta_obj, rig_obj, bone_map)
        )
        try:
            (
                driver_count,
                target_count,
                deferred_count,
                unresolved_count,
            ) = rebind_driver_fcurves(
                drivers,
                meta_obj,
                rig_obj,
                bone_map,
                remap_driven_paths=owner == rig_obj,
            )
        except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
            continue
        deferred_targets += deferred_count
        unresolved_targets += unresolved_count
        if driver_count:
            updated_owners.add(getattr(owner, "name_full", owner.name))
            updated_drivers += driver_count
            updated_targets += target_count
            owner.update_tag()

    _m_common.set_id_property(
        rig_obj, SHAPE_KEY_DRIVER_BINDINGS_KEY,
        json.dumps(shape_bindings, ensure_ascii=False),
    )
    rig_obj.update_tag()
    rig_obj.data.update_tag()
    view_layer = getattr(bpy.context, "view_layer", None)
    if view_layer is not None:
        view_layer.update()
    _m_common.set_id_property(
        rig_obj,
        "shot_rig_deferred_driver_targets",
        deferred_targets,
    )
    _m_common.set_id_property(
        rig_obj,
        _m_common.RIG_UNRESOLVED_DRIVER_TARGETS_KEY,
        unresolved_targets,
    )
    return len(updated_owners), updated_drivers, updated_targets


# Runtime dependencies are imported after definitions to break import cycles.
from . import common as _m_common
from . import mechanics as _m_mechanics
from . import weights as _m_weights

from .common import bl_info
