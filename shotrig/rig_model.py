# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig rig model."""

import bpy
from mathutils import Vector

def needs_switch_parent_target(spec, spec_by_source):
    if spec.get("remove_parent"):
        return False
    if spec.get("use_ik"):
        return False
    parent_spec = spec_by_source.get(spec.get("parent"))
    if not parent_spec or not parent_spec.get("switch_direction"):
        return False
    if (
        spec.get("switch_direction")
        and spec.get("rule_uid")
        and spec.get("rule_uid") == parent_spec.get("rule_uid")
    ):
        # Both bones belong to the same inherited reversed chain. Its FK/ORG
        # parenting is rebuilt in reverse order and needs no point proxy.
        return False
    return (
        spec["head"] - parent_spec["tail"]
    ).length <= 10 ** (-_m_common.POINT_KEY_PRECISION)

def needs_switch_fk_proxy(spec):
    return bool(
        not spec.get("remove_parent")
        and spec.get("is_direct_rule")
        and spec.get("switch_direction")
        and spec.get("use_fk")
    )

def generated_root_spec(spec, spec_by_source):
    current = spec
    visited = set()
    while current and current.get("source_name") not in visited:
        visited.add(current.get("source_name"))
        parent = spec_by_source.get(current.get("parent"))
        if parent is None:
            return current
        current = parent
    return spec

def shared_endpoint_sources(specs):
    by_point = {}
    for spec in specs:
        for endpoint in ("head", "tail"):
            by_point.setdefault(point_key(spec[endpoint]), set()).add(spec["source_name"])
    return {name for names in by_point.values() if len(names) > 1 for name in names}


def required_base_parent_sources(specs, spec_by_source, pole_sources, joint_sources):
    # Contact within an ordinary chain doesn't justify another controller at
    # its root. Only contact with another root does. IK and reversed FK (below)
    # can also use an actual joint inside their own branch.
    required = shared_endpoint_sources(
        spec for spec in specs
        if spec.get("parent") not in spec_by_source and not spec.get("remove_parent")
    )
    for source_name in pole_sources:
        pole_spec = spec_by_source.get(source_name)
        if pole_spec is None:
            continue
        root_spec = generated_root_spec(pole_spec, spec_by_source)
        if root_spec["source_name"] in joint_sources and not root_spec.get("remove_parent"):
            required.add(root_spec["source_name"])
    return required


def base_parent_control_name(source_name):
    return _m_common.generated_bone_name(_m_common.CTRL_PREFIX, source_name, "_Parent")


def shared_root_owners(specs):
    """Share only real META roots at the same head, never a head/tail contact."""
    groups = {}
    for spec in specs:
        if not spec.get("parent") and not spec.get("remove_parent"):
            groups.setdefault(point_key(spec["head"]), []).append(spec)
    owners = {}
    for group in groups.values():
        if len(group) < 2:
            continue
        # A hidden branch must not take the whole joint into Hidden.
        # Prefer a central control when adding visible mirrored branches.
        owner = min(group, key=lambda s: (
            bool(s.get("hide_controls")),
            bool(_m_common.bone_name_side(s["source_name"])),
            bool(s.get("switch_direction")),
            s["source_name"],
        ))
        for spec in group:
            owners[spec["source_name"]] = owner["source_name"]
    return owners


def preview_base_parent_specs(meta_obj, rules, rule_map):
    """Read the geometry and settings needed for the base-parent plan without entering Edit Mode."""
    direct_names = {_m_shapes.resolved_rule_bone_name(meta_obj, rule) for rule in rules if rule.enabled}
    specs = {}
    for name, rule in rule_map.items():
        bone = _m_shapes.find_bone_by_name(meta_obj, name)
        if bone is None:
            continue
        direct = name in direct_names
        specs[name] = {
            "source_name": name, "parent": bone.parent.name if bone.parent else None,
            "head": bone.head if meta_obj.mode == "EDIT" else bone.head_local,
            "tail": bone.tail if meta_obj.mode == "EDIT" else bone.tail_local,
            "use_ik": bool(rule.ik and not rule.target), "use_fk": bool(rule.fk and not rule.target),
            "switch_direction": bool(rule.switch_direction), "is_direct_rule": direct,
            "hide_controls": rule_hides_generated_features(meta_obj, rule, name),
            "remove_parent": direct and rule.relations and rule.remove_parent,
            "rule_uid": rule.bone_uid,
        }
    return specs


