# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""System switching and frame-time visibility for generated controls."""

import bpy
import json
import math
import re
from bpy.app.handlers import persistent

def resolve_rule_ik_chain(meta_obj, rule, rules):
    if not meta_obj or not rule.bone_name or rule.bone_name not in meta_obj.data.bones:
        return [], None, []

    direct_rule_bones = {
        other_rule.bone_name
        for other_rule in rules
        if (
            other_rule.enabled
            and other_rule.bone_name
            and other_rule.bone_name != rule.bone_name
            and other_rule.bone_name in meta_obj.data.bones
        )
    }
    direct_rule_bones.update(_m_rig_model.collection_excluded_source_names(meta_obj, rules))
    result = [rule.bone_name]
    bone = meta_obj.data.bones.get(rule.bone_name)
    depth = 0

    while bone and rule_child_depth_allows(rule, depth + 1):
        children = [
            child
            for child in bone.children
            if child.name not in direct_rule_bones
        ]
        if len(children) > 1:
            return result, bone.name, [child.name for child in children]
        if not children:
            break
        bone = children[0]
        result.append(bone.name)
        depth += 1

    return result, None, []

def rule_ik_chain_names(meta_obj, rule, rules):
    runtime_chain = _m_storage.runtime_names_from_string(
        getattr(rule, "runtime_ik_chain", "")
    )
    if (
        runtime_chain
        and (
            not meta_obj
            or meta_obj.type != "ARMATURE"
            or rule.bone_name not in meta_obj.data.bones
        )
    ):
        return runtime_chain
    chain, _branch_bone, _branch_children = resolve_rule_ik_chain(
        meta_obj,
        rule,
        rules,
    )
    return chain or runtime_chain

def rule_child_depth_allows(rule, depth):
    # Bone Blocks always propagate through descendants. Direct enabled blocks
    # remain explicit boundaries in the callers that resolve a chain.
    return bool(rule and depth >= 0)

def bone_depth_from_ancestor(bone, ancestor_name):
    depth = 0
    current = bone
    while current and current.parent:
        depth += 1
        current = current.parent
        if current.name == ancestor_name:
            return depth
    return None

def ik_fk_property_key_from_identity(identity):
    safe_identity = "".join(
        character if character.isalnum() else "_"
        for character in (identity or "chain")
    ).strip("_")
    safe_identity = re.sub(r"_+", "_", safe_identity) or "chain"
    return f"shot_rig_ik_fk_{safe_identity}"

def rule_property_identity(rule):
    if rule is None:
        return "chain"
    return (
        (getattr(rule, "rig_chain_property_name", "") or "").strip()
        or (getattr(rule, "rig_chain_name", "") or "").strip()
        or (getattr(rule, "block_label", "") or "").strip()
        or getattr(rule, "bone_name", "")
        or "chain"
    )

def ik_fk_property_key(rule):
    return ik_fk_property_key_from_identity(rule_property_identity(rule))

def rule_uses_system_switch_property(rule):
    return bool(
        rule
        and getattr(rule, "enabled", False)
        and not getattr(rule, "target", False)
        and sum(
            bool(getattr(rule, property_name, False))
            for property_name in ("fk", "ik", "spline_ik")
        ) >= 2
    )

def stretch_property_key(rule):
    identity = rule_property_identity(rule)
    safe_identity = "".join(
        character if character.isalnum() else "_"
        for character in identity
    ).strip("_")
    safe_identity = re.sub(r"_+", "_", safe_identity) or "chain"
    return f"shot_rig_stretch_{safe_identity}"

def rule_uses_stretch_property(rule):
    return bool(
        rule
        and getattr(rule, "enabled", False)
        and not getattr(rule, "target", False)
        and getattr(rule, "ik", False)
    )

def ik_rotation_property_key(rule):
    # Use the persistent source-bone UID, not the editable UI chain label.
    identity = rule.bone_uid or rule.bone_name
    return f"shot_rig_ik_rotation_{identity}"

def parent_switch_property_key_from_identity(identity):
    safe_identity = "".join(
        character if character.isalnum() else "_"
        for character in (identity or "target")
    ).strip("_")
    safe_identity = re.sub(r"_+", "_", safe_identity) or "target"
    return f"shot_rig_parent_{safe_identity}"

def parent_switch_property_key(rule):
    return parent_switch_property_key_from_identity(
        rule_property_identity(rule)
    )

def set_parent_switch_id_property(
    rig_obj,
    key,
    value,
    parent_count,
):
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0.0
    value = max(0.0, min(1.0, value))
    if not _m_common.set_id_property(rig_obj, key, value):
        return False
    try:
        rig_obj.id_properties_ui(key).update(
            min=0.0,
            max=1.0,
            soft_min=0.0,
            soft_max=1.0,
            step=0.01,
            precision=3,
            description="Blend between the configured parents of this control.",
        )
    except (AttributeError, TypeError, RuntimeError):
        pass
    return True

def parent_switch_value_for_index(parent_index, parent_count):
    maximum_index = max(0, int(parent_count) - 1)
    if maximum_index == 0:
        return 0.0
    try:
        parent_index = int(parent_index)
    except (TypeError, ValueError):
        parent_index = 0
    parent_index = max(0, min(maximum_index, parent_index))
    return parent_index / maximum_index

def parent_switch_property_uses_legacy_indices(rig_obj, key):
    if rig_obj is None or key not in rig_obj:
        return False
    try:
        ui_data = rig_obj.id_properties_ui(key).as_dict()
        return float(ui_data.get("max", 1.0)) > 1.000001
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
        return False