def planned_base_parent_controls(spec_by_source):
    specs = spec_by_source.values()
    joint_sources = shared_endpoint_sources(specs)
    required = required_base_parent_sources(
        specs, spec_by_source, (name for name, spec in spec_by_source.items() if spec["use_ik"]), joint_sources,
    )
    for name, spec in spec_by_source.items():
        if needs_switch_parent_target(spec, spec_by_source):
            required.add(spec["parent"])
        if name in joint_sources and needs_switch_fk_proxy(spec):
            required.add(name)
    owners = shared_root_owners(specs)
    return {base_parent_control_name(owners.get(name, name)) for name in required}

def reverse_edit_bone_direction(edit_bone):
    head = edit_bone.head.copy()
    edit_bone.head = edit_bone.tail
    edit_bone.tail = head

def set_bbone_display_size(edit_bone, size):
    edit_bone.bbone_x = size
    edit_bone.bbone_z = size

def make_point_bone(edit_bones, name, point, source, length_scale=0.15, rotate_for_tweak=False):
    direction = source["tail"] - source["head"]
    if direction.length == 0.0:
        direction = Vector((0.0, 0.1, 0.0))

    bone_length = max(direction.length * length_scale, 0.01)
    if rotate_for_tweak:
        direction = Vector((0.0, 1.0, 0.0))

    bone = edit_bones.new(name)
    bone.head = point
    bone.tail = point + direction.normalized() * bone_length
    bone.roll = 0.0 if rotate_for_tweak else source["roll"]
    bone.use_deform = False
    return bone

def root_bone_length(source_obj=None):
    if source_obj and source_obj.type == "ARMATURE":
        source_lengths = [
            bone.length
            for bone in source_obj.data.bones
            if bone.name != _m_common.ROOT_BONE_NAME and bone.length > 0.000001
        ]
        if source_lengths:
            return max(source_lengths) * _m_common.ROOT_BONE_LENGTH_FACTOR
    return _m_common.ROOT_BONE_LENGTH_FALLBACK

def make_root_bone(edit_bones, source_obj=None):
    bone = edit_bones.new(_m_common.ROOT_BONE_NAME)
    bone.head = Vector((0.0, 0.0, 0.0))
    bone.tail = Vector((0.0, root_bone_length(source_obj), 0.0))
    bone.roll = 0.0
    bone.use_deform = False
    set_bbone_display_size(bone, _m_common.BBONE_SIZE_ROOT)
    return bone

def generated_control_head_point(spec):
    if spec.get("switch_direction"):
        return spec["tail"]
    return spec["head"]

def resize_root_shape(rig_obj, source_obj):
    """Size the widget from the rest footprint, without editing Root or its children."""
    root = rig_obj.pose.bones.get(_m_common.ROOT_BONE_NAME)
    if not (root and root.custom_shape and root.custom_shape.name == "WGT-Root"
            and source_obj and source_obj.type == "ARMATURE"):
        return
    points = [p for bone in source_obj.data.bones if bone.name != _m_common.ROOT_BONE_NAME
              for p in (bone.head_local, bone.tail_local)]
    if not points:
        return
    width, depth, height = (max(axis) - min(axis) for axis in zip(*points))
    # A vertical chain has no footprint. Give it a small, scale-independent
    # reference width instead of using the length of its longest segment.
    size = max(width, depth, height / 6.) * _m_common.ROOT_BONE_LENGTH_FACTOR
    unit = root.bone.length if root.use_custom_shape_bone_size else 1.
    # Blender draws the widget's local geometry, not a unit-width outline.
    shape = root.custom_shape
    if shape.type != "MESH" or not shape.data.vertices:
        return
    span = max(max(axis) - min(axis) for axis in zip(*(v.co.xy for v in shape.data.vertices)))
    if size > 1e-6 and unit > 1e-6 and span > 1e-6:
        root.custom_shape_scale_xyz = (size / (unit * span),) * 3


def apply_root_shape(rig_obj, source_obj=None):
    root_pose_bone = rig_obj.pose.bones.get(_m_common.ROOT_BONE_NAME)
    root_shape = bpy.data.objects.get("WGT-Root")
    if root_pose_bone:
        root_pose_bone.custom_shape = root_shape
        root_pose_bone.custom_shape_wire_width = _m_common.DEFAULT_CUSTOM_SHAPE_WIRE_WIDTH
        root_pose_bone.color.palette = "THEME09"
        root_pose_bone.custom_shape_scale_xyz = (1.0, 1.0, 1.0)
        resize_root_shape(rig_obj, source_obj)

def initialize_root_rig(context, rig_obj, source_obj=None):
    _m_visibility.activate_object(context, rig_obj)
    bpy.ops.object.mode_set(mode="EDIT")
    make_root_bone(rig_obj.data.edit_bones, source_obj)
    bpy.ops.object.mode_set(mode="OBJECT")

    collection_cache = {}
    _m_visibility.assign_bone_to_collection(
        rig_obj.data,
        _m_common.ROOT_BONE_NAME,
        "ROOT",
        cache=collection_cache,
    )
    _m_collections.initialize_rig_collection_visibility(rig_obj)

    apply_root_shape(rig_obj, source_obj)

def point_key(point):
    return tuple(round(value, _m_common.POINT_KEY_PRECISION) for value in point)

def connector_child_map(meta_obj, rules):
    if not meta_obj or meta_obj.type != "ARMATURE":
        return {}

    result = {}
    for rule in rules:
        if not rule.enabled or not rule.ik:
            continue
        for bone_name in _m_posing.ik_follow_chain_names(meta_obj, rule, rules):
            bone = meta_obj.data.bones.get(bone_name)
            if bone is None or bone.parent is None:
                continue
            if (
                bone.head_local - bone.parent.tail_local
            ).length <= 10 ** (-_m_common.POINT_KEY_PRECISION):
                continue
            result[bone.name] = bone.parent.name
    return result

def connector_bone_name(source_name):
    return _m_common.generated_bone_name(_m_common.ORG_PREFIX, source_name, "_Connector")

def parent_switch_bridge_bone_name(source_name):
    return _m_common.generated_bone_name(
        _m_common.MCH_PREFIX,
        source_name,
        "_ParentSwitch",
    )

def remap_tweak_name(mapping, old_name, new_name):
    for key, value in list(mapping.items()):
        if value == old_name:
            mapping[key] = new_name

def remap_tweak_references(
    old_name,
    new_name,
    tweak_start_by_spec,
    tweak_end_by_spec,
    tweak_points_by_spec,
    subdivide_mid_tweaks,
):
    remap_tweak_name(tweak_start_by_spec, old_name, new_name)
    remap_tweak_name(tweak_end_by_spec, old_name, new_name)
    for key, names in list(tweak_points_by_spec.items()):
        tweak_points_by_spec[key] = [
            new_name if name == old_name else name
            for name in names
        ]
    if old_name in subdivide_mid_tweaks:
        subdivide_mid_tweaks[new_name] = subdivide_mid_tweaks.pop(old_name)
    for key, value in list(subdivide_mid_tweaks.items()):
        start_name, end_name = value
        subdivide_mid_tweaks[key] = (
            new_name if start_name == old_name else start_name,
            new_name if end_name == old_name else end_name,
        )

def bone_chain_from_root_to_end(meta_obj, root_name, end_name):
    if not root_name or not end_name:
        return []
    if root_name not in meta_obj.data.bones or end_name not in meta_obj.data.bones:
        return []

    chain = []
    bone = meta_obj.data.bones.get(end_name)
    while bone:
        chain.append(bone.name)
        if bone.name == root_name:
            return list(reversed(chain))
        bone = bone.parent

    return []

def ik_chain_is_straight(meta_obj, chain_names, tolerance=0.001):
    directions = []
    for bone_name in chain_names:
        bone = _m_shapes.find_bone_by_name(meta_obj, bone_name)
        if bone is None:
            continue
        if meta_obj.mode == "EDIT":
            direction = bone.tail - bone.head
        else:
            direction = bone.tail_local - bone.head_local
        if direction.length_squared > 0.000001:
            directions.append(direction.normalized())

    if len(directions) < 2:
        return False

    reference = directions[0]
    return all(reference.cross(direction).length <= tolerance for direction in directions[1:])

def bone_is_descendant_of_any(meta_obj, bone_name, ancestor_names):
    if bone_name in ancestor_names:
        return True
    bone = meta_obj.data.bones.get(bone_name)
    while bone and bone.parent:
        bone = bone.parent
        if bone.name in ancestor_names:
            return True
    return False

def ik_validation_message(title, description, solution):
    return (
        f"Problem: {title}\n"
        f"Context: {description}\n"
        f"Action: {solution}"
    )