def parent_switch_normalized_value(rig_obj, key, parent_count):
    value = rig_obj.get(key, 0.0) if rig_obj is not None else 0.0
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0.0

    # RIGs made before the continuous Parent Switch stored a parent index and
    # exposed an ID-property maximum of parent_count - 1. Read that value as
    # its equivalent anchor on the normalized 0..1 range.
    maximum_index = max(0, int(parent_count) - 1)
    if (
        parent_switch_property_uses_legacy_indices(rig_obj, key)
        and maximum_index
    ):
        value /= maximum_index
    return max(0.0, min(1.0, value))

def parent_switch_index_from_value(value, parent_count):
    maximum_index = max(0, int(parent_count) - 1)
    if maximum_index == 0:
        return 0
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0.0
    return max(0, min(maximum_index, int(round(value * maximum_index))))

def parent_switch_weights(value, parent_count):
    parent_count = max(0, int(parent_count))
    if parent_count == 0:
        return ()
    if parent_count == 1:
        return (1.0,)
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0.0
    position = max(0.0, min(1.0, value)) * (parent_count - 1)
    lower_index = int(math.floor(position))
    upper_index = min(parent_count - 1, lower_index + 1)
    factor = position - lower_index
    weights = [0.0] * parent_count
    weights[lower_index] = 1.0 - factor
    weights[upper_index] += factor
    return tuple(weights)

def add_parent_switch_weight_driver(
    constraint_target,
    rig_obj,
    property_key,
    parent_index,
    parent_count,
):
    if parent_count <= 1:
        return None
    anchor = parent_switch_value_for_index(parent_index, parent_count)
    interval = 1.0 / (parent_count - 1)
    try:
        fcurve = constraint_target.driver_add("weight")
    except (AttributeError, RuntimeError, TypeError):
        return None
    driver = fcurve.driver
    driver.type = "SCRIPTED"
    while driver.variables:
        driver.variables.remove(driver.variables[0])
    variable = driver.variables.new()
    variable.name = "blend"
    variable.type = "SINGLE_PROP"
    target = variable.targets[0]
    target.id = rig_obj
    target.data_path = _m_common.id_property_path(property_key)
    driver.expression = (
        f"max(0.0, 1.0 - abs(blend - {anchor:.12g}) / "
        f"{interval:.12g})"
    )
    return fcurve

def migrate_parent_switch_animation_to_normalized(
    rig_obj,
    key,
    parent_count,
):
    if not parent_switch_property_uses_legacy_indices(rig_obj, key):
        return 0
    divisor = max(1, int(parent_count) - 1)
    animation_data = getattr(rig_obj, "animation_data", None)
    action = getattr(animation_data, "action", None) if animation_data else None
    slot = getattr(animation_data, "action_slot", None) if animation_data else None
    changed = 0
    for fcurve in _m_animation.iter_action_fcurves(action, slot):
        if fcurve.data_path != _m_common.id_property_path(key):
            continue
        for point in fcurve.keyframe_points:
            point.co.y /= divisor
            point.handle_left.y /= divisor
            point.handle_right.y /= divisor
            changed += 1
        for point in getattr(fcurve, "sampled_points", ()):
            point.co.y /= divisor
            changed += 1
        fcurve.update()
    return changed

def runtime_parent_switch_exact_index(rig_obj, rule, parent_count):
    key = parent_switch_property_key(rule)
    value = parent_switch_normalized_value(
        rig_obj,
        key,
        parent_count,
    )
    for parent_index in range(max(0, int(parent_count))):
        anchor = parent_switch_value_for_index(parent_index, parent_count)
        if abs(value - anchor) <= 0.000001:
            return parent_index
    return -1

def runtime_stretch_value(rig_obj, rule):
    key = stretch_property_key(rule)
    if rig_obj is not None and key in rig_obj:
        return bool(rig_obj.get(key, False))
    return bool(getattr(rule, "stretch_ik", False))

def rig_has_generated_ik_fk_property(rig_obj, property_key):
    if not rig_obj or not property_key:
        return False
    return any(
        key.startswith("shot_rig_visibility_")
        and key.endswith("_blend")
        and rig_obj.get(key, "") == property_key
        for key in rig_obj.keys()
    )

def constraint_influence_is_driven(rig_obj, constraint):
    animation_data = rig_obj.animation_data
    if animation_data is None:
        return False
    try:
        data_path = constraint.path_from_id("influence")
        return animation_data.drivers.find(data_path) is not None
    except (AttributeError, TypeError, ValueError):
        return False

def apply_ik_fk_blend(context, rule):
    props = _m_common.get_props(context)
    rig_obj = _m_pairing.current_pose_rig(context, props)
    if not rig_obj or rig_obj.type != "ARMATURE":
        return

    property_key = ik_fk_property_key(rule)
    blend_value = _m_common.clamp_factor(rule.ik_fk_blend)
    if abs(float(rule.ik_fk_blend) - blend_value) > 0.000001:
        
        previous_dependency_state = _m_common.IS_UPDATING_RULE_DEPENDENCIES
        _m_common.IS_UPDATING_RULE_DEPENDENCIES = True
        try:
            rule.ik_fk_blend = blend_value
        finally:
            _m_common.IS_UPDATING_RULE_DEPENDENCIES = previous_dependency_state
    _m_common.set_factor_id_property(rig_obj, property_key, blend_value)
    for bone_name in rule_ik_chain_names(props.meta_object, rule, props.bone_rules):
        org_pose_bone = rig_obj.pose.bones.get(f"{_m_common.ORG_PREFIX}{bone_name}")
        if not org_pose_bone:
            continue
        fk_constraint = org_pose_bone.constraints.get("FK Copy Transforms")
        if fk_constraint:
            fk_constraint.influence = 1.0
        for ik_constraint in org_pose_bone.constraints:
            if not ik_constraint.name.startswith("IK Copy "):
                continue
            if not constraint_influence_is_driven(rig_obj, ik_constraint):
                ik_constraint.influence = blend_value
    ensure_runtime_visibility_bone_lists(
        rig_obj,
        props.meta_object,
        props.bone_rules,
    )
    update_ik_fk_collection_visibility(rig_obj)