def validate_rules(meta_obj, rules):
    errors = []
    seen_bones = set()
    generated_source_names = set(build_rule_map(meta_obj, rules))

    for rule in rules:
        if not rule.enabled:
            continue
        if rule.bone_name not in meta_obj.data.bones:
            errors.append(
                ik_validation_message(
                    "A Bone Block points to a missing META bone.",
                    f"Bone Block: {rule.bone_name or '<unnamed>'}.",
                    "Restore or rename the META bone, or remove this Bone Block.",
                )
            )
            continue
        if rule.bone_name in seen_bones:
            errors.append(
                ik_validation_message(
                    "Two Bone Blocks control the same META bone.",
                    f"META bone: {rule.bone_name}.",
                    "Keep one Bone Block for this bone and remove the duplicate.",
                )
            )
        seen_bones.add(rule.bone_name)

        if getattr(rule, "switch_parent", False):
            parent_names = _m_shapes.resolved_switch_parent_names(meta_obj, rule)
            raw_names = [
                str(option.bone_name or "")
                for option in rule.switch_parents
            ]
            if any(not name for name in raw_names):
                errors.append(
                    ik_validation_message(
                        "Switch Parent contains an empty parent slot.",
                        f"Bone Block: {rule.bone_name}.",
                        "Select a META bone in every Parent field or remove the empty field.",
                    )
                )
            if len(parent_names) != len(raw_names):
                missing = [
                    name or "<empty>"
                    for option, name in zip(rule.switch_parents, raw_names)
                    if _m_shapes.resolve_switch_parent_option(meta_obj, option) is None
                ]
                if missing:
                    errors.append(
                        ik_validation_message(
                            "A Switch Parent bone could not be resolved.",
                            (
                                f"Bone Block: {rule.bone_name}; "
                                f"parents: {', '.join(missing)}."
                            ),
                            "Choose existing META bones in the Parent fields.",
                        )
                    )
            primary_parent = _m_shapes.resolve_switch_parent_primary(meta_obj, rule)
            original_parent_name = (
                primary_parent.name
                if primary_parent is not None
                else ""
            )
            if not original_parent_name:
                errors.append(
                    ik_validation_message(
                        "Switch Parent requires Parent-1.",
                        f"Bone Block: {rule.bone_name}.",
                        "Choose a META bone in Parent-1, parent the META block bone, or disable Switch Parent.",
                    )
                )
            if (
                original_parent_name
                and original_parent_name not in generated_source_names
            ):
                errors.append(
                    ik_validation_message(
                        "The original Switch Parent has no generated internal bone.",
                        (
                            f"Bone Block: {rule.bone_name}; "
                            f"original parent: {original_parent_name}."
                        ),
                        "Add or extend an enabled Bone Block so the original parent receives an internal generated bone.",
                    )
                )
            all_parent_names = [
                name
                for name in [original_parent_name, *parent_names]
                if name
            ]
            duplicate_names = {
                name for name in all_parent_names
                if all_parent_names.count(name) > 1
            }
            if duplicate_names:
                errors.append(
                    ik_validation_message(
                        "Switch Parent contains duplicate parents.",
                        (
                            f"Bone Block: {rule.bone_name}; "
                            f"duplicates: {', '.join(sorted(duplicate_names))}."
                        ),
                        "Remove the repeated Parent field.",
                    )
                )
            if rule.bone_name in parent_names:
                errors.append(
                    ik_validation_message(
                        "A target cannot be its own Switch Parent.",
                        f"Bone Block and parent: {rule.bone_name}.",
                        "Choose another META bone.",
                    )
                )
            unavailable = [
                name
                for name in parent_names
                if name not in generated_source_names
            ]
            if unavailable:
                errors.append(
                    ik_validation_message(
                        "Switch Parent requires generated ORG parent bones.",
                        (
                            f"Bone Block: {rule.bone_name}; "
                            f"not generated: {', '.join(unavailable)}."
                        ),
                        "Add or extend enabled Bone Blocks so every selected parent receives an ORG bone.",
                    )
                )

        if rule.ik:
            chain_names, branch_bone, branch_children = _m_visibility.resolve_rule_ik_chain(
                meta_obj,
                rule,
                rules,
            )
            if branch_bone:
                errors.append(
                    ik_validation_message(
                        f"IK block '{rule.bone_name}' branches at '{branch_bone}'.",
                        f"The block reaches several child chains: {', '.join(branch_children)}.",
                        "Add a separate Bone Block at the beginning of each independent branch.",
                    )
                )
            if ik_chain_is_straight(meta_obj, chain_names) and _m_mixamo.limb_hint(meta_obj, chain_names) is None:
                errors.append(
                    ik_validation_message(
                        f"IK chain '{rule.bone_name}' is completely straight.",
                        "Blender cannot determine the direction in which a straight IK chain should bend.",
                        "Create a slight curve in the META bone chain in the intended bend direction, or disable IK for this block.",
                    )
                )
        if rule.fk and rule.damped_track:
            complete_rule_map = build_rule_map(meta_obj, rules)
            rule_identity = rule.bone_uid or rule.bone_name
            affected_names = {
                bone_name
                for bone_name, effective_rule in complete_rule_map.items()
                if (
                    effective_rule.bone_uid
                    or effective_rule.bone_name
                ) == rule_identity
            }
            for bone_name in affected_names:
                bone = meta_obj.data.bones.get(bone_name)
                affected_children = [
                    child for child in bone.children
                    if child.name in affected_names
                ] if bone else []
                if len(affected_children) > 1:
                    errors.append(
                        ik_validation_message(
                            "FK Dynamics requires a chain without branches.",
                            (
                                f"Bone Block: {rule.bone_name}; "
                                f"branch bone: {bone_name}."
                            ),
                            "Split the branches into separate Bone Blocks.",
                        )
                    )
                    break

    return errors