def update_ik_fk_blend(self, context):
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES or _m_common.IS_UNDOING_SHOT_RIG or self.is_collection_block:
        return
    apply_ik_fk_blend(context, self)

def is_runtime_system_collection_name(collection_name):
    if not collection_name or collection_name.startswith("Hidden ("):
        return False
    prefix = collection_name.split("-", 1)[0].upper()
    return prefix in _m_common.KINEMATIC_BONE_TYPES

def generated_control_visibility_collections(data_bone):
    if data_bone is None:
        return ()
    stored_names = tuple(
        name
        for name in str(
            data_bone.get(_m_common.BONE_VISIBILITY_COLLECTIONS_KEY, "")
        ).splitlines()
        if name
    )
    if stored_names:
        return stored_names

    collection_names = tuple(sorted(
        collection.name
        for collection in data_bone.collections
        if (is_runtime_system_collection_name(collection.name)
            or (data_bone.name.startswith(_m_common.SIMPLE_CONTROL_PREFIXES)
                and collection.name.split("-", 1)[0].upper() in {"CTRL", "TGT"}))
    ))
    if collection_names:
        _m_common.set_id_property(
            data_bone,
            _m_common.BONE_VISIBILITY_COLLECTIONS_KEY,
            "\n".join(collection_names),
        )
    return collection_names

def bone_collection_contains(collection, data_bone):
    if collection is None or data_bone is None:
        return False
    try:
        return collection.bones.get(data_bone.name) is not None
    except AttributeError:
        return data_bone in collection.bones

def generated_control_bone_is_visible(data_bone):
    collection_names = generated_control_visibility_collections(data_bone)
    if not collection_names:
        return bool(data_bone and not data_bone.hide)
    armature_data = data_bone.id_data
    return any(
        bone_collection_contains(
            find_bone_collection(armature_data, collection_name),
            data_bone,
        )
        for collection_name in collection_names
    )

AUTO_CONTROL_COLLECTIONS_KEY = "shot_rig_last_auto_control_collections"
BUILT_CONTROL_COLLECTIONS_KEY = "shot_rig_built_control_collections"
KEEP_CONTROL_COLLECTIONS_KEY = "shot_rig_keep_control_collections"
MECHANISM_COLLECTION_SOURCE_KEY = "shot_rig_mechanism_collection_source"


def automatic_control_collection_family(names):
    return frozenset(item for name in names for item in (name, f"Hidden ({name})"))


def has_manual_control_collection_assignment(data_bone, family, members):
    # A full build can end in exactly the same collection as a deliberate
    # move (e.g. the hidden IK collection in default FK mode).
    if data_bone.get(KEEP_CONTROL_COLLECTIONS_KEY, False):
        return True
    automatic = "\n".join(sorted(family.intersection(members)))
    previous = data_bone.get(AUTO_CONTROL_COLLECTIONS_KEY)
    if previous is not None:
        return automatic != previous
    # A pre-update rig may already have a bone moved to a custom collection.
    # An empty legacy assignment, on the other hand, can still be repaired.
    return bool(members and not automatic)


def set_generated_control_bone_visible(data_bone, visible, show_hidden=False, *, internal_goal=False):
    if data_bone is None:
        return
    collection_names = generated_control_visibility_collections(data_bone)
    family = automatic_control_collection_family(collection_names)
    members = {item.name: item for item in data_bone.collections} if family else {}
    if not internal_goal and family and has_manual_control_collection_assignment(data_bone, family, members):
        return
    visible = not internal_goal and bool(visible) and not bool(
        data_bone.get("shot_rig_preserved_hide", False)
    )
    hidden = not visible
    try:
        if data_bone.hide != hidden:
            data_bone.hide = hidden
    except AttributeError:
        pass

    # Blender 5.2 limits Bone.hide to Edit Mode. For Pose Mode, move each
    # animator control between its generated system collection and a hidden
    # child collection. This keeps two rules that share e.g. FK-Arms fully
    # independent while the shared collection remains visible for either one.
    armature_data = data_bone.id_data
    for collection_name in collection_names:
        members = {item.name: item for item in data_bone.collections}
        hidden_name = f"Hidden ({collection_name})"
        if visible and collection_name in members and hidden_name not in members:
            continue
        if not visible and hidden_name in members and collection_name not in members:
            _m_collections.set_bone_collection_visible(members[hidden_name], show_hidden)
            continue
        collection = find_bone_collection(armature_data, collection_name)
        if collection is None:
            continue
        hidden_collection = ensure_bone_collection(
            armature_data,
            f"Hidden ({collection_name})",
            collection_name,
        )
        _m_collections.set_bone_collection_visible(hidden_collection, show_hidden)
        source = hidden_collection if visible else collection
        target = collection if visible else hidden_collection
        try:
            target.assign(data_bone)
            source.unassign(data_bone)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            continue
    if family:
        assigned = "\n".join(sorted(item.name for item in data_bone.collections if item.name in family))
        if data_bone.get(AUTO_CONTROL_COLLECTIONS_KEY) != assigned:
            _m_common.set_id_property(data_bone, AUTO_CONTROL_COLLECTIONS_KEY, assigned, overridable=False)

def target_fk_visibility(rig_obj):
    try:
        links = json.loads(rig_obj.get("shot_rig_visibility_target_fk", "{}"))
    except (TypeError, ValueError):
        return {}
    return links if isinstance(links, dict) else {}