def collection_excluded_source_names(meta_obj, rules):
    """Disabled folders exclude branches; a local Bone Block toggle does not."""
    folders = [rule for rule in rules if rule.is_collection_block and rule.collection_uid]
    blocked = {folder.collection_uid for folder in folders if not folder.local_enabled}
    if not blocked:
        return set()
    children = {}
    for folder in folders:
        children.setdefault(folder.parent_collection_uid, []).append(folder.collection_uid)
    pending = list(blocked)
    while pending:
        for child in children.get(pending.pop(), ()):
            if child not in blocked:
                blocked.add(child)
                pending.append(child)
    return {
        _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        for rule in rules
        if not rule.is_collection_block and rule.parent_collection_uid in blocked
    }


def build_rule_map(meta_obj, rules):
    direct_rules = {
        _m_shapes.resolved_rule_bone_name(meta_obj, rule): rule
        for rule in rules
        if (
            rule.enabled
            and _m_shapes.resolved_rule_bone_name(meta_obj, rule)
            in meta_obj.data.bones
        )
    }
    excluded_names = collection_excluded_source_names(meta_obj, rules).difference(direct_rules)
    result = dict(direct_rules)
    for bone in meta_obj.data.bones:
        if bone.name in result or bone.name in excluded_names:
            continue
        parent = bone.parent
        while parent:
            if parent.name in excluded_names:
                break
            parent_rule = direct_rules.get(parent.name)
            depth = _m_visibility.bone_depth_from_ancestor(bone, parent.name)
            if parent_rule and depth is not None and _m_visibility.rule_child_depth_allows(parent_rule, depth):
                result[bone.name] = parent_rule
                break
            parent = parent.parent

    for bone_name, rule in direct_rules.items():
        if not rule.switch_direction:
            continue
        bone = meta_obj.data.bones.get(bone_name)
        depth = 0
        while bone and bone.parent and _m_visibility.rule_child_depth_allows(rule, depth + 1):
            bone = bone.parent
            if bone.name in direct_rules or bone.name in excluded_names:
                break
            result.setdefault(bone.name, rule)
            depth += 1

    return result

def rule_hides_generated_features(meta_obj, rule, bone_name):
    """Return whether Relations hides controls for this source."""
    if (
        rule is None
        or not getattr(rule, "hide_generated", False)
        or not bone_name
    ):
        return False
    root_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
    if getattr(rule, "hide_children", False):
        return bone_name != root_name
    return bone_name == root_name

def cached_preview_generation_statistics(meta_obj, rules):
    """Cache plain counts, not RNA; orbit/pose/UI-only edits do not change them."""
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return preview_generation_statistics(meta_obj, rules)
    fields = ("bone_name bone_uid is_collection_block collection_uid parent_collection_uid "
              "local_enabled include_children children_depth deform fk ik spline_ik target "
              "tweak bb_handles bbone_segments subdivide relations hide_generated hide_parent "
              "hide_children exclude_hidden_def switch_direction target_connector switch_parent remove_parent").split()
    signature = (tuple(tuple(getattr(rule, field) for field in fields) for rule in rules),
                 tuple((bone.name, bone.parent.name if bone.parent else "",
                        tuple(bone.head if meta_obj.mode == "EDIT" else bone.head_local),
                        tuple(bone.tail if meta_obj.mode == "EDIT" else bone.tail_local))
                       for bone in _m_shapes.meta_bone_collection(meta_obj)))
    key = meta_obj.as_pointer()
    cached = _m_common.STATISTICS_DRAW_CACHE.get(key)
    if cached is None or cached[0] != signature:
        if len(_m_common.STATISTICS_DRAW_CACHE) > 8:
            _m_common.STATISTICS_DRAW_CACHE.clear()
        cached = signature, preview_generation_statistics(meta_obj, rules)
        _m_common.STATISTICS_DRAW_CACHE[key] = cached
    return dict(cached[1])

def preview_generation_statistics(meta_obj, rules):
    statistics = {
        "blocks": sum(not rule.is_collection_block for rule in rules),
        "def": 0,
        "fk": 0,
        "ik": 0,
        "spl": 0,
        "fk_bones": 0,
        "ik_bones": 0,
        "spl_bones": 0,
        "fk_systems": 0,
        "ik_systems": 0,
        "spl_systems": 0,
        "tgt": 0,
        "tweak": 0,
        "bb": 0,
    }
    if meta_obj is None or meta_obj.type != "ARMATURE":
        return statistics

    enabled_rules = [
        rule for rule in rules
        if rule.enabled and _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        in meta_obj.data.bones
    ]
    rule_map = build_rule_map(meta_obj, rules)
    source_names = set(rule_map)
    system_bones = {
        "fk": {
            bone_name
            for bone_name, rule in rule_map.items()
            if (
                rule.fk
                and not rule.target
            )
        },
        "ik": {
            bone_name
            for bone_name, rule in rule_map.items()
            if (
                rule.ik
                and not rule.target
            )
        },
        "spl": {
            bone_name
            for bone_name, rule in rule_map.items()
            if (
                rule.spline_ik
                and not rule.target
            )
        },
    }

    for system_name, bone_names in system_bones.items():
        statistics[f"{system_name}_bones"] = len(bone_names)

    for system_name, attribute_name in (
        ("fk", "fk"),
        ("ik", "ik"),
        ("spl", "spline_ik"),
    ):
        statistics[f"{system_name}_systems"] = sum(
            bool(getattr(rule, attribute_name))
            for rule in enabled_rules
            if not rule.target
        )
        # Preserve the original keys for scripts that read this helper.
        statistics[system_name] = statistics[f"{system_name}_systems"]

    preview_specs = preview_base_parent_specs(meta_obj, enabled_rules, rule_map)
    tweak_points = set()
    for bone_name, spec in preview_specs.items():
        rule = rule_map[bone_name]
        head, tail = spec["head"], spec["tail"]
        hide_deform = rule_hides_generated_features(
            meta_obj,
            rule,
            bone_name,
        )
        if rule.target:
            statistics["tgt"] += 1
        segment_count = max(1, int(rule.subdivide) + 1)
        if rule.deform and not (hide_deform and getattr(rule, "exclude_hidden_def", True)):
            statistics["def"] += segment_count
            if rule.bbone_segments > 1:
                statistics["bb"] += segment_count * 2
        if not rule.tweak:
            continue
        for point_index in range(segment_count + 1):
            factor = point_index / segment_count
            tweak_points.add(point_key(head.lerp(tail, factor)))
    statistics["tgt"] += len(planned_base_parent_controls(preview_specs))
    statistics["tweak"] = len(tweak_points)
    return statistics

def draw_generation_statistics(layout, statistics):
    bones_row = layout.row(align=True)
    bones_row.enabled = False
    bones_row.label(
        text=_m_localization.interface(
            "Bones: DEF {def_count} · CTRL {tgt} · Tweak {tweak} · BB {bb}",
            def_count=statistics["def"], tgt=statistics["tgt"], tweak=statistics["tweak"], bb=statistics["bb"],
        ),
        icon="BONE_DATA",
        translate=False,
    )
    systems_row = layout.row(align=True)
    systems_row.enabled = False
    systems_row.label(
        text=_m_localization.interface(
            "Systems: FK {fk} · IK {ik} · SPL {spl}",
            fk=statistics["fk_systems"], ik=statistics["ik_systems"], spl=statistics["spl_systems"],
        ),
        icon="CONSTRAINT_BONE",
        translate=False,
    )

def rule_collection_group_value(rule, property_name):
    value = str(getattr(rule, property_name, "") or "").strip()
    if property_name == "subcollection_group" and not value:
        value = str(getattr(rule, "collection_group", "") or "").strip()
    return value