def ensure_runtime_visibility_bone_lists(rig_obj, meta_obj, rules):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return False
    changed = False
    targets = target_fk_visibility(rig_obj)
    for rule in rules:
        if (
            not rule.enabled
            or rule.target
            or not (rule.fk or rule.ik or rule.spline_ik)
        ):
            continue
        property_key = ik_fk_property_key(rule)
        visibility_prefix = next(
            (
                str(key)[:-len("_blend")]
                for key in rig_obj.keys()
                if str(key).startswith("shot_rig_visibility_")
                and str(key).endswith("_blend")
                and str(rig_obj.get(key, "")) == property_key
            ),
            "",
        )
        if not visibility_prefix:
            continue
        chain = rule_ik_chain_names(meta_obj, rule, rules)
        if not chain:
            chain = [rule.bone_name]
        follow_chain = _m_posing.ik_follow_chain_names(meta_obj, rule, rules)
        control_count = max(
            2,
            int(rule.spline_control_count) + 2,
        )
        system_bones = {
            "fk": {
                _m_common.existing_control_bone_name(
                    rig_obj,
                    _m_common.FK_PREFIX,
                    bone_name,
                )
                for bone_name in (*chain, *follow_chain)
            } if rule.fk else set(),
            "ik": {
                _m_common.ik_parent_bone_name(chain[0]),
                _m_common.ik_target_bone_name(chain[-1]),
                getattr(_m_posing.ik_pole_for_target(rig_obj, chain[-1]), "name", ""),
                *(
                    f"{_m_common.IK_PREFIX}{bone_name}"
                    for bone_name in (*chain, *follow_chain)
                ),
            } if rule.ik else set(),
            "spl": {
                *(
                    _m_common.spline_control_bone_name(
                        chain[0],
                        control_index,
                        control_count,
                    )
                    for control_index in range(control_count)
                ),
                *(
                    f"{_m_common.SPL_PREFIX}{bone_name}"
                    for bone_name in follow_chain
                ),
            } if rule.spline_ik else set(),
        }
        system_bones["fk"].update(name for name, consumers in targets.items() if property_key in consumers)
        for system_name, bone_names in system_bones.items():
            config_key = f"{visibility_prefix}_{system_name}_bones"
            existing_names = sorted(
                name for name in bone_names
                if name in rig_obj.data.bones
            )
            expected_value = "\n".join(existing_names)
            if (
                str(rig_obj.get(config_key, "")) != expected_value
                and _m_common.set_id_property(
                    rig_obj,
                    config_key,
                    expected_value,
                )
            ):
                changed = True
    if changed:
        _m_common.IK_FK_VISIBILITY_CACHE.pop(rig_obj.as_pointer(), None)
    return changed

def migrate_runtime_visibility_layout(rig_obj, meta_obj, rules):
    """Repair an older paired rig once, when its source rules are loaded."""
    if (not rig_obj or rig_obj.type != "ARMATURE" or not _m_common.id_data_is_editable(rig_obj)
            or not meta_obj or not rules
            or rig_obj.get(_m_common.VISIBILITY_LAYOUT_VERSION_KEY, 0) == _m_common.VISIBILITY_LAYOUT_VERSION):
        return False
    if not any(key.startswith("shot_rig_visibility_") and key.endswith("_blend") for key in rig_obj.keys()):
        return False
    changed = ensure_runtime_visibility_bone_lists(rig_obj, meta_obj, rules)
    _m_common.set_id_property(rig_obj, _m_common.VISIBILITY_LAYOUT_VERSION_KEY, _m_common.VISIBILITY_LAYOUT_VERSION)
    return changed