def build_collection_group_map(meta_obj, rules, property_name="collection_group"):
    direct_rules = {
        rule.bone_name: rule
        for rule in rules
        if rule.enabled and rule.bone_name and rule.bone_name in meta_obj.data.bones
    }
    result = {}
    for bone in meta_obj.data.bones:
        direct = direct_rules.get(bone.name)
        direct_group = (
            rule_collection_group_value(direct, property_name)
            if direct
            else ""
        )
        if direct is not None and direct.collection_tree_migrated:
            result[bone.name] = direct_group
            continue
        if direct_group:
            result[bone.name] = direct_group
            continue

        parent = bone.parent
        while parent:
            parent_rule = direct_rules.get(parent.name)
            depth = _m_visibility.bone_depth_from_ancestor(bone, parent.name)
            if (
                parent_rule
                and depth is not None
                and _m_visibility.rule_child_depth_allows(parent_rule, depth)
                and rule_collection_group_value(parent_rule, property_name)
            ):
                result[bone.name] = rule_collection_group_value(
                    parent_rule,
                    property_name,
                )
                break
            parent = parent.parent

    for bone_name, rule in direct_rules.items():
        if (
            not rule.switch_direction
            or not rule_collection_group_value(rule, property_name)
        ):
            continue
        bone = meta_obj.data.bones.get(bone_name)
        depth = 0
        while bone and bone.parent and _m_visibility.rule_child_depth_allows(rule, depth + 1):
            bone = bone.parent
            if bone.name in direct_rules:
                break
            result.setdefault(
                bone.name,
                rule_collection_group_value(rule, property_name),
            )
            depth += 1

    return result