def update_ik_fk_collection_visibility(rig_obj):
    if not rig_obj or rig_obj.type != "ARMATURE":
        return

    from . import posing, snap_mapping
    cache_key = rig_obj.as_pointer()
    cached = _m_common.IK_FK_VISIBILITY_CACHE.get(cache_key)
    visibility_signature = tuple(sorted(
        (
            str(key),
            str(rig_obj.get(key, "")),
        )
        for key in rig_obj.keys()
        if str(key).startswith("shot_rig_visibility_") or key == snap_mapping.STATE_KEY
    ))
    if (
        cached is None
        or cached.get("signature") != visibility_signature
    ):
        configuration = []
        for key in rig_obj.keys():
            if not key.startswith("shot_rig_visibility_") or not key.endswith("_blend"):
                continue
            identity = key[
                len("shot_rig_visibility_"):
                -len("_blend")
            ]
            blend_key = rig_obj.get(key, "")
            if not blend_key:
                continue
            configuration.append(
                (
                    blend_key,
                    tuple(
                        name
                        for name in str(
                            rig_obj.get(
                                f"shot_rig_visibility_{identity}_fk",
                                "",
                            )
                        ).splitlines()
                        if name
                    ),
                    tuple(
                        name
                        for name in str(
                            rig_obj.get(
                                f"shot_rig_visibility_{identity}_ik",
                                "",
                            )
                        ).splitlines()
                        if name
                    ),
                    tuple(
                        name
                        for name in str(
                            rig_obj.get(
                                f"shot_rig_visibility_{identity}_spl",
                                "",
                            )
                        ).splitlines()
                        if name
                    ),
                    tuple(
                        name
                        for name in str(
                            rig_obj.get(
                                f"shot_rig_visibility_{identity}_fk_bones",
                                "",
                            )
                        ).splitlines()
                        if name
                    ),
                    tuple(
                        name
                        for name in str(
                            rig_obj.get(
                                f"shot_rig_visibility_{identity}_ik_bones",
                                "",
                            )
                        ).splitlines()
                        if name
                    ),
                    tuple(
                        name
                        for name in str(
                            rig_obj.get(
                                f"shot_rig_visibility_{identity}_spl_bones",
                                "",
                            )
                        ).splitlines()
                        if name
                    ),
                )
            )
        plan = snap_mapping.state(rig_obj).get("plan", {})
        parents = snap_mapping.parents(plan)
        # An explicitly assigned CTRL can have locks or constraints. Only
        # resolve through a mechanism when it has a dedicated snap control.
        owners = {}
        shared = {link["control"] for item in plan.values() for link in snap_mapping.links(item)}
        for goal, parent in parents.items():
            target = rig_obj.pose.bones.get(goal)
            if not target or not target.parent or target.parent.name != parent:
                continue
            owner = (target.parent if parent.startswith(_m_common.SIMPLE_CONTROL_PREFIXES)
                     else posing.ik_snap_control(rig_obj, target))
            controls = {link["source"] for link in snap_mapping.links(plan[goal]) if link.get("source")}
            if owner and owner.name.startswith(_m_common.SIMPLE_CONTROL_PREFIXES):
                controls.add(owner.name)
            owners[goal] = controls - shared
        cached = {
            "configuration": tuple(configuration),
            "goal_parents": parents,
            "goal_owners": owners,
            "values": None,
            "signature": visibility_signature,
            "expected_collections": None,
            "expected_bones": None,
        }
        _m_common.IK_FK_VISIBILITY_CACHE[cache_key] = cached

    configuration = cached["configuration"]
    show_controls = bool(rig_obj.get(_m_common.BONE_TYPE_VISIBILITY_KEY + "CONTROLS", True))
    values = tuple(
        _m_common.clamp_factor(rig_obj.get(blend_key, 0.0))
        for (
            blend_key,
            _fk_names,
            _ik_names,
            _spl_names,
            _fk_bones,
            _ik_bones,
            _spl_bones,
        ) in configuration
    )
    if cached["values"] == values and cached.get("show_controls") == show_controls:
        expected_collections = cached.get("expected_collections")
        expected_bones = cached.get("expected_bones")
        visibility_matches = (
            expected_collections is not None
            and expected_bones is not None
        )
        if visibility_matches:
            for collection_name, expected_visible in expected_collections.items():
                collection = find_bone_collection(
                    rig_obj.data,
                    collection_name,
                )
                actual_visible = None if collection is None else _m_collections.bone_collection_is_visible(collection)
                if actual_visible != expected_visible:
                    visibility_matches = False
                    break
        if visibility_matches:
            for bone_name, expected_visible in expected_bones.items():
                data_bone = rig_obj.data.bones.get(bone_name)
                if (
                    data_bone is None
                    or generated_control_bone_is_visible(data_bone)
                    != expected_visible
                ):
                    visibility_matches = False
                    break
        if visibility_matches:
            return
    cached["values"] = values
    cached["show_controls"] = show_controls

    def exact(value, target):
        return abs(value - target) <= 0.0001

    def visibility_states(blend, has_fk, has_ik, has_spl):
        if has_fk and has_ik and has_spl:
            if exact(blend, 0.0):
                return True, False, False
            if exact(blend, 0.5):
                return False, True, False
            if exact(blend, 1.0):
                return False, False, True
            return True, True, True
        if has_fk and has_ik:
            if exact(blend, 0.0):
                return True, False, False
            if exact(blend, 1.0):
                return False, True, False
            return True, True, False
        if has_fk and has_spl:
            if exact(blend, 0.0):
                return True, False, False
            if exact(blend, 1.0):
                return False, False, True
            return True, False, True
        if has_ik and has_spl:
            if exact(blend, 0.0):
                return False, True, False
            if exact(blend, 1.0):
                return False, False, True
            return False, True, True
        return has_fk, has_ik, has_spl

    requirements = {}
    bone_requirements = {}
    for (
        blend_key,
        fk_names,
        ik_names,
        spl_names,
        fk_bones,
        ik_bones,
        spl_bones,
    ), blend in zip(configuration, values):
        fk_visible, ik_visible, spl_visible = visibility_states(
            blend,
            bool(fk_names),
            bool(ik_names),
            bool(spl_names),
        )
        for collection_name in fk_names:
            requirements.setdefault(collection_name, []).append(fk_visible)
        for collection_name in ik_names:
            requirements.setdefault(collection_name, []).append(ik_visible)
        for collection_name in spl_names:
            requirements.setdefault(collection_name, []).append(spl_visible)
        for bone_name in fk_bones:
            bone_requirements.setdefault(bone_name, []).append(fk_visible)
        for bone_name in ik_bones:
            bone_requirements.setdefault(bone_name, []).append(ik_visible)
        for bone_name in spl_bones:
            bone_requirements.setdefault(bone_name, []).append(spl_visible)

    expected_collections = {}
    for collection_name, visible_states in requirements.items():
        visible = show_controls and any(visible_states)
        collection = find_bone_collection(rig_obj.data, collection_name)
        # Old runtime settings can reference collections no longer present.
        # Stable absence is not a visibility mismatch; a recreated collection is.
        expected_collections[collection_name] = None if collection is None else visible
        _m_collections.set_bone_collection_visible(collection, visible)
    cached["expected_collections"] = expected_collections
    if rig_obj.mode == "EDIT":
        # Edit-mode buttons only change collection visibility. Membership
        # reconciliation uses Bone RNA and resumes when Edit Mode ends.
        cached["expected_bones"] = None
        return
    show_hidden = bool(rig_obj.get(_m_common.BONE_TYPE_VISIBILITY_KEY + "HIDDEN", False))
    # A mapped goal still drives the solver. Keep it in its own IK family's
    # Hidden child even at full IK, including single-system blocks.
    parents = cached["goal_parents"]
    for goal in parents:
        states = bone_requirements.setdefault(goal, [True])
        for owner in cached["goal_owners"].get(goal, ()):
            bone_requirements.setdefault(owner, []).extend(states)
    for bone_name, visible_states in bone_requirements.items():
        bone = rig_obj.data.bones.get(bone_name)
        set_generated_control_bone_visible(
            bone,
            any(visible_states),
            show_hidden,
            internal_goal=bool(bone and bone_name in parents and bone.parent
                               and bone.parent.name == parents[bone_name]),
        )
    cached["expected_bones"] = {
        bone_name: generated_control_bone_is_visible(bone)
        for bone_name in bone_requirements
        if (bone := rig_obj.data.bones.get(bone_name)) is not None
    }