def collect_meta_bones(context, meta_obj, rules):
    rule_map = build_rule_map(meta_obj, rules)
    selected_names = set(rule_map)
    if not selected_names:
        return []
    direct_rule_map = {
        _m_shapes.resolved_rule_bone_name(meta_obj, rule): rule
        for rule in rules
        if rule.enabled
    }
    group_map = build_collection_group_map(meta_obj, rules)
    subcollection_map = build_collection_group_map(
        meta_obj,
        rules,
        "subcollection_group",
    )
    feature_root_by_rule = {}
    for candidate_rule in rules:
        if not candidate_rule.enabled:
            continue
        rule_key = candidate_rule.bone_uid or candidate_rule.bone_name
        chain_names = _m_visibility.rule_ik_chain_names(
            meta_obj,
            candidate_rule,
            rules,
        )
        feature_root_by_rule[rule_key] = next(
            (
                bone_name
                for bone_name in chain_names
            ),
            "",
        )

    active = _m_pairing.get_active_armature(context)
    if context.mode == "EDIT_ARMATURE" and active == meta_obj:
        pass
    else:
        _m_visibility.activate_object(context, meta_obj)
        bpy.ops.object.mode_set(mode="EDIT")

    specs = []
    for edit_bone in meta_obj.data.edit_bones:
        if edit_bone.name not in selected_names:
            continue

        rule = rule_map.get(edit_bone.name)
        direct_rule = direct_rule_map.get(edit_bone.name)
        target_connector = False
        hide_deform = rule_hides_generated_features(
            meta_obj,
            rule,
            edit_bone.name,
        )
        use_mch_only = bool(
            rule
            and not rule.deform
            and not rule.fk
            and not rule.ik
            and not rule.spline_ik
            and not rule.target
            and not rule.tweak
            and not target_connector
        )
        ik_fk_blend = _m_posing.default_system_value(rule) if rule else 0.0
        switch_parent_enabled = bool(
            direct_rule
            and direct_rule.switch_parent
        )
        switch_parent_sources = (
            _m_shapes.resolved_switch_parent_names(meta_obj, direct_rule)
            if switch_parent_enabled
            else []
        )
        switch_parent_primary = (
            _m_shapes.resolve_switch_parent_primary(meta_obj, direct_rule)
            if switch_parent_enabled
            else None
        )
        parent_switch_index = 0
        parent_switch_value = 0.0
        switch_parent_control_kind = ""
        if switch_parent_enabled:
            if direct_rule.target:
                switch_parent_control_kind = "CTRL"
            elif direct_rule.fk:
                switch_parent_control_kind = "FK"
            elif use_mch_only:
                switch_parent_control_kind = "MCH"
            else:
                switch_parent_control_kind = "BRIDGE"
        shapes = {}
        if rule:
            for shape_type in ("fk", "ik", "spl", "tweak", "bb", "tgt"):
                uniform_scale = getattr(
                    rule,
                    f"{shape_type}_shape_uniform_scale",
                )
                translation_y = getattr(
                    rule,
                    f"{shape_type}_shape_translation_y",
                )
                shapes[shape_type] = {
                    "object": getattr(rule, f"{shape_type}_shape_object"),
                    "color": getattr(rule, f"{shape_type}_shape_color"),
                    "color_normal": tuple(getattr(rule, f"{shape_type}_shape_color_normal")),
                    "color_select": tuple(getattr(rule, f"{shape_type}_shape_color_select")),
                    "color_active": tuple(getattr(rule, f"{shape_type}_shape_color_active")),
                    "scale": (uniform_scale, uniform_scale, uniform_scale),
                    "translation_y_factor": translation_y,
                    "rotation": tuple(getattr(rule, f"{shape_type}_shape_rotation")),
                }
        specs.append(
            {
                "source_name": edit_bone.name,
                "name": edit_bone.name,
                "block_label": (
                    direct_rule.block_label.strip()
                    if direct_rule
                    else ""
                ),
                "head": edit_bone.head.copy(),
                "tail": edit_bone.tail.copy(),
                "roll": edit_bone.roll,
                "parent": edit_bone.parent.name if edit_bone.parent else None,
                "use_deform": (
                    rule.deform and not (
                        hide_deform and getattr(rule, "exclude_hidden_def", True)
                    )
                    if rule
                    else edit_bone.use_deform
                ),
                "use_fk": (
                    rule.fk
                    if rule and not rule.target
                    else False
                ),
                "use_damped_track": (
                    rule.fk and rule.damped_track
                    if rule and not rule.target
                    else False
                ),
                "use_ik": (
                    rule.ik
                    if rule and not rule.target
                    else False
                ),
                "use_spline_ik": (
                    rule.spline_ik
                    if rule and not rule.target
                    else False
                ),
                "spline_control_count": (
                    max(0, rule.spline_control_count)
                    if rule
                    else 0
                ),
                "rule_uid": rule.bone_uid if rule else "",
                "property_identity": _m_visibility.rule_property_identity(rule),
                "ik_fk_blend": ik_fk_blend,
                "copy_animation": True,
                "ik_root_bone": (
                    feature_root_by_rule.get(
                        rule.bone_uid or rule.bone_name,
                        "",
                    )
                    if rule and rule.ik
                    else ""
                ),
                "spline_root_bone": (
                    feature_root_by_rule.get(
                        rule.bone_uid or rule.bone_name,
                        "",
                    )
                    if rule and rule.spline_ik
                    else ""
                ),
                "ik_pole_bone": "__NONE__",
                "copy_constraints": True,
                "switch_direction": (
                    rule.switch_direction
                    if rule
                    else False
                ),
                "is_direct_rule": bool(direct_rule),
                "is_target": (
                    rule.target
                    if rule
                    else False
                ),
                "target_connector": target_connector,
                "hide_generated": False,
                "hide_controls": hide_deform,
                "only_children": bool(
                    direct_rule and direct_rule.relations and direct_rule.hide_parent
                ),
                "remove_parent": bool(
                    direct_rule and direct_rule.relations and direct_rule.remove_parent
                ),
                "switch_parent": switch_parent_enabled,
                "switch_parent_control_kind": switch_parent_control_kind,
                "switch_parent_primary_source": (
                    switch_parent_primary.name
                    if switch_parent_primary is not None
                    else ""
                ),
                "switch_parent_sources": switch_parent_sources,
                "parent_switch_index": parent_switch_index,
                "parent_switch_value": parent_switch_value,
                "use_mch_only": use_mch_only,
                "use_tweak": (
                    bool(rule.tweak)
                    if rule
                    else True
                ),
                "tweak_bridge": bool(rule and rule.tweak and not rule.deform),
                "smooth_bb_angle": bool(rule and rule.smooth_bb_angle),
                "subdivide": max(0, rule.subdivide if rule else 0),
                "subdivide_weights": bool(
                    rule.subdivide_weights
                    if rule
                    else False
                ),
                "shapes": shapes,
                "bbone_segments": max(1, rule.bbone_segments if rule else edit_bone.bbone_segments),
                "collection_group": group_map.get(edit_bone.name, ""),
                "subcollection_group": subcollection_map.get(
                    edit_bone.name,
                    group_map.get(edit_bone.name, ""),
                ),
            }
        )

    bpy.ops.object.mode_set(mode="OBJECT")
    return specs


# Runtime dependencies are imported after definitions to break import cycles.
from . import collections as _m_collections
from . import common as _m_common
from . import localization as _m_localization
from . import mixamo as _m_mixamo
from . import pairing as _m_pairing
from . import posing as _m_posing
from . import shapes as _m_shapes
from . import visibility as _m_visibility

from .common import bl_info