def update_parent_switch_constraints(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE" or not rig_obj.pose:
        return 0
    changed = 0
    for config_key in tuple(rig_obj.keys()):
        if not str(config_key).startswith(
            "shot_rig_runtime_parent_config_"
        ):
            continue
        try:
            config = json.loads(str(rig_obj.get(config_key, "")))
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        property_key = str(config.get("property", ""))
        pose_bone = rig_obj.pose.bones.get(str(config.get("bone", "")))
        constraint_name = str(config.get("constraint", ""))
        constraint = (
            pose_bone.constraints.get(constraint_name)
            if pose_bone and constraint_name
            else None
        )
        if (
            not property_key
            or property_key not in rig_obj
            or pose_bone is None
            or constraint is None
            or constraint.type != "ARMATURE"
        ):
            continue
        parent_count = len(constraint.targets)
        normalized_value = parent_switch_normalized_value(
            rig_obj,
            property_key,
            parent_count,
        )
        weights = parent_switch_weights(normalized_value, parent_count)
        for parent_index, target in enumerate(constraint.targets):
            weight = weights[parent_index]
            if abs(target.weight - weight) > 0.000001:
                try:
                    target.weight = weight
                    changed += 1
                except (AttributeError, RuntimeError, TypeError):
                    # Linked RIG data can be read-only. Generated weight
                    # drivers still evaluate the overridden slider value.
                    pass
    return changed

def update_all_ik_fk_collection_visibility():
    seen_rigs = set()
    for scene in bpy.data.scenes:
        props = getattr(scene, "shot_rig_props", None)
        rig_obj = props.rig_object if props else None
        if (
            not rig_obj
            or rig_obj.type != "ARMATURE"
            or rig_obj.as_pointer() in seen_rigs
        ):
            continue
        seen_rigs.add(rig_obj.as_pointer())
        # The generated binding lists are static; only the blend values
        # animate. Never reconstruct chains from META while changing frames.
        update_ik_fk_collection_visibility(rig_obj)
        update_parent_switch_constraints(rig_obj)
    for rig_obj in bpy.data.objects:
        if (
            rig_obj.type != "ARMATURE"
            or rig_obj.as_pointer() in seen_rigs
            or not any(
                str(key).startswith("shot_rig_parent_")
                for key in rig_obj.keys()
            )
        ):
            continue
        seen_rigs.add(rig_obj.as_pointer())
        update_parent_switch_constraints(rig_obj)

@persistent
def shot_rig_visibility_timer():
    # Animated values are handled by the frame-change handler. The timer is
    # only needed to make direct UI edits responsive, so avoid scanning every
    # generated rig while Blender is in an unrelated mode (or processing
    # Undo). Besides reducing idle work, this also keeps RNA writes away from
    # Blender's undo restoration window.
    if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return _m_common.IK_FK_VISIBILITY_INTERVAL
    context = bpy.context
    active = _m_pairing.get_context_armature(context)
    if (
        context.mode in {"OBJECT", "POSE"}
        and active is not None
        and active.type == "ARMATURE"
        and (
            _m_storage.rig_has_runtime_rules(active)
            or any(
                str(key).startswith("shot_rig_parent_")
                for key in active.keys()
            )
        )
    ):
        update_ik_fk_collection_visibility(active)
        update_parent_switch_constraints(active)
    return _m_common.IK_FK_VISIBILITY_INTERVAL

@persistent
def shot_rig_frame_visibility_update(_scene, _depsgraph=None):
    if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return
    update_all_ik_fk_collection_visibility()

def meta_bone_is_connected_to_parent(
    meta_obj,
    bone_name,
    connector_parents=None,
):
    if not meta_obj or meta_obj.type != "ARMATURE":
        return False
    bone = meta_obj.data.bones.get(bone_name)
    if not bone:
        return False
    connector_parent_name = (
        connector_parents.get(bone_name)
        if connector_parents
        else None
    )
    if connector_parent_name:
        return True
    parent = bone.parent
    if parent is None:
        return False
    return (
        bone.head_local - parent.tail_local
    ).length <= 10 ** (-_m_common.POINT_KEY_PRECISION)

def apply_ik_stretch(context, rule, props=None):
    props = props or _m_common.get_props(context)
    rig_obj = props.rig_object
    if not rig_obj or rig_obj.type != "ARMATURE":
        return False
    if not _m_common.id_data_is_editable(rig_obj):
        return False
    if (
        context.scene != props.id_data
        or context.mode != "POSE"
        or _m_pairing.get_context_armature(context) != rig_obj
    ):
        return False

    chain_names = rule_ik_chain_names(
        props.meta_object,
        rule,
        props.bone_rules,
    )
    if not chain_names:
        return True

    stretch_enabled = bool(getattr(rule, "stretch_ik", False))
    property_key = stretch_property_key(rule)
    if not _m_common.set_id_property(rig_obj, property_key, stretch_enabled):
        return False
    rig_obj.update_tag()
    stretch_value = 0.05 if stretch_enabled else 0.0
    ik_share = 1.0
    if rule_uses_system_switch_property(rule):
        blend = _m_posing.runtime_ik_fk_value(rig_obj, rule)
        ik_share = (1.0 - abs(2.0 * blend - 1.0) if rule.fk and rule.spline_ik
                    else blend if rule.fk else 1.0 - blend)
    follow_names = _m_posing.stretch_follow_chain_names(
        props.meta_object,
        rule,
        props.bone_rules,
    )
    controlled_names = []
    for bone_name in list(chain_names) + list(follow_names):
        if bone_name not in controlled_names:
            controlled_names.append(bone_name)
    for bone_name in controlled_names:
        ik_pose_bone = rig_obj.pose.bones.get(f"{_m_common.IK_PREFIX}{bone_name}")
        if ik_pose_bone:
            driver_fcurve = None
            if rig_obj.animation_data is not None:
                driver_fcurve = rig_obj.animation_data.drivers.find(
                    ik_pose_bone.path_from_id("ik_stretch")
                )
            if driver_fcurve is None:
                ik_pose_bone.ik_stretch = stretch_value
        org_pose_bone = rig_obj.pose.bones.get(f"{_m_common.ORG_PREFIX}{bone_name}")
        if org_pose_bone:
            copy_scale = org_pose_bone.constraints.get("Root Copy Scale")
            if copy_scale:
                driver_fcurve = None
                if rig_obj.animation_data is not None:
                    driver_fcurve = rig_obj.animation_data.drivers.find(
                        copy_scale.path_from_id("influence")
                    )
                if driver_fcurve is None:
                    copy_scale.mute = False
                    copy_scale.influence = float(stretch_enabled and ik_share > 0.0)
            connection = org_pose_bone.constraints.get(
                "No Stretch Connection"
            )
            if connection:
                driver_fcurve = None
                if rig_obj.animation_data is not None:
                    driver_fcurve = rig_obj.animation_data.drivers.find(
                        connection.path_from_id("influence")
                    )
                if driver_fcurve is None:
                    connection.influence = (
                        0.0 if stretch_enabled else ik_share
                    )

    if rig_obj.mode == "POSE":
        if _m_posing.auto_keying_enabled(context):
            _m_posing.keyframe_rig_system_property(rig_obj, property_key)
        _m_common.set_status(
            context,
            (
                f"Stretch {'enabled' if stretch_enabled else 'disabled'}: "
                f"IK Stretch set to {stretch_value:.2f}."
            ),
        )
    return True

def process_pending_stretch_updates():
    if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
        return 0.2
    pending = tuple(_m_common.PENDING_STRETCH_UPDATES.items())
    _m_common.PENDING_STRETCH_UPDATES.clear()
    deferred = False

    for pending_key, stretch_value in pending:
        scene_name, rule_identity = pending_key
        scene = bpy.data.scenes.get(scene_name)
        props = getattr(scene, "shot_rig_props", None) if scene else None
        if not props:
            continue
        rule = next(
            (
                candidate
                for candidate in props.bone_rules
                if (candidate.bone_uid or candidate.bone_name)
                == rule_identity
            ),
            None,
        )
        if rule is None:
            continue
        try:
            if not apply_ik_stretch(bpy.context, rule, props):
                _m_common.PENDING_STRETCH_UPDATES[pending_key] = stretch_value
                deferred = True
        except (AttributeError, RuntimeError, TypeError, ValueError) as error:
            props.status_message = _m_common.format_actionable_status(
                f"Stretch could not be changed: {error}",
                True,
            )
            props.status_is_error = True
            props.status_severity = "ERROR"
    return 0.5 if deferred else None

def update_ik_stretch(self, context):
    if _m_common.IS_UPDATING_RULE_DEPENDENCIES or _m_common.IS_UNDOING_SHOT_RIG:
        return
    scene = context.scene if context and context.scene else bpy.context.scene
    if scene is None:
        return
    rule_identity = self.bone_uid or self.bone_name
    if not rule_identity:
        return
    _m_common.PENDING_STRETCH_UPDATES[(scene.name, rule_identity)] = bool(self.stretch_ik)
    if not bpy.app.timers.is_registered(process_pending_stretch_updates):
        bpy.app.timers.register(
            process_pending_stretch_updates,
            first_interval=0.15,
        )

def pair_is_ready(props):
    meta_obj = props.meta_object
    rig_obj = props.rig_object
    if (
        meta_obj is None
        or rig_obj is None
        or meta_obj.type != "ARMATURE"
        or rig_obj.type != "ARMATURE"
        or not _m_pairing.object_is_scene_linked(meta_obj, props.id_data)
        or not _m_pairing.object_is_scene_linked(rig_obj, props.id_data)
    ):
        return False
    linked_meta, linked_rig = _m_pairing.rig_pair_for_object(
        meta_obj,
        repair=False,
    )
    return linked_meta == meta_obj and linked_rig == rig_obj

def select_active(context, obj):
    _m_pairing.ensure_object_visible(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    context.view_layer.objects.active = obj

def switch_to_object_mode(context):
    if (
        context.mode != "OBJECT"
        and context.object is not None
        and bpy.ops.object.mode_set.poll()
    ):
        bpy.ops.object.mode_set(mode="OBJECT")

def activate_object(context, obj):
    switch_to_object_mode(context)
    select_active(context, obj)

def return_to_meta_after_error(context, meta_obj, rig_obj, message):
    try:
        active = context.view_layer.objects.active
        if active and context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
    except RuntimeError:
        pass

    if meta_obj:
        try:
            select_active(context, meta_obj)
            if bpy.ops.object.mode_set.poll():
                bpy.ops.object.mode_set(mode="EDIT")
        except RuntimeError:
            pass

    props = _m_common.get_props(context)
    _m_common.set_status(
        context,
        (
            f"ERROR: Rig generation failed.\n"
            f"Description: {message}\n"
            "Solution: Check renamed or missing META bones and the Bone Blocks linked to them, then run Generate RIG again."
        ),
        True,
    )
    props.messages_collapsed = False

def link_object_like_source(source_obj, new_obj):
    collections = source_obj.users_collection
    if collections:
        for collection in collections:
            collection.objects.link(new_obj)
    else:
        bpy.context.collection.objects.link(new_obj)

def remove_generated_spline_curves(rig_obj):
    for obj in tuple(bpy.data.objects):
        if obj.get("shot_rig_spline_rig") != rig_obj.name:
            continue
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data and data.users == 0:
            bpy.data.curves.remove(data)

def make_spline_curve_object(
    context,
    rig_obj,
    root_source_name,
    points,
    control_names,
    hook_indices=None,
    bezier_handles=None,
):
    curve_data = bpy.data.curves.new(
        _m_common.spline_curve_object_name(rig_obj.name, root_source_name),
        "CURVE",
    )
    curve_data.dimensions = "3D"
    curve_data.resolution_u = 12
    spline = curve_data.splines.new("BEZIER")
    spline.bezier_points.add(max(0, len(points) - 1))
    for index, (point, curve_point) in enumerate(
        zip(points, spline.bezier_points)
    ):
        curve_point.co = point
        curve_point.handle_left_type = "FREE"
        curve_point.handle_right_type = "FREE"
        if bezier_handles and index < len(bezier_handles):
            left, right = bezier_handles[index]
            curve_point.handle_left = left
            curve_point.handle_right = right
        else:
            curve_point.handle_left_type = "AUTO"
            curve_point.handle_right_type = "AUTO"

    curve_obj = bpy.data.objects.new(curve_data.name, curve_data)
    curve_obj.matrix_world = rig_obj.matrix_world.copy()
    link_object_like_source(rig_obj, curve_obj)
    _m_common.set_id_property(curve_obj, "shot_rig_spline_rig", rig_obj.name)
    _m_common.set_id_property(curve_obj, "shot_rig_spline_root", root_source_name)
    curve_obj.hide_select = True
    curve_obj.hide_viewport = True
    curve_obj.hide_render = True

    hook_indices = list(hook_indices or range(len(control_names)))
    for index, control_name in enumerate(control_names):
        modifier = curve_obj.modifiers.new(
            f"Hook {control_name}",
            "HOOK",
        )
        modifier.object = rig_obj
        modifier.subtarget = control_name
        try:
            point_index = hook_indices[index]
            modifier.vertex_indices_set([
                point_index * 3,
                point_index * 3 + 1,
                point_index * 3 + 2,
            ])
        except (RuntimeError, TypeError, ValueError):
            pass
    return curve_obj

def find_bone_collection(armature_data, name):
    collections = getattr(
        armature_data,
        "collections_all",
        armature_data.collections,
    )
    if hasattr(collections, "get"):
        return collections.get(name)
    for collection in collections:
        if collection.name == name:
            return collection
    return None

def ensure_bone_collection(armature_data, name, parent_name="", cache=None):
    collection = cache.get(name) if cache is not None else None
    if collection is None:
        collection = find_bone_collection(armature_data, name)
    parent = None
    if parent_name:
        parent = ensure_bone_collection(
            armature_data,
            parent_name,
            cache=cache,
        )
    if collection is None:
        if parent is not None:
            try:
                collection = armature_data.collections.new(name, parent=parent)
            except TypeError:
                collection = armature_data.collections.new(name)
        else:
            collection = armature_data.collections.new(name)
    if parent is not None and collection.parent != parent:
        ancestor = collection.parent
        while ancestor is not None and ancestor != parent:
            ancestor = ancestor.parent
        if ancestor is None:
            collection.parent = parent

    if cache is not None:
        cache[name] = collection
    return collection

def bone_collection_name(prefix, group_name="", parent_group_name=None):
    group_name = group_name.strip()
    parent_name = (
        group_name
        if parent_group_name is None
        else str(parent_group_name or "").strip()
    )
    if group_name:
        return f"{prefix}-{group_name}", parent_name
    return prefix, parent_name

def assign_bone_to_collection(armature_data, bone_name, collection_name, parent_name="", cache=None):
    if not bone_name:
        return

    bone = armature_data.bones.get(bone_name)
    if bone is None:
        return

    collection = ensure_bone_collection(armature_data, collection_name, parent_name, cache=cache)
    collection.assign(bone)

def assign_bone_to_prefixed_collection(
    armature_data,
    bone_name,
    prefix,
    group_name="",
    cache=None,
    parent_group_name=None,
):
    group_parent_name = str(parent_group_name or "").strip()
    if group_parent_name and group_name and group_name != group_parent_name:
        ensure_bone_collection(
            armature_data,
            group_name,
            group_parent_name,
            cache=cache,
        )
        parent_group_name = group_name
    collection_name, parent_name = bone_collection_name(
        prefix,
        group_name,
        parent_group_name,
    )
    assign_bone_to_collection(armature_data, bone_name, collection_name, parent_name, cache=cache)

def assign_bone_to_hidden_prefixed_collection(
    armature_data,
    bone_name,
    prefix,
    group_name="",
    cache=None,
    parent_group_name=None,
):
    group_parent_name = str(parent_group_name or "").strip()
    if group_parent_name and group_name and group_name != group_parent_name:
        ensure_bone_collection(
            armature_data,
            group_name,
            group_parent_name,
            cache=cache,
        )
        parent_group_name = group_name
    parent_collection_name, parent_name = bone_collection_name(
        prefix,
        group_name,
        parent_group_name,
    )
    ensure_bone_collection(
        armature_data,
        parent_collection_name,
        parent_name,
        cache=cache,
    )
    hidden_name = f"Hidden ({parent_collection_name})"
    assign_bone_to_collection(
        armature_data,
        bone_name,
        hidden_name,
        parent_collection_name,
        cache=cache,
    )


# Runtime dependencies are imported after definitions to break import cycles.
from . import animation as _m_animation
from . import collections as _m_collections
from . import common as _m_common
from . import mechanics as _m_mechanics
from . import pairing as _m_pairing
from . import posing as _m_posing
from . import rig_model as _m_rig_model
from . import storage as _m_storage

from .common import bl_info
