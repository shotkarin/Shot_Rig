# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Full skeleton construction and in-place refresh of an existing RIG."""

import bpy
import hashlib
import json
import math
from mathutils import Matrix
from mathutils import Vector

def configure_ik_fk_collection_visibility(
    rig_obj,
    ik_root_specs,
    spline_root_specs,
    normal_specs,
    ik_end_specs,
    ik_follow_by_source,
    spline_follow_by_source=None,
    target_fk_links=None,
    ik_pole_bones=None,
):
    _m_common.IK_FK_VISIBILITY_CACHE.pop(rig_obj.as_pointer(), None)
    for key in tuple(rig_obj.keys()):
        if key.startswith("shot_rig_visibility_"):
            _m_common.delete_id_property(rig_obj, key)

    root_visibility_specs = dict(ik_root_specs)
    root_visibility_specs.update(spline_root_specs or {})
    target_fk_links = target_fk_links or {}
    _m_common.set_id_property(rig_obj, "shot_rig_visibility_target_fk", json.dumps(target_fk_links, sort_keys=True))
    for root_source_name, root_spec in root_visibility_specs.items():
        property_key = _m_visibility.ik_fk_property_key_from_identity(
            root_spec.get("property_identity") or root_source_name
        )
        identity = property_key.removeprefix("shot_rig_ik_fk_")
        fk_collections = set()
        ik_collections = set()
        spl_collections = set()
        fk_bones = set()
        ik_bones = {
            _m_common.ik_parent_bone_name(root_spec["name"]),
        }
        spl_bones = {
            _m_common.spline_control_bone_name(
                root_spec["name"],
                control_index,
                max(2, int(root_spec.get("spline_control_count", 0)) + 2),
            )
            for control_index in range(
                max(2, int(root_spec.get("spline_control_count", 0)) + 2)
            )
        } if root_spec.get("use_spline_ik") else set()

        for spec in normal_specs:
            belongs_to_chain = (
                (
                    spec["ik_root_bone"] == root_source_name
                    or spec.get("spline_root_bone") == root_source_name
                )
                and (
                    spec["use_fk"]
                    or spec["use_ik"]
                    or spec.get("use_spline_ik")
                )
            )
            follow_data = ik_follow_by_source.get(spec["source_name"])
            belongs_to_follow = (
                follow_data
                and follow_data[0] == root_source_name
            )
            spline_follow_data = (spline_follow_by_source or {}).get(
                spec["source_name"]
            )
            belongs_to_spline_follow = (
                spline_follow_data
                and spline_follow_data[0] == root_source_name
            )
            if (
                not belongs_to_chain
                and not belongs_to_follow
                and not belongs_to_spline_follow
            ):
                continue

            if spec["use_fk"]:
                fk_collections.add(
                    _m_visibility.bone_collection_name(
                        "FK",
                        spec.get("subcollection_group")
                        or spec["collection_group"],
                    )[0]
                )
                if not spec.get("hide_controls"):
                    fk_bones.add(
                        _m_common.generated_bone_name(_m_common.FK_PREFIX, spec["name"])
                    )
            if spec["use_ik"] or belongs_to_follow:
                ik_collections.add(
                    _m_visibility.bone_collection_name(
                        "IK",
                        spec.get("subcollection_group")
                        or spec["collection_group"],
                    )[0]
                )
                if not spec.get("hide_controls"):
                    if spec["use_ik"]:
                        # Shared system collections stay visible while any
                        # member chain needs them. Track every core IK control
                        # per rule so the other chains do not leak through.
                        ik_bones.add(f"{_m_common.IK_PREFIX}{spec['name']}")
                    elif (
                        belongs_to_follow
                        and spec["source_name"] != follow_data[2]
                    ):
                        ik_bones.add(f"{_m_common.IK_PREFIX}{spec['name']}")
            if spec.get("use_spline_ik") or belongs_to_spline_follow:
                spl_collections.add(
                    _m_visibility.bone_collection_name(
                        "SPL",
                        spec.get("subcollection_group")
                        or spec["collection_group"],
                    )[0]
                )
                if belongs_to_spline_follow and not spec.get("hide_controls"):
                    spl_bones.add(f"{_m_common.SPL_PREFIX}{spec['name']}")

        end_spec = ik_end_specs.get(root_source_name)
        if end_spec:
            ik_collections.add(
                _m_visibility.bone_collection_name(
                    "IK",
                    root_spec.get("subcollection_group")
                    or root_spec["collection_group"],
                )[0]
            )
            ik_bones.add(_m_common.ik_target_bone_name(end_spec["name"]))
            pole = (ik_pole_bones or {}).get(root_source_name)
            if pole:
                ik_bones.add(pole)

        for name, consumers in target_fk_links.items():
            if property_key in consumers:
                fk_bones.add(name)

        visibility_prefix = f"shot_rig_visibility_{identity}"
        _m_common.set_id_property(rig_obj, f"{visibility_prefix}_blend", property_key)
        _m_common.set_id_property(
            rig_obj,
            f"{visibility_prefix}_fk",
            "\n".join(sorted(fk_collections)),
        )
        _m_common.set_id_property(
            rig_obj,
            f"{visibility_prefix}_ik",
            "\n".join(sorted(ik_collections)),
        )
        _m_common.set_id_property(
            rig_obj,
            f"{visibility_prefix}_spl",
            "\n".join(sorted(spl_collections)),
        )
        _m_common.set_id_property(
            rig_obj,
            f"{visibility_prefix}_fk_bones",
            "\n".join(sorted(
                name for name in fk_bones if name in rig_obj.data.bones
            )),
        )
        _m_common.set_id_property(
            rig_obj,
            f"{visibility_prefix}_ik_bones",
            "\n".join(sorted(
                name for name in ik_bones if name in rig_obj.data.bones
            )),
        )
        _m_common.set_id_property(
            rig_obj,
            f"{visibility_prefix}_spl_bones",
            "\n".join(sorted(
                name for name in spl_bones if name in rig_obj.data.bones
            )),
        )
    _m_common.set_id_property(rig_obj, _m_common.VISIBILITY_LAYOUT_VERSION_KEY, _m_common.VISIBILITY_LAYOUT_VERSION)

FAST_RIG_STRUCTURE_FIELDS = ("is_collection_block collection_uid parent_collection_uid collection_title "
              "local_enabled bone_name bone_uid block_label include_children children_depth "
              "copy_animation deform fk damped_track damped_track_influence ik spline_ik "
              "spline_control_count ik_pole_bone ik_pole_uid switch_direction target tweak "
              "bb_handles subdivide target_connector relations hide_generated hide_parent "
              "hide_children keep_deform_bones switch_parent remove_parent "
              "switch_parent_primary_name switch_parent_primary_uid bbone_segments").split()

def fast_rig_structure(meta_obj, rules, built_titles=None):
    """Compare build inputs, optionally keeping the last build's collection titles."""
    if meta_obj.mode == "EDIT":
        meta_obj.update_from_editmode()
    bones = [(bone.name, bone.parent.name if bone.parent else "",
              tuple(round(value, 6) for row in bone.matrix_local for value in row),
              round(bone.length, 6)) for bone in meta_obj.data.bones]
    # Keep the legacy field index for older cache readers. Dynamics scalar
    # changes are runtime settings, not edits to the generated bone layout.
    blocks = [([built_titles.get(rule.collection_uid, rule.collection_title)
                if field == "collection_title" and built_titles is not None and rule.is_collection_block
                else 0.9 if field == "damped_track_influence" and rule.fk and rule.damped_track
                else getattr(rule, field) for field in FAST_RIG_STRUCTURE_FIELDS],
               _m_common.serialize_switch_parent_options(rule))
              for rule in rules]
    return json.dumps([bones, blocks], separators=(",", ":"))

def generated_rig_structure(rig_obj):
    return [[bone.name, bone.parent.name if bone.parent else "",
             [round(value, 6) for row in bone.matrix_local for value in row],
             round(bone.length, 6)] for bone in rig_obj.data.bones]

def is_generated_ik_goal(rig_obj, bone):
    name = bone.name
    if not name.startswith(_m_common.IK_PREFIX) or bone.use_connect or bone.use_deform:
        return False
    source = _m_common.source_name_from_generated(name, _m_common.IK_PREFIX, ("_Target",))
    if name != _m_common.ik_target_bone_name(source):
        return False
    solver = rig_obj.pose.bones.get(_m_common.IK_PREFIX + source)
    return solver is not None and any(
        constraint.type == "IK" and constraint.target == rig_obj and constraint.subtarget == name
        for constraint in solver.constraints
    )

def valid_manual_ik_parent(parent):
    return (parent is not None and not parent.use_deform
            and parent.name.startswith((*_m_common.SIMPLE_CONTROL_PREFIXES, _m_common.MCH_PREFIX)))

def manual_ik_goal_parents(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return {}
    return {bone.name: bone.parent.name for bone in rig_obj.data.bones
            if bone.name.startswith(_m_common.IK_PREFIX) and valid_manual_ik_parent(bone.parent)
            and is_generated_ik_goal(rig_obj, bone)}

def snapshot_kept_ik_goal_parents(rig_obj, keep_names):
    if not keep_names:
        return {}
    parents = {name: parent for name, parent in manual_ik_goal_parents(rig_obj).items()
               if name in keep_names}
    if parents:
        try:
            cache = json.loads(rig_obj.get(_m_common.FAST_RIG_CACHE_KEY, "{}"))
            if len(json.loads(cache.get("meta", "[]"))) == 3:
                # 0.54.53 built Change Parent into the skeleton. An unchanged
                # link from that retired mode is not a manual override.
                old_parents = {name: parent for name, parent, *_ in cache["rig"]}
                parents = {name: parent for name, parent in parents.items() if old_parents.get(name) != parent}
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
    return parents

def restore_manual_ik_goal_parents(context, rig_obj, snapshot, keep_names):
    """Keep the parent link, without carrying forward edits to rest geometry."""
    graph = _m_bb_guidance.rotation_dependencies(rig_obj)
    plan = {}
    for name, parent_name in snapshot.items():
        bone = rig_obj.data.bones.get(name)
        if (name not in keep_names or bone is None or not is_generated_ik_goal(rig_obj, bone)
                or not valid_manual_ik_parent(rig_obj.data.bones.get(parent_name))
                or _m_bb_guidance.depends_on(graph, parent_name, name)):
            continue
        plan[name] = parent_name
        graph[name].add(parent_name)
    if plan:
        _m_visibility.activate_object(context, rig_obj)
        bpy.ops.object.mode_set(mode="EDIT")
        try:
            for name, parent_name in plan.items():
                _m_mechanics.set_parent(rig_obj.data.edit_bones, name, parent_name, False)
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")
    return len(plan), len(snapshot) - len(plan)


def rig_structure_allows_fast_refresh(rig_obj, built_structure):
    current_structure = generated_rig_structure(rig_obj)
    if built_structure == current_structure:
        return True
    if not isinstance(built_structure, list) or len(built_structure) != len(current_structure):
        return False
    # Blender can reorder the Bone RNA list on leaving Edit Mode after a
    # parent change. Compare by name rather than by position in that list.
    try:
        built = {name: (parent, matrix, length) for name, parent, matrix, length in built_structure}
    except (TypeError, ValueError):
        return False
    if built.keys() != {name for name, *_rest in current_structure}:
        return False

    moved_targets = set()
    for name, parent_name, _matrix, _length in current_structure:
        if parent_name == built[name][0]:
            continue
        # A target can have no special visual recipe if there is no
        # successor bone. Identify it by the actual generated IK solver.
        if (not valid_manual_ik_parent(rig_obj.data.bones.get(parent_name))
                or not is_generated_ik_goal(rig_obj, rig_obj.data.bones[name])):
            return False
        moved_targets.add(name)

    # Quantization noise from reparenting may round a matrix component one
    # unit differently, including on children of the moved IK target. Do
    # not relax the rest geometry check for any unrelated bones.
    for name, _parent, matrix, length in current_structure:
        _old_parent, old_matrix, old_length = built[name]
        if matrix == old_matrix and length == old_length:
            continue
        if not moved_targets or not isinstance(old_matrix, list) or len(matrix) != len(old_matrix):
            return False
        bone = rig_obj.data.bones[name]
        if name not in moved_targets and not any(p.name in moved_targets for p in bone.parent_recursive):
            return False
        try:
            if (not math.isclose(length, old_length, rel_tol=0.0, abs_tol=1.1e-6)
                    or any(not math.isclose(a, b, rel_tol=0.0, abs_tol=1.1e-6)
                           for a, b in zip(matrix, old_matrix))):
                return False
        except TypeError:
            return False
    return True


def fast_constraint_signature(meta_obj, rig_obj, source, name, managed):
    bone = rig_obj.pose.bones[name]
    signatures = {tuple(entry) for entry in managed.get(name, ())}
    return json.dumps([[_m_operators.snapshot_pose_constraint(con, rig_obj) for con in meta_obj.pose.bones[source].constraints],
                       [_m_operators.snapshot_pose_constraint(con, rig_obj) for con in bone.constraints
                        if (con.name, con.type) in signatures]], sort_keys=True)

def point_widget_segment_lengths(meta_obj, rig_obj, rule_map):
    """Derive Tweak and BB widget sizes from the existing rig's META joints."""
    meta_bones = meta_obj.data.bones
    rig_bones = rig_obj.data.bones
    tweak_lengths = {}
    for source, segments in _m_weights.rig_org_segment_map(rig_obj).items():
        rule = rule_map.get(source)
        bone = meta_bones.get(source)
        if bone is None or rule is None or not rule.tweak:
            continue
        count = len(segments)
        length = bone.length / count
        for i in range(count + 1):
            point = bone.head_local.lerp(bone.tail_local, i / count)
            key = _m_rig_model.point_key(point)
            tweak_lengths[key] = min(length, tweak_lengths.get(key, length))

    tweak_prefixes = (
        _m_common.TWEAK_START_PREFIX, _m_common.TWEAK_END_PREFIX, _m_common.TWEAK_MERGED_PREFIX,
    )
    result = {}
    if tweak_lengths:
        for bone in rig_bones:
            if bone.name.startswith(tweak_prefixes):
                length = tweak_lengths.get(_m_rig_model.point_key(bone.head_local))
                if length is not None:
                    result[bone.name] = length
    for source, segments in _m_weights.rig_deform_segment_map(rig_obj).items():
        bone = meta_bones.get(source)
        if bone is None:
            continue
        length = bone.length / len(segments)
        for name in segments:
            deform = rig_bones.get(name)
            if deform is not None:
                for handle in (deform.bbone_custom_handle_start, deform.bbone_custom_handle_end):
                    if handle is not None and handle.name.startswith((_m_common.BBSH_PREFIX, _m_common.BBEH_PREFIX)):
                        result[handle.name] = length
    return result


def fast_shape_matches(bone, spec, recipe, segment_length=None):
    if recipe["mode"] == "ik_target" and (
        bone.custom_shape_transform is not None or not bone.use_custom_shape_bone_size
    ):
        return False
    settings = spec["shapes"][recipe["kind"]]
    name = recipe.get("force_object") or settings.get("object", "__NONE__")
    actual = bone.custom_shape.name if bone.custom_shape else "__NONE__"
    if actual != name:
        return False
    if bone.color.palette != settings.get("color", "DEFAULT"):
        return False
    if bone.color.palette == "CUSTOM":
        for channel, default in _m_shapes.SHAPE_COLOR_DEFAULTS.items():
            if any(abs(a - b) > 1e-6 for a, b in zip(
                getattr(bone.color.custom, channel), settings.get("color_" + channel, default)
            )):
                return False
    if recipe.get("force_object") and settings.get("object", "__NONE__") == "__NONE__":
        return True
    if name == "__NONE__":
        return True
    rotation = list(settings.get("rotation", (0, 0, 0)))
    rotation[0] += recipe["rotate_x"]
    translation = (0, settings.get("translation_y_factor", 0)*(spec["tail"]-spec["head"]).length, 0)
    scale = _m_shapes.custom_shape_scale(bone, settings, recipe["scale_factor"], segment_length)
    for actual_values, desired in ((bone.custom_shape_rotation_euler, rotation),
                                   (bone.custom_shape_translation, translation),
                                   (bone.custom_shape_scale_xyz, scale)):
        if any(abs(a-b) > 1e-6 for a, b in zip(actual_values, desired)):
            return False
    return abs(bone.custom_shape_wire_width-_m_common.DEFAULT_CUSTOM_SHAPE_WIRE_WIDTH) < 1e-6

def store_fast_rig_cache(meta_obj, rig_obj, rules, dynamics_snapshot=None):
    _m_constraints.prune_unused_constraint_actions()
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    _m_dynamics.configure(rig_obj, rule_map, saved=dynamics_snapshot)
    specs = [{"source_name": name, "name": name,
              "is_target": rule.target, "use_mch_only": not any((rule.deform, rule.fk, rule.ik,
                  rule.spline_ik, rule.target, rule.tweak, rule.target_connector)),
              "rule_key": rule.bone_uid or rule.bone_name}
             for name, rule in rule_map.items()]
    managed = json.loads(rig_obj.get(_m_common.RIG_META_CONSTRAINT_MAP_KEY, "{}"))
    bindings = json.loads(rig_obj.get(_m_common.FAST_CONSTRAINT_BINDINGS_KEY, "{}"))
    _m_common.set_id_property(rig_obj, _m_common.FAST_RIG_CACHE_KEY, json.dumps({
        "meta": fast_rig_structure(meta_obj, rules),
        "collection_titles": {rule.collection_uid: rule.collection_title
                              for rule in rules if rule.is_collection_block},
        "rig": generated_rig_structure(rig_obj), "specs": specs,
        "bb_angle_layout": 3,
        "fk_aim_layout": 2,
        "subdivide_tangent_layout": 4,
        "relations_layout": 1,
        "base_parent_layout": 3,
        "shared_ctrl_sources": json.loads(rig_obj.get(_m_simple_control_joints.SOURCES_KEY, "[]")),
        "target_fk_links": _m_mechanics.target_fk_constraint_links(meta_obj, rule_map),
        "pole_count": (int(rig_obj.get("shot_rig_ik_cache_calculated", 0))
                       + int(rig_obj.get("shot_rig_ik_cache_reused", 0))),
        # A protected snapshot is not the META baseline. Force one refresh
        # if the user later disables Keep without running full Generate.
        "constraints": {name: fast_constraint_signature(meta_obj, rig_obj, source, name, managed)
                        for name, (source, _kind) in bindings.items()
                        if not _m_rules.keeps_rig_override(rule_map.get(source), "constraints")},
    }, separators=(",", ":")))

def refresh_control_locks(meta_obj, rig_obj, rule_map, bindings):
    """Use the original META owners, even when their constraints are preserved."""
    prefixes = (_m_common.FK_PREFIX, _m_common.IK_PREFIX, _m_common.SPL_PREFIX,
                *_m_common.SIMPLE_CONTROL_PREFIXES)
    owners = {name: source for name, (source, _) in bindings.items() if name.startswith(prefixes)}
    # IK solver bones deliberately never copy META constraints. An IK target
    # with a FOLLOW binding inherits the next FK bone, not the solver tip.
    for source, rule in rule_map.items():
        if not rule.ik:
            continue
        owners[_m_common.IK_PREFIX + source] = source
        goal = rig_obj.pose.bones.get(_m_common.ik_target_bone_name(source))
        if goal and is_generated_ik_goal(rig_obj, goal.bone):
            owners.setdefault(goal.name, source)
    for name, source in owners.items():
        control = rig_obj.pose.bones.get(name)
        original = meta_obj.pose.bones.get(source)
        if control and original:
            _m_mechanics.copy_pose_transform_locks(original, control)


def iter_refresh_generated_rig(context, meta_obj, rig_obj, rules):
    """Refresh existing controls, never enter the bone/weight/IK build pipeline."""
    yield _m_mechanics.generation_step(.03, "Checking fast refresh compatibility")
    cache = json.loads(rig_obj.get(_m_common.FAST_RIG_CACHE_KEY, "{}"))
    built_titles = cache.get("collection_titles")
    if not isinstance(built_titles, dict):
        # Older caches already contain the built names in the structure record.
        try:
            fields = FAST_RIG_STRUCTURE_FIELDS
            is_folder, uid, title = (fields.index(key) for key in (
                "is_collection_block", "collection_uid", "collection_title",
            ))
            built_titles = {values[uid]: values[title] for values, _parents in json.loads(cache["meta"])[1]
                            if values[is_folder]}
        except (KeyError, TypeError, ValueError, IndexError):
            raise ValueError("Run Generate RIG to rebuild the fast refresh cache.") from None
    if cache.get("meta") != fast_rig_structure(meta_obj, rules, built_titles):
        raise ValueError("META structure changed. Use Generate RIG before refreshing Bone Collections.")
    if not rig_structure_allows_fast_refresh(rig_obj, cache.get("rig")):
        raise ValueError("Rig structure changed. Use Generate RIG; Regenerate only updates existing controls.")
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    if cache.get("fk_aim_layout") != 2 and any(rule.fk and rule.damped_track for rule in rule_map.values()):
        raise ValueError("Run Generate RIG once with this version to prepare fast Regenerate.")
    if cache.get("base_parent_layout") != 3:
        preview = _m_rig_model.preview_base_parent_specs(meta_obj, rules, rule_map)
        planned = _m_rig_model.planned_base_parent_controls(preview)
        shared = _m_rig_model.shared_root_owners(preview.values())
        built = set()
        for bone in rig_obj.pose.bones:
            if not bone.name.startswith(_m_common.CTRL_PREFIX) or "_Parent" not in bone.name:
                continue
            recipe = json.loads(bone.get(_m_common.FAST_SHAPE_BINDING_KEY, "{}"))
            source = recipe.get("source")
            if source and bone.name == _m_rig_model.base_parent_control_name(source):
                built.add(bone.name)
        # Matching names alone cannot prove that a helper or a reversed
        # branch uses the new parent and DEF hierarchy.
        if built != planned or any(
            not rule_map[n].deform or preview[n]["switch_direction"]
            or (preview[n]["hide_controls"] and rule_map[n].exclude_hidden_def)
            for n in shared
        ):
            raise ValueError("CTRL parent joints changed. Use Generate RIG to rebuild the rig hierarchy.")
        cache["base_parent_layout"] = 3
    kept_shape_names = _m_operators.preserved_shape_control_names(meta_obj, rig_obj, rules, rule_map)
    snap_plan = _m_snap_mapping.check_refresh(meta_obj, rig_obj, rules)
    manual_parents = manual_ik_goal_parents(rig_obj)
    for goal in _m_snap_mapping.parents(snap_plan):
        manual_parents.pop(goal, None)
    if manual_parents and manual_parents.keys() - _m_operators.preserved_override_control_names(
        meta_obj, rig_obj, rules, "relations", rule_map,
    ):
        raise ValueError("Use Generate RIG to restore the IK target parent or set IK Target Parent in IK Target Setup.")
    if not cache.get("relations_layout") and any(
        rule.relations and rule.remove_parent and name != _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        for name, rule in rule_map.items()
    ):
        raise ValueError("Run Generate RIG once with this version to prepare fast Regenerate.")
    bb_layout = cache.get("bb_angle_layout", 0)
    tangent_layout = cache.get("subdivide_tangent_layout", 0)
    if tangent_layout < 4 and any(
        rule.deform and rule.tweak and rule.smooth_bb_angle and rule.bbone_segments > 1
        and rule.subdivide and not (rule.fk or rule.ik or rule.spline_ik)
        for rule in rule_map.values()
    ):
        raise ValueError("Subdivide Tweak tangents need new helper bones. Use Generate RIG.")
    subdivide_curves_required = tangent_layout == 1 and any(
        rule.deform and rule.tweak and rule.smooth_bb_angle and rule.bbone_segments > 1 and rule.subdivide
        for rule in rule_map.values()
    )
    if (tangent_layout == 0 or subdivide_curves_required) and any(
        bone.get("shot_rig_tweak_aim") or bone.get("shot_rig_subdivide_curve") for bone in rig_obj.data.bones
    ):
        raise ValueError("Subdivide Tweak tangents need new helper bones. Use Generate RIG.")
    if bb_layout < 2:
        bb_rules = [rule for rule in rule_map.values() if rule.deform and rule.bbone_segments > 1]
        if any(rule.smooth_bb_angle for rule in bb_rules) and (
            bb_layout < 1 or any(rule.switch_direction for rule in bb_rules)
        ):
            raise ValueError("Run Generate RIG once with this version to prepare fast Regenerate.")
    if {entry["source_name"]: entry["rule_key"] for entry in cache["specs"]} != {
        name: rule.bone_uid or rule.bone_name for name, rule in rule_map.items()
    }:
        raise ValueError("META structure changed. Use Generate RIG before refreshing Bone Collections.")
    shared_ctrl_sources = set(cache.get("shared_ctrl_sources", ()))
    if shared_ctrl_sources:
        protected = _m_simple_control_joints.individually_driven_bones(meta_obj)
        if any(source in protected or _m_rules.keeps_rig_override(rule_map[source], "constraints")
               or _m_rules.keeps_rig_override(rule_map[source], "shapes") for source in shared_ctrl_sources):
            raise ValueError("Shared CTRL settings changed. Use Generate RIG to separate the affected controls.")
    if ("fk_master_links" in cache
            or cache.get("target_fk_links", {}) != _m_mechanics.target_fk_constraint_links(meta_obj, rule_map)):
        raise ValueError("Target visibility bindings changed. Use Generate RIG to update the controls.")
    mapped_controls = {link["control"] for item in snap_plan.values()
                       for link in _m_snap_mapping.links(item) if link["source"]}
    if mapped_controls:
        _m_snap_mapping.check_constraints(meta_obj, rig_obj, rule_map, mapped_controls, cache)
    _m_operators.reset_unpreserved_control_collections(meta_obj, rig_obj, rules)
    by_rule = {rule.bone_uid or rule.bone_name: rule for rule in rules if not rule.is_collection_block}
    specs = {entry["source_name"]: dict(entry) for entry in cache["specs"]}
    shape_settings = {}
    point_widget_lengths = point_widget_segment_lengths(meta_obj, rig_obj, rule_map)

    def current_spec(name, kind):
        spec = dict(specs[name])
        rule = by_rule[spec["rule_key"]]
        bone = meta_obj.data.bones[name]
        spec.update(head=bone.head_local.copy(), tail=bone.tail_local.copy(), shapes={})
        key = (spec["rule_key"], kind)
        if key not in shape_settings:
            scale = getattr(rule, f"{kind}_shape_uniform_scale")
            shape_settings[key] = dict(
                object=getattr(rule, f"{kind}_shape_object"),
                color=getattr(rule, f"{kind}_shape_color"),
                color_normal=tuple(getattr(rule, f"{kind}_shape_color_normal")),
                color_select=tuple(getattr(rule, f"{kind}_shape_color_select")),
                color_active=tuple(getattr(rule, f"{kind}_shape_color_active")),
                scale=(scale,)*3, rotation=tuple(getattr(rule, f"{kind}_shape_rotation")),
                translation_y_factor=getattr(rule, f"{kind}_shape_translation_y"))
        spec["shapes"][kind] = shape_settings[key]
        return spec

    changed_shapes = set()
    for step, bone in _m_mechanics.generation_items(rig_obj.pose.bones, .1, .7, "Updating Bone Shapes"):
        yield step
        raw = bone.get(_m_common.FAST_SHAPE_BINDING_KEY)
        if not raw:
            continue
        recipe = json.loads(raw)
        rule = by_rule[specs[recipe["source"]]["rule_key"]]
        keep_override = _m_operators.ik_target_keep_override(meta_obj, recipe, rule_map, "shapes")
        keep_shapes = _m_rules.keeps_rig_override(rule, "shapes") if keep_override is None else keep_override
        if keep_shapes:
            continue
        kind = recipe["kind"]
        if ((kind in {"fk", "ik"} and recipe["scale_factor"] == 3.0)
                or (kind == "spl" and recipe["scale_factor"] == 1.75)):
            # Legacy connector parents and spline endpoints had extra visual factors.
            recipe["scale_factor"] = 1.0
            raw = json.dumps(recipe)
            bone[_m_common.FAST_SHAPE_BINDING_KEY] = raw
        spec = current_spec(recipe["source"], kind)
        mode = recipe["mode"]
        if mode in {"ik_target", "spl_target", "spl_follow", "follow"}:
            transform = current_spec(recipe["transform_source"], "fk")
            if mode == "follow":
                spec["shapes"]["fk"] = transform["shapes"]["fk"]
                spec = _m_shapes.follow_ik_shape_spec(spec)
            elif mode == "spl_target":
                spec = _m_shapes.spline_target_shape_spec(spec, transform)
            else:
                spec = _m_shapes.ik_target_shape_spec(spec, transform, kind=kind)
        segment_length = point_widget_lengths.get(bone.name) if kind in {"tweak", "bb"} else None
        if fast_shape_matches(bone, spec, recipe, segment_length):
            continue
        if mode == "ik_target":
            bone.custom_shape_transform = None
            bone.use_custom_shape_bone_size = True
        _m_shapes.apply_custom_shape(bone, spec, kind, recipe["rotate_x"], segment_length=segment_length)
        _m_shapes.multiply_custom_shape_scale(bone, recipe["scale_factor"])
        if recipe.get("force_object"):
            bone.custom_shape = bpy.data.objects.get(recipe["force_object"])
        bone[_m_common.FAST_SHAPE_BINDING_KEY] = raw
        changed_shapes.add(bone.name)

    changed_shapes.update(_m_shapes.reconcile_fk_ik_widget_sizes(rig_obj, rule_map, kept_shape_names))
    _m_rig_model.resize_root_shape(rig_obj, meta_obj)

    bindings = json.loads(rig_obj.get(_m_common.FAST_CONSTRAINT_BINDINGS_KEY, "{}"))
    refresh_control_locks(meta_obj, rig_obj, rule_map, bindings)
    managed = json.loads(rig_obj.get(_m_common.RIG_META_CONSTRAINT_MAP_KEY, "{}"))
    targets = {name: _m_common.CTRL_PREFIX+spec["name"] for name, spec in specs.items() if spec["is_target"]}
    for step, (name, (source, kind)) in _m_mechanics.generation_items(bindings.items(), .7, .9, "Updating META constraints"):
        yield step
        if name in mapped_controls:
            continue
        rule = by_rule[specs[source]["rule_key"]]
        if _m_rules.keeps_rig_override(rule, "constraints"):
            continue
        bone = rig_obj.pose.bones.get(name)
        if bone is None:
            continue
        source_bone = meta_obj.pose.bones[source]
        # Changing Bézier keys/handles does not change a constraint's Action
        # pointer. Recopy only the Actions that need generated owner paths.
        refresh_action = any(_m_constraints.action_constraint_path_pairs(con, source_bone, bone) for con in source_bone.constraints)
        if not refresh_action:
            refresh_action = any(
                (con := bone.constraints.get(con_name)) is not None
                and con.type == con_type == "ACTION" and con.action and con.action.get(_m_common.CONSTRAINT_ACTION_COPY_KEY)
                for con_name, con_type in managed.get(name, ())
            )
        if not refresh_action and cache.get("constraints", {}).get(name) == fast_constraint_signature(meta_obj, rig_obj, source, name, managed):
            continue
        positions = []
        for con_name, con_type in managed.pop(name, []):
            con = bone.constraints.get(con_name)
            if con and con.type == con_type:
                positions.append(list(bone.constraints).index(con))
                bone.constraints.remove(con)
        _m_common.set_id_property(rig_obj, _m_common.RIG_META_CONSTRAINT_MAP_KEY, json.dumps(managed))
        before = len(bone.constraints)
        _m_constraints.copy_pose_constraints(meta_obj.pose.bones[source], bone, meta_obj, rig_obj, kind, specs, targets, copy_channels=False)
        if positions:
            for offset in range(len(bone.constraints)-before):
                bone.constraints.move(before+offset, min(positions[0]+offset, before+offset))
        managed = json.loads(rig_obj.get(_m_common.RIG_META_CONSTRAINT_MAP_KEY, "{}"))
        cache.setdefault("constraints", {})[name] = fast_constraint_signature(meta_obj, rig_obj, source, name, managed)
    _m_constraints.move_switch_parent_constraints_last(rig_obj)
    if bb_layout < 3:
        _m_bb_guidance.repair_position_anchors(
            rig_obj, _m_weights.rig_org_segment_map(rig_obj),
            _m_weights.rig_deform_segment_map(rig_obj), rule_map,
        )
        cache["bb_angle_layout"] = 3
    if tangent_layout == 2:
        # Only existing subdivided curve handles need this constraint. Their
        # bones, custom transforms, animation and hierarchy stay unchanged.
        _m_bb_guidance.configure_subdivide_handle_scale(rig_obj)
    cache["subdivide_tangent_layout"] = 4
    _m_constraints.prune_unused_constraint_actions()
    _m_common.set_id_property(rig_obj, "shot_rig_ik_cache_calculated", 0)
    for name in _m_constraints.adapt_cross_block_transform_constraints(
        meta_obj, rig_obj, rule_map, keep_manual=True,
    ):
        cache.setdefault("constraints", {})[name] = fast_constraint_signature(
            meta_obj, rig_obj, bindings[name][0], name, managed,
        )
    _m_common.set_id_property(rig_obj, "shot_rig_ik_cache_reused", cache["pole_count"])
    yield _m_mechanics.generation_step(.94, "Saving refreshed settings")
    cache["collection_titles"] = built_titles
    for rule in rules:
        if rule.is_collection_block and not rule.generated_ui_built_collection_title:
            rule.generated_ui_built_collection_title = built_titles.get(rule.collection_uid, "")
    _m_common.set_id_property(rig_obj, _m_common.FAST_RIG_CACHE_KEY, json.dumps(cache, separators=(",", ":")))
    _m_shapes.sync_generated_collection_colors(rules)
    _m_handlers.sync_inherited_rig_chain_names(rules, rig_obj)
    _m_storage.save_runtime_rules_to_rig(rig_obj, rules, meta_obj)
    _m_operators.sync_system_eyes(meta_obj, rig_obj, rules)
    _m_storage.save_bone_rules_to_meta(_m_common.get_props(context), meta_obj, force=True, sync_collections=False)
    _m_visibility.switch_to_object_mode(context)
    yield _m_mechanics.generation_step(.96, "Synchronizing META weights")
    weight_steps = _m_weights.iter_refresh_existing_def_weights(meta_obj, rig_obj, rules, rule_map)
    while True:
        try:
            next(weight_steps)
        except StopIteration as finished:
            weight_result = finished.value
            break
        yield _m_mechanics.generation_step(.96, "Synchronizing META weights")
    yield _m_mechanics.generation_step(.98, "Activating refreshed RIG")
    _m_visibility.select_active(context, rig_obj)
    bpy.ops.object.mode_set(mode="POSE")
    _m_pairing.show_pair_objects(meta_obj, rig_obj)
    if snap_plan:
        _m_common.IK_FK_VISIBILITY_CACHE.pop(rig_obj.as_pointer(), None)
        _m_visibility.update_ik_fk_collection_visibility(rig_obj)
    if _m_dynamics.CONFIG in rig_obj or any(_m_dynamics.tweak_dynamics.enabled(r) for r in rule_map.values()):
        _m_dynamics.configure(rig_obj, rule_map, refresh=True)
    return len(changed_shapes), weight_result

def rig_has_ik_calibration_cache(rig_obj):
    if rig_obj is None or 'shot_rig_ik_angle_cache' not in rig_obj:
        return False
    try:
        cache = json.loads(rig_obj['shot_rig_ik_angle_cache'])
    except (TypeError, ValueError):
        return False
    return isinstance(cache, dict) and all(
        isinstance(entry, dict) and isinstance(entry.get('signature'), str)
        and isinstance(entry.get('angle'), (int, float))
        and math.isfinite(entry['angle']) for entry in cache.values()
    )

def ik_calibration_signature(rig_obj, chain, constraint):
    """Fingerprint solver inputs and their local dependencies, excluding widgets."""
    pending = [f"{_m_common.IK_PREFIX}{name}" for name in chain]
    pending += [f"{_m_common.ORG_PREFIX}{name}" for name in chain]
    pending += [constraint.subtarget, constraint.pole_subtarget]
    seen = set()
    records = []
    while pending:
        name = pending.pop()
        if not name or name in seen:
            continue
        seen.add(name)
        pb = rig_obj.pose.bones.get(name)
        if pb is None:
            return None
        if pb.parent:
            pending.append(pb.parent.name)
        constraints = []
        for con in pb.constraints:
            values = {}
            for prop in con.bl_rna.properties:
                key = prop.identifier
                if key == 'rna_type' or (key == 'pole_angle' and con == constraint) or prop.is_readonly:
                    continue
                # Blender retains the last Custom Space object even after
                # switching a constraint back to Local or World space.
                if key in {'space_object', 'space_subtarget'} and 'CUSTOM' not in (con.owner_space, con.target_space):
                    continue
                value = getattr(con, key, None)
                if isinstance(value, bpy.types.ID):
                    if value != rig_obj:
                        return None  # External animated dependencies need full calibration.
                    values[key] = 'SELF'
                elif isinstance(value, (str, bool, int, float)):
                    values[key] = value
                elif getattr(prop, 'is_array', False):
                    values[key] = list(value)
            for key in ('subtarget', 'pole_subtarget'):
                target = getattr(con, key, '')
                if target:
                    pending.append(target)
            constraints.append(values)
        records.append((name, pb.parent.name if pb.parent else '',
                        [v for row in pb.bone.matrix_local for v in row],
                        pb.bone.length, pb.bone.inherit_scale, pb.bone.use_inherit_rotation,
                        pb.bone.use_connect, pb.bone.use_local_location,
                        [v for row in pb.matrix_basis for v in row],
                        [(key, getattr(pb, key)) for key in (
                            'lock_ik_x', 'lock_ik_y', 'lock_ik_z',
                            'use_ik_limit_x', 'use_ik_limit_y', 'use_ik_limit_z',
                            'ik_min_x', 'ik_max_x', 'ik_min_y', 'ik_max_y',
                            'ik_min_z', 'ik_max_z', 'ik_stiffness_x',
                            'ik_stiffness_y', 'ik_stiffness_z', 'ik_stretch')],
                        constraints))
    # Several chains can share large dependency trees. Store only their digest.
    inputs = (bpy.app.version, rig_obj.pose.ik_solver, sorted(records))
    digest = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    return 'pole-cache-v2:' + digest


def _ik_calibration_pose(context, rig, chain):
    """Include the evaluated solution: drivers and animated dependencies may vary."""
    context.view_layer.update()
    bones = rig.evaluated_get(context.evaluated_depsgraph_get()).pose.bones
    return [v for source in chain for row in bones[_m_common.IK_PREFIX + source].matrix for v in row]


def _reuse_calibration(context, rig, chain, constraint, signature, entry):
    if not signature or not isinstance(entry, dict) or entry.get('signature') != signature:
        return False
    angle, reference = entry.get('angle'), entry.get('solution')
    if (type(angle) not in (int, float) or not -math.pi - 1e-6 <= angle <= math.pi + 1e-6
            or not isinstance(reference, list) or len(reference) != 16 * len(chain)):
        return False
    constraint.pole_angle = angle
    actual = _ik_calibration_pose(context, rig, chain)
    return all(isinstance(a, float) and abs(a - b) <= 1e-6 for a, b in zip(reference, actual))

def allocate_segment_names(specs, prefix, count_getter, first_is_base=False):
    specs = list(specs)
    reserved_primary = {
        _m_common.generated_bone_name(prefix, spec["name"])
        for spec in specs
    }
    used = set()
    result = {}
    for spec in specs:
        count = max(1, int(count_getter(spec)))
        base_name = _m_common.generated_bone_name(prefix, spec["name"])
        names = []
        for index in range(count):
            candidate = (
                base_name
                if first_is_base and index == 0
                else (
                    _m_common.generated_bone_name(
                        prefix,
                        spec["name"],
                        f".{index:03d}",
                    )
                    if first_is_base
                    else _m_common.generated_segment_bone_name(
                        prefix,
                        spec["name"],
                        index,
                        count,
                    )
                )
            )
            unavailable = (
                candidate in used
                or (
                    candidate in reserved_primary
                    and candidate != base_name
                )
            )
            if unavailable:
                fallback_index = index if first_is_base else index + 1
                candidate = _m_common.generated_bone_name(
                    prefix,
                    spec["name"],
                    f"_Sub.{fallback_index:03d}",
                )
                while candidate in used or candidate in reserved_primary:
                    fallback_index += 1
                    candidate = _m_common.generated_bone_name(
                        prefix,
                        spec["name"],
                        f"_Sub.{fallback_index:03d}",
                    )
            used.add(candidate)
            names.append(candidate)
        result[spec["name"]] = names
    return result


def deform_segment_layout(specs):
    return allocate_segment_names(
        (spec for spec in specs if spec.get("use_deform") and not spec.get("use_mch_only")),
        _m_common.DEF_PREFIX,
        deform_segment_count,
    )


def deform_segment_count(spec):
    if not spec or not spec.get("use_deform"):
        return 0
    return max(1, int(spec.get("subdivide", 0)) + 1)


def build_rig_from_meta(context, meta_obj, rig_name, rules, existing_rig=None, reuse_ik_angles=False):
    """Synchronous API for scripts and background Blender."""
    saved = _m_animation.snapshot_animated_pose(existing_rig)
    rig = _m_mechanics.consume_generation_steps(iter_build_rig_from_meta(
        context, meta_obj, rig_name, rules, existing_rig, reuse_ik_angles,
        preserve_animation=saved is not None,
    ))
    _m_animation.restore_animated_pose(context, rig, saved)
    return rig

def iter_build_rig_from_meta(context, meta_obj, rig_name, rules, existing_rig=None, reuse_ik_angles=False,
                             specs=None, preserve_animation=False):
    yield _m_mechanics.generation_step(0.0, "Reading META bones")
    try:
        old_angles = json.loads(existing_rig.get('shot_rig_ik_angle_cache', '{}')) if existing_rig else {}
    except (TypeError, ValueError):
        old_angles = {}
    if not isinstance(old_angles, dict):
        old_angles = {}
    new_angles = {}
    reused_angles = 0
    calibrated_angles = 0
    preserved_rig_world = (
        existing_rig.matrix_world.copy()
        if existing_rig is not None and existing_rig.type == "ARMATURE"
        else Matrix.Identity(4)
    )
    if specs is None:
        specs = _m_rig_model.collect_meta_bones(context, meta_obj, rules)
    yield _m_mechanics.generation_step(.03, "Synchronizing META collections")
    _m_storage.sync_meta_bone_collections(meta_obj, rules)
    mch_only_specs = [
        spec for spec in specs
        if spec.get("use_mch_only")
    ]
    normal_specs = [
        spec for spec in specs
        if not spec["is_target"] and not spec.get("use_mch_only")
    ]
    target_specs = [spec for spec in specs if spec["is_target"]]
    org_specs = [
        spec for spec in specs
        if not spec.get("use_mch_only")
    ]
    deform_specs = [
        spec for spec in org_specs if spec["use_deform"]
    ]
    mechanism_specs = [
        spec for spec in normal_specs if spec["use_tweak"]
    ] + [
        spec
        for spec in target_specs
        if spec["use_tweak"]
    ]
    connector_specs = []
    spec_source_names = {spec["source_name"] for spec in org_specs}
    source_to_name = {spec["source_name"]: spec["name"] for spec in specs}
    spec_by_source = {spec["source_name"]: spec for spec in specs}
    ik_root_specs = {
        spec["source_name"]: spec
        for spec in normal_specs
        if spec["use_ik"] and spec["source_name"] == spec["ik_root_bone"]
    }
    spline_root_specs = {
        spec["source_name"]: spec
        for spec in normal_specs
        if spec.get("use_spline_ik")
        and spec["source_name"] == spec.get("spline_root_bone")
    }
    target_controller_by_source = {
        spec["source_name"]: f"{_m_common.CTRL_PREFIX}{spec['name']}"
        for spec in target_specs
    }
    meta_ctrl_owners = _m_simple_control_joints.individually_driven_bones(meta_obj)
    for rule in rules:
        if rule.enabled and rule.ik and rule.snap_mapping:
            meta_ctrl_owners.add(rule.snap_parent)
            if rule.fk and rule.snap_compensate:
                for link in (rule, *rule.snap_links):
                    meta_ctrl_owners.add(link.snap_controller)
                    if link.snap_source:
                        meta_ctrl_owners.add(link.snap_source)
    rig_ctrl_owners = _m_simple_control_joints.individually_driven_bones(existing_rig)
    if existing_rig is not None:
        rig_ctrl_owners.update(
            block.owner_bone for block in getattr(existing_rig, "shot_rig_retarget_rules", ())
            if block.owner_bone
        )
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    connector_parent_by_source = _m_rig_model.connector_child_map(meta_obj, rules)
    connector_specs = [
        spec
        for spec in normal_specs
        if spec["source_name"] in connector_parent_by_source
    ]
    ik_end_specs = _m_mechanics.ik_chain_end_specs(normal_specs)
    ik_successor_by_root = _m_mechanics.ik_successor_specs(normal_specs, ik_end_specs)
    ik_follow_by_source = _m_mechanics.ik_follow_specs(
        normal_specs,
        ik_end_specs,
        ik_successor_by_root,
    )
    target_fk_links = {
        target_controller_by_source[name]: consumers
        for name, consumers in _m_mechanics.target_fk_constraint_links(meta_obj, rule_map).items()
        if name in target_controller_by_source
    }
    follow_stretch_sources = {
        source_name
        for source_name, (
            root_source_name,
            _end_spec,
            _first_source_name,
        ) in ik_follow_by_source.items()
        if root_source_name in ik_root_specs
    }
    for (_build_step, (root_source_name, root_spec)) in _m_mechanics.generation_items(
        ik_root_specs.items(), 0.07, 0.079608, 'Creating bones',
    ):
        yield _build_step
        source_rule = next(
            (
                rule
                for rule in rules
                if rule.enabled
                and (rule.bone_uid or rule.bone_name)
                == (root_spec["rule_uid"] or root_source_name)
            ),
            None,
        )
        if source_rule is None:
            continue
        for source_name in _m_posing.stretch_follow_chain_names(
            meta_obj,
            source_rule,
            rules,
        ):
            follow_stretch_sources.add(source_name)
    stretch_sources = {
        spec["source_name"]
        for spec in normal_specs
        if spec["use_ik"] or spec["source_name"] in follow_stretch_sources
    }
    ik_parent_bones = {}
    ik_pole_bones = {}
    spline_controls_by_root = {}

    def fk_control_name(spec):
        return _m_common.generated_bone_name(_m_common.FK_PREFIX, spec["name"])

    def same_switched_rule_chain(spec, other_spec):
        return (
            spec
            and other_spec
            and spec.get("switch_direction")
            and other_spec.get("switch_direction")
            and spec.get("rule_uid")
            and spec.get("rule_uid") == other_spec.get("rule_uid")
        )

    switched_child_by_source = {}
    for (_build_step, spec) in _m_mechanics.generation_items(
        specs, 0.079608, 0.089216, 'Creating bones',
    ):
        yield _build_step
        if not spec.get("switch_direction"):
            continue
        children = [
            child_spec
            for child_spec in specs
            if (
                child_spec.get("parent") == spec["source_name"]
                and same_switched_rule_chain(spec, child_spec)
            )
        ]
        if len(children) == 1:
            switched_child_by_source[spec["source_name"]] = children[0]

    def switched_chain_outside_parent(spec):
        root_spec = spec
        while True:
            parent_spec = spec_by_source.get(root_spec.get("parent"))
            if not same_switched_rule_chain(root_spec, parent_spec):
                return root_spec.get("parent")
            root_spec = parent_spec

    def switched_parent_target_parent_name(spec):
        parent_spec = spec_by_source.get(spec.get("parent"))
        root_spec = parent_spec
        while root_spec:
            next_parent_spec = spec_by_source.get(root_spec.get("parent"))
            if not same_switched_rule_chain(root_spec, next_parent_spec):
                outside_parent = root_spec.get("parent")
                break
            root_spec = next_parent_spec
        else:
            outside_parent = spec.get("parent")

        if outside_parent in spec_source_names:
            return org_last_name(spec_by_source[outside_parent])
        return _m_common.ROOT_BONE_NAME

    def switched_generated_parent_name(spec, prefix, available_sources):
        child_spec = switched_child_by_source.get(spec["source_name"])
        if child_spec and child_spec["source_name"] in available_sources:
            if prefix == _m_common.FK_PREFIX:
                return fk_control_name(child_spec)
            return f"{prefix}{source_to_name[child_spec['source_name']]}"

        outside_parent = switched_chain_outside_parent(spec)
        if outside_parent in available_sources:
            if prefix == _m_common.FK_PREFIX:
                return fk_control_name(spec_by_source[outside_parent])
            return f"{prefix}{source_to_name[outside_parent]}"
        if prefix == _m_common.ORG_PREFIX and outside_parent in spec_source_names:
            return org_last_name(spec_by_source[outside_parent])
        root = _m_rig_model.generated_root_spec(spec, spec_by_source)
        if root["source_name"] in shared_roots and not outside_parent:
            return base_parent_targets[root["source_name"]]
        return _m_common.ROOT_BONE_NAME

    previous_driver_bone_map = {}
    previous_driver_alias_map = {}
    if existing_rig and existing_rig.type == "ARMATURE":
        rig_obj = existing_rig
        rig_data = rig_obj.data
        try:
            stored_driver_map = json.loads(
                str(rig_obj.get(_m_common.RIG_DRIVER_BONE_MAP_KEY, "{}"))
            )
        except (TypeError, ValueError, json.JSONDecodeError):
            stored_driver_map = {}
        if isinstance(stored_driver_map, dict):
            previous_driver_bone_map = {
                str(source_name): str(destination_name)
                for source_name, destination_name in stored_driver_map.items()
            }
        try:
            stored_alias_map = json.loads(
                str(rig_obj.get(_m_common.RIG_DRIVER_BONE_ALIAS_MAP_KEY, "{}"))
            )
        except (TypeError, ValueError, json.JSONDecodeError):
            stored_alias_map = {}
        if isinstance(stored_alias_map, dict):
            previous_driver_alias_map = {
                str(previous_name): str(destination_name)
                for previous_name, destination_name in stored_alias_map.items()
            }
        _m_visibility.activate_object(context, rig_obj)
        _m_mechanics.clear_generated_tweak_aim_drivers(rig_obj)
        _m_mechanics.clear_generated_ik_rotation_drivers(rig_obj)
        _m_bb_guidance.clear_drivers(rig_obj)
        bpy.ops.object.mode_set(mode="EDIT")
        for edit_bone in list(rig_data.edit_bones):
            rig_data.edit_bones.remove(edit_bone)
        bpy.ops.object.mode_set(mode="OBJECT")
        rig_data.name = f"{rig_name}_Data"
    else:
        rig_data = bpy.data.armatures.new(f"{rig_name}_Data")
        rig_obj = bpy.data.objects.new(rig_name, rig_data)
        _m_visibility.link_object_like_source(meta_obj, rig_obj)

    rig_obj.name = rig_name
    _m_common.set_id_property(rig_obj, _m_common.FAST_CONSTRAINT_BINDINGS_KEY, "{}")
    # A newly generated RIG starts at the world origin. Regeneration keeps the
    # existing object transform so meshes driven through an Armature modifier
    # (including clothes with a different parent) remain aligned with it.
    rig_obj.matrix_world = preserved_rig_world
    _m_common.set_id_property(rig_obj, "shot_rig_source", meta_obj.name)
    _m_common.set_id_property(rig_obj, _m_common.RIG_META_CONSTRAINT_MAP_KEY, "{}")
    for (_build_step, key) in _m_mechanics.generation_items(
        tuple(rig_obj.keys()), 0.089216, 0.098824, 'Creating bones',
    ):
        yield _build_step
        if str(key).startswith(
            ("shot_rig_parent_", "shot_rig_runtime_parent_config_")
        ):
            _m_common.delete_id_property(rig_obj, key)
    rig_data.display_type = "BBONE"

    _m_visibility.activate_object(context, rig_obj)
    bpy.ops.object.mode_set(mode="EDIT")

    edit_bones = rig_data.edit_bones
    deform_meta_names = {spec["source_name"] for spec in deform_specs}
    fk_meta_names = {spec["source_name"] for spec in normal_specs if spec["use_fk"]}
    ik_meta_names = {spec["source_name"] for spec in normal_specs if spec["use_ik"]}
    dynamic_helpers = {}
    tweak_by_point = {}
    tweak_start_by_spec = {}
    tweak_end_by_spec = {}
    tweak_points_by_spec = {}
    subdivide_mid_tweaks = {}
    mch_segments_by_spec = {}
    org_segments_by_spec = {}
    deform_segments_by_spec = {}
    bb_start_segments_by_spec = {}
    bb_end_segments_by_spec = {}
    collection_cache = {}
    # Build the complete hierarchy before assigning service collections.
    for (_build_step, folder) in _m_mechanics.generation_items(
        rules, 0.098824, 0.108431, 'Creating bones',
    ):
        yield _build_step
        if not folder.is_collection_block or not folder.local_enabled:
            continue
        ancestors = _m_blocks.collection_block_ancestors(folder, rules)
        if not all(item.local_enabled for item in ancestors):
            continue
        parent_name = ""
        for item in [*reversed(ancestors), folder]:
            _m_visibility.ensure_bone_collection(rig_data, item.collection_title, parent_name, collection_cache)
            parent_name = item.collection_title
    hidden_bone_names = set()
    remove_parent_bone_names = set()
    base_parent_targets = {}
    switched_parent_targets = {}
    switched_fk_parent_targets = {}

    def segment_point(spec, index, count):
        if count <= 1:
            return spec["head"].copy() if index <= 0 else spec["tail"].copy()
        factor = index / count
        return spec["head"].lerp(spec["tail"], factor)

    def segment_spec(spec, index, count):
        result = dict(spec)
        result["head"] = segment_point(spec, index, count)
        result["tail"] = segment_point(spec, index + 1, count)
        return result

    def deform_segment_names(spec, prefix=_m_common.DEF_PREFIX):
        if prefix == _m_common.DEF_PREFIX and spec["name"] in deform_segments_by_spec:
            return deform_segments_by_spec[spec["name"]]
        count = deform_segment_count(spec)
        return [
            _m_common.generated_segment_bone_name(prefix, spec["name"], index, count)
            for index in range(count)
        ]

    def org_segment_count(spec):
        return max(1, int(spec.get("subdivide", 0)) + 1) if spec else 1

    def org_segment_names(spec):
        if spec["name"] in org_segments_by_spec:
            return org_segments_by_spec[spec["name"]]
        base_name = _m_common.generated_bone_name(_m_common.ORG_PREFIX, spec["name"])
        count = org_segment_count(spec)
        return [
            base_name
            if index == 0
            else _m_common.generated_bone_name(
                _m_common.ORG_PREFIX,
                spec["name"],
                f".{index:03d}",
            )
            for index in range(count)
        ]

    org_segments_by_spec.update(
        allocate_segment_names(
            org_specs,
            _m_common.ORG_PREFIX,
            org_segment_count,
            first_is_base=True,
        )
    )
    _m_common.set_id_property(
        rig_obj,
        _m_common.RIG_ORG_SEGMENT_MAP_KEY,
        json.dumps(
            {
                spec["source_name"]: org_segments_by_spec.get(
                    spec["name"],
                    [],
                )
                for spec in org_specs
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    deform_segments_by_spec.update(deform_segment_layout(specs))
    _m_common.set_id_property(
        rig_obj,
        _m_common.RIG_DEFORM_SEGMENT_MAP_KEY,
        json.dumps(
            {
                spec["source_name"]: deform_segments_by_spec.get(
                    spec["name"],
                    [],
                )
                for spec in deform_specs
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    tweak_segment_specs = [
        spec for spec in org_specs
        if spec.get("use_tweak")
    ]
    mch_segments_by_spec.update(
        allocate_segment_names(
            tweak_segment_specs,
            _m_common.MCH_PREFIX,
            org_segment_count,
        )
    )
    handle_segment_specs = [
        spec for spec in deform_specs
        if spec["bbone_segments"] > 1
    ]
    bb_start_segments_by_spec.update(
        allocate_segment_names(
            handle_segment_specs,
            _m_common.BBSH_PREFIX,
            org_segment_count,
        )
    )
    bb_end_segments_by_spec.update(
        allocate_segment_names(
            handle_segment_specs,
            _m_common.BBEH_PREFIX,
            org_segment_count,
        )
    )

    def org_last_name(spec):
        names = org_segments_by_spec.get(spec["name"]) or org_segment_names(spec)
        return names[-1]

    def iter_switched_parent_targets():
        seen = set()
        for mapping in (
            base_parent_targets,
            switched_parent_targets,
        ):
            for source_name, target_parent_name in mapping.items():
                if not target_parent_name or target_parent_name in seen:
                    continue
                seen.add(target_parent_name)
                yield shared_roots.get(source_name, source_name), target_parent_name

    def assign_generated_bone(
        spec,
        bone_name,
        prefix,
        force_hidden=False,
        group_name=None,
        respect_hidden_source=True,
        inherit_average=True,
    ):
        if not bone_name:
            return
        if prefix == "MCH" and (mechanism := rig_data.bones.get(bone_name)) is not None:
            _m_common.set_id_property(mechanism, _m_visibility.MECHANISM_COLLECTION_SOURCE_KEY,
                                      spec["source_name"], overridable=False)
        if inherit_average and prefix in _m_common.USER_CONTROL_COLLECTION_PREFIXES:
            control = rig_data.bones.get(bone_name)
            if control is not None:
                # Normalize parent scale for animator controls, not for the
                # solvers and their transform-copy helpers.
                control.inherit_scale = "AVERAGE"
        if spec.get("remove_parent") and prefix != "DEF":
            remove_parent_bone_names.add(bone_name)
        parent_group = spec["collection_group"]
        group = (
            (spec.get("subcollection_group") or parent_group)
            if group_name is None
            else group_name
        )
        hidden = bool(
            force_hidden
            or (
                respect_hidden_source and spec.get("hide_controls", False)
                and prefix in _m_common.USER_CONTROL_COLLECTION_PREFIXES
            )
        )
        if hidden:
            _m_visibility.assign_bone_to_hidden_prefixed_collection(
                rig_data,
                bone_name,
                prefix,
                group,
                collection_cache,
                parent_group,
            )
            hidden_bone_names.add(bone_name)
        else:
            _m_visibility.assign_bone_to_prefixed_collection(
                rig_data,
                bone_name,
                prefix,
                group,
                collection_cache,
                parent_group,
            )

    _m_rig_model.make_root_bone(edit_bones, meta_obj)
    shared_roots = _m_rig_model.shared_root_owners(specs)

    def ensure_switch_parent_target(spec):
        owner = shared_roots.get(spec["source_name"])
        if owner:
            spec = spec_by_source[owner]
        target_parent_name = _m_rig_model.base_parent_control_name(spec["name"])
        if target_parent_name in edit_bones:
            return target_parent_name
        target_parent = _m_rig_model.make_point_bone(
            edit_bones,
            target_parent_name,
            spec["head"] if owner else _m_rig_model.generated_control_head_point(spec),
            spec,
            length_scale=1.0,
            rotate_for_tweak=False,
        )
        # A shared pivot stays at the common META head even for reversed
        # controls. A standalone pivot follows the generated control head.
        target_parent.use_deform = False
        if owner:
            target_parent["shot_rig_shared_root"] = True
        _m_rig_model.set_bbone_display_size(target_parent, _m_common.BBONE_SIZE_TGT)
        parent_name = switched_parent_target_parent_name(spec)
        _m_mechanics.set_parent(edit_bones, target_parent.name, parent_name, False)
        return target_parent.name

    def ensure_switch_fk_proxy(spec):
        """Create the original-direction parent used by retarget constraints."""
        proxy_name = _m_common.switched_control_bone_name(
            _m_common.MCH_PREFIX,
            spec["name"],
            True,
        )
        if proxy_name in edit_bones:
            return proxy_name
        proxy_bone = edit_bones.new(proxy_name)
        _m_shapes.copy_control_bone_transform(proxy_bone, spec, False)
        proxy_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(proxy_bone, _m_common.BBONE_SIZE_MCH)
        _m_mechanics.set_parent(
            edit_bones,
            proxy_bone.name,
            (
                base_parent_targets.get(spec["source_name"])
                or switched_parent_target_parent_name(spec)
            ),
            False,
        )
        return proxy_bone.name

    joint_sources = _m_rig_model.shared_endpoint_sources(specs)
    base_parent_sources = _m_rig_model.required_base_parent_sources(
        specs,
        spec_by_source,
        ik_root_specs,
        joint_sources,
    )
    for (_build_step, spec) in _m_mechanics.generation_items(
        specs, 0.108431, 0.118039, 'Creating bones',
    ):
        yield _build_step
        if spec["source_name"] not in base_parent_sources:
            continue
        base_parent_targets[spec["source_name"]] = (
            ensure_switch_parent_target(spec)
        )

    for (_build_step, spec) in _m_mechanics.generation_items(
        specs, 0.118039, 0.127647, 'Creating bones',
    ):
        yield _build_step
        if _m_rig_model.needs_switch_parent_target(spec, spec_by_source):
            parent_spec = spec_by_source.get(spec.get("parent"))
            switched_parent_targets[spec["source_name"]] = (
                ensure_switch_parent_target(parent_spec)
            )
        if _m_rig_model.needs_switch_fk_proxy(spec):
            if spec["source_name"] in joint_sources:
                base_parent_targets.setdefault(
                    spec["source_name"],
                    ensure_switch_parent_target(spec),
                )
            switched_fk_parent_targets[spec["source_name"]] = (
                ensure_switch_fk_proxy(spec)
            )

    def hierarchy_parent_target(spec):
        current = spec
        visited = set()
        while current and current["source_name"] not in visited:
            visited.add(current["source_name"])
            source_name = current["source_name"]
            target_name = (
                base_parent_targets.get(source_name)
                or switched_fk_parent_targets.get(source_name)
                or switched_parent_targets.get(source_name)
            )
            if target_name:
                return target_name
            current = spec_by_source.get(current.get("parent"))
        return _m_common.ROOT_BONE_NAME

    def deform_parent_name(spec):
        parent_source = spec["parent"]
        if parent_source in spec_source_names:
            if parent_source in deform_meta_names:
                parent_spec = spec_by_source.get(parent_source)
                return deform_segment_names(parent_spec, _m_common.DEF_PREFIX)[-1]
            # A Tweak-only root has no DEF. The first deforming descendant
            # of each such branch belongs to Root, not to an ORG helper.
            ancestor = parent_source
            while ancestor in spec_by_source and ancestor not in deform_meta_names:
                if ancestor in shared_roots:
                    return _m_common.ROOT_BONE_NAME
                ancestor = spec_by_source[ancestor]["parent"]
            return org_last_name(spec_by_source[parent_source])
        return _m_common.ROOT_BONE_NAME

    def spline_chain_for_root(root_source_name):
        root_spec = spline_root_specs.get(root_source_name)
        if not root_spec:
            return []
        source_rule = next(
            (
                rule
                for rule in rules
                if rule.enabled
                and (rule.bone_uid or rule.bone_name)
                == (root_spec["rule_uid"] or root_source_name)
            ),
            None,
        )
        chain = (
            _m_visibility.rule_ik_chain_names(meta_obj, source_rule, rules)
            if source_rule
            else [root_source_name]
        )
        return [
            source_name
            for source_name in chain
            if (
                source_name in spec_by_source
                and spec_by_source[source_name].get("use_spline_ik")
                and spec_by_source[source_name].get("spline_root_bone")
                == root_source_name
            )
        ]

    def spline_curve_layout(chain_specs, middle_count):
        if not chain_specs:
            return [], []
        path_points = [chain_specs[0]["head"].copy()]
        for chain_spec in chain_specs:
            count = org_segment_count(chain_spec)
            path_points.extend(
                segment_point(chain_spec, index, count)
                for index in range(1, count + 1)
            )
        control_count = max(2, int(middle_count) + 2)
        path_distances = [0.0]
        total_length = 0.0
        for index in range(1, len(path_points)):
            total_length += (
                path_points[index] - path_points[index - 1]
            ).length
            path_distances.append(total_length)
        if total_length <= 0.000001:
            controls = [
                path_points[0].copy()
                for _index in range(control_count)
            ]
            return controls, [
                (point.copy(), point.copy())
                for point in controls
            ]

        control_distances = [
            total_length * (index / (control_count - 1))
            for index in range(control_count)
        ]
        def point_at_distance(target_distance):
            segment_index = 1
            while (
                segment_index < len(path_distances) - 1
                and path_distances[segment_index] < target_distance
            ):
                segment_index += 1
            start_distance = path_distances[segment_index - 1]
            end_distance = path_distances[segment_index]
            factor = (target_distance - start_distance) / max(
                0.000001,
                end_distance - start_distance,
            )
            return path_points[segment_index - 1].lerp(
                path_points[segment_index],
                factor,
            )

        control_points = [
            point_at_distance(distance)
            for distance in control_distances
        ]
        start_direction = chain_specs[0]["tail"] - chain_specs[0]["head"]
        end_direction = chain_specs[-1]["tail"] - chain_specs[-1]["head"]
        handles = []
        for index, point in enumerate(control_points):
            previous_distance = (
                (point - control_points[index - 1]).length
                if index > 0
                else (control_points[1] - point).length
            )
            next_distance = (
                (control_points[index + 1] - point).length
                if index + 1 < len(control_points)
                else (point - control_points[index - 1]).length
            )
            if index == 0:
                tangent = start_direction.copy()
            elif index == len(control_points) - 1:
                tangent = end_direction.copy()
            else:
                tangent = control_points[index + 1] - control_points[index - 1]
            if tangent.length <= 0.000001:
                tangent = Vector((0.0, 1.0, 0.0))
            tangent.normalize()
            handles.append((
                point - tangent * (previous_distance / 3.0),
                point + tangent * (next_distance / 3.0),
            ))
        return control_points, handles

    spline_end_specs = {}
    for (_build_step, root_source_name) in _m_mechanics.generation_items(
        spline_root_specs, 0.127647, 0.137255, 'Creating bones',
    ):
        yield _build_step
        chain = spline_chain_for_root(root_source_name)
        if chain:
            end_spec = spec_by_source.get(chain[-1])
            if end_spec:
                spline_end_specs[root_source_name] = end_spec
    spline_successor_by_root = _m_mechanics.ik_successor_specs(
        normal_specs,
        spline_end_specs,
    )
    spline_follow_by_source = _m_mechanics.ik_follow_specs(
        normal_specs,
        spline_end_specs,
        spline_successor_by_root,
    )

    for (_build_step, spec) in _m_mechanics.generation_items(
        org_specs, 0.137255, 0.146863, 'Creating bones',
    ):
        yield _build_step
        count = org_segment_count(spec)
        source_indices = (
            list(reversed(range(count)))
            if spec["switch_direction"]
            else list(range(count))
        )
        names = org_segment_names(spec)
        previous_name = ""
        for chain_index, source_index in enumerate(source_indices):
            org_bone = edit_bones.new(names[chain_index])
            _m_shapes.copy_control_bone_transform(
                org_bone,
                segment_spec(spec, source_index, count),
                spec["switch_direction"],
            )
            org_bone.use_deform = False
            _m_rig_model.set_bbone_display_size(org_bone, _m_common.BBONE_SIZE_ORG)
            _m_shapes.disable_inherit_rotation_from_switched_parent(
                org_bone,
                spec,
                spec_by_source,
            )
            if previous_name:
                _m_mechanics.set_parent(
                    edit_bones,
                    org_bone.name,
                    previous_name,
                    True,
                )
            previous_name = org_bone.name
        org_segments_by_spec[spec["name"]] = [
            edit_bones[name].name for name in names
        ]

    parent_switch_bridges = {}
    for (_build_step, spec) in _m_mechanics.generation_items(
        org_specs, 0.146863, 0.156471, 'Creating bones',
    ):
        yield _build_step
        if spec.get("switch_parent_control_kind") != "BRIDGE":
            continue
        bridge_name = _m_rig_model.parent_switch_bridge_bone_name(spec["name"])
        bridge_bone = edit_bones.new(bridge_name)
        _m_shapes.copy_edit_bone_transform(bridge_bone, spec)
        bridge_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(bridge_bone, _m_common.BBONE_SIZE_MCH)
        parent_switch_bridges[spec["source_name"]] = bridge_name

    connector_bones = {}
    for (_build_step, spec) in _m_mechanics.generation_items(
        connector_specs, 0.156471, 0.166078, 'Creating bones',
    ):
        yield _build_step
        parent_spec = spec_by_source.get(spec["parent"])
        if parent_spec is None:
            continue
        bridge_name = _m_rig_model.connector_bone_name(spec["name"])
        bridge = edit_bones.new(bridge_name)
        bridge.head = parent_spec["tail"].copy()
        bridge.tail = spec["head"].copy()
        if (bridge.tail - bridge.head).length <= 0.000001:
            direction = spec["tail"] - spec["head"]
            if direction.length <= 0.000001:
                direction = Vector((0.0, 0.01, 0.0))
            bridge.tail = bridge.head + direction.normalized() * 0.01
        bridge.roll = spec["roll"]
        bridge.use_deform = False
        _m_rig_model.set_bbone_display_size(bridge, _m_common.BBONE_SIZE_ORG)
        _m_mechanics.set_parent(
            edit_bones,
            bridge.name,
            org_last_name(parent_spec),
            True,
        )
        connector_bones[spec["source_name"]] = bridge.name

    for (_build_step, spec) in _m_mechanics.generation_items(
        org_specs, 0.166078, 0.175686, 'Creating bones',
    ):
        yield _build_step
        connector_name = connector_bones.get(spec["source_name"])
        parent_switch_bridge = parent_switch_bridges.get(
            spec["source_name"]
        )
        if parent_switch_bridge:
            _m_mechanics.set_parent(
                edit_bones,
                f"{_m_common.ORG_PREFIX}{spec['name']}",
                parent_switch_bridge,
                False,
            )
            continue
        switched_parent_target = switched_parent_targets.get(
            spec["source_name"]
        )
        if switched_parent_target:
            _m_mechanics.set_parent(
                edit_bones,
                f"{_m_common.ORG_PREFIX}{spec['name']}",
                switched_parent_target,
                False,
            )
            continue
        org_parent_source = spec["parent"]
        if connector_name:
            follows_stretch = (
                spec["use_ik"]
                or spec["source_name"] in follow_stretch_sources
            )
            _m_mechanics.set_parent(
                edit_bones,
                f"{_m_common.ORG_PREFIX}{spec['name']}",
                connector_name,
                (
                    not follows_stretch
                    and not spec["switch_direction"]
                ),
            )
            continue
        if spec["switch_direction"]:
            _m_mechanics.set_parent(
                edit_bones,
                f"{_m_common.ORG_PREFIX}{spec['name']}",
                switched_generated_parent_name(
                    spec,
                    _m_common.ORG_PREFIX,
                    spec_source_names,
                ),
                False,
            )
            continue
        if org_parent_source in spec_source_names:
            # ORG bones driven by IK must stay structurally disconnected so
            # Stretch can be switched by overridable properties and drivers.
            # Other ORG bones were already generated disconnected here.
            org_connected = False
            _m_mechanics.set_parent(
                edit_bones,
                f"{_m_common.ORG_PREFIX}{spec['name']}",
                org_last_name(spec_by_source[org_parent_source]),
                org_connected and not spec["switch_direction"],
            )
        else:
            _m_mechanics.set_parent(
                edit_bones,
                f"{_m_common.ORG_PREFIX}{spec['name']}",
                hierarchy_parent_target(spec),
            )

    mch_only_sources = {
        spec["source_name"]
        for spec in mch_only_specs
    }
    for (_build_step, spec) in _m_mechanics.generation_items(
        mch_only_specs, 0.175686, 0.185294, 'Creating bones',
    ):
        yield _build_step
        mch_bone = edit_bones.new(f"{_m_common.MCH_PREFIX}{spec['name']}")
        _m_shapes.copy_edit_bone_transform(mch_bone, spec)
        mch_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(mch_bone, _m_common.BBONE_SIZE_MCH)
        if spec["parent"] in mch_only_sources:
            parent_name = f"{_m_common.MCH_PREFIX}{source_to_name[spec['parent']]}"
        elif spec["parent"] in spec_source_names:
            parent_name = org_last_name(spec_by_source[spec["parent"]])
        elif spec["source_name"] in shared_roots:
            parent_name = base_parent_targets[spec["source_name"]]
        else:
            parent_name = _m_common.ROOT_BONE_NAME
        if spec.get("switch_parent_control_kind") != "MCH":
            _m_mechanics.set_parent(
                edit_bones,
                mch_bone.name,
                parent_name,
            )

    def ensure_tweak_point(spec, point, name, parent_name, merged_name=None):
        key = _m_rig_model.point_key(point)
        if key in tweak_by_point:
            old_name = tweak_by_point[key]
            tweak_bone = edit_bones[old_name]
            if merged_name:
                tweak_bone.name = merged_name
                tweak_by_point[key] = tweak_bone.name
                _m_rig_model.remap_tweak_references(
                    old_name,
                    tweak_bone.name,
                    tweak_start_by_spec,
                    tweak_end_by_spec,
                    tweak_points_by_spec,
                    subdivide_mid_tweaks,
                )
            return tweak_bone
        tweak_bone = _m_rig_model.make_point_bone(
            edit_bones,
            name,
            point,
            spec,
            rotate_for_tweak=True,
        )
        _m_rig_model.set_bbone_display_size(tweak_bone, _m_common.BBONE_SIZE_TWEAK)
        _m_mechanics.set_parent(edit_bones, tweak_bone.name, parent_name)
        tweak_by_point[key] = tweak_bone.name
        return tweak_bone

    tweak_bridges = {
        spec["source_name"] for spec in mechanism_specs
        if spec["tweak_bridge"] and spec["parent"] in spec_by_source
        and not any(spec[key] for key in ("use_fk", "use_ik", "use_spline_ik", "is_target",
                                           "switch_direction", "remove_parent", "hide_controls"))
    }

    for (_build_step, spec) in _m_mechanics.generation_items(
        sorted(mechanism_specs, key=lambda item: item["source_name"] in tweak_bridges),
        0.185294, 0.194902, 'Creating bones',
    ):
        yield _build_step
        segment_count = org_segment_count(spec)
        segment_tweaks = []
        for point_index in range(segment_count + 1):
            point = segment_point(spec, point_index, segment_count)
            if point_index == 0:
                tweak_name = f"{_m_common.TWEAK_START_PREFIX}{spec['name']}"
                merged_name = f"{_m_common.TWEAK_MERGED_PREFIX}{spec['name']}"
            elif point_index == segment_count:
                tweak_name = f"{_m_common.TWEAK_END_PREFIX}{spec['name']}"
                merged_name = f"{_m_common.TWEAK_MERGED_PREFIX}{spec['name']}"
            else:
                tweak_name = _m_common.generated_bone_name(
                    _m_common.TWEAK_MERGED_PREFIX,
                    spec["name"],
                    f".{point_index:03d}",
                )
                merged_name = None
            tweak_bone = ensure_tweak_point(
                spec,
                point,
                tweak_name,
                org_segments_by_spec[spec["name"]][
                    max(0, point_index - 1)
                ],
                None if spec["source_name"] in tweak_bridges else merged_name,
            )
            segment_tweaks.append(tweak_bone.name)

        tweak_start_by_spec[spec["name"]] = segment_tweaks[0]
        tweak_end_by_spec[spec["name"]] = segment_tweaks[-1]
        tweak_points_by_spec[spec["name"]] = segment_tweaks

        segment_mch_names = []
        for segment_index in range(segment_count):
            mch_name = mch_segments_by_spec[spec["name"]][segment_index]
            mch_bone = edit_bones.new(mch_name)
            _m_shapes.copy_edit_bone_transform(
                mch_bone,
                segment_spec(spec, segment_index, segment_count),
            )
            mch_bone.use_deform = False
            _m_rig_model.set_bbone_display_size(mch_bone, _m_common.BBONE_SIZE_MCH)
            _m_mechanics.set_parent(
                edit_bones,
                mch_bone.name,
                org_segments_by_spec[spec["name"]][segment_index],
            )
            segment_mch_names.append(mch_bone.name)
        mch_segments_by_spec[spec["name"]] = segment_mch_names

    # A shared joint may have been allocated from the child first. Anchor
    # endpoints upstream before making that child depend on this MCH.
    for (_build_step, spec) in _m_mechanics.generation_items(
        mechanism_specs, 0.194902, 0.20451, 'Creating bones',
    ):
        yield _build_step
        points = tweak_points_by_spec.get(spec["name"], ())
        for index, org_name in enumerate(org_segments_by_spec[spec["name"]]):
            for point_name in points[index:index + 2]:
                point = edit_bones[point_name]
                ancestor = point.parent
                while ancestor is not None and ancestor.name != org_name:
                    ancestor = ancestor.parent
                if ancestor is not None and point.parent != ancestor:
                    _m_mechanics.set_parent(edit_bones, point_name, org_name, False)

    # All MCH segments must exist before wiring the downstream ORG bones.
    # Keep bridge/switch-parent targets intact and fall back to ORG when a
    # parent has no tweak mechanism. Never connect heads to a different tail.
    mch_by_org = {
        org_name: mch_name
        for spec in mechanism_specs
        for org_name, mch_name in zip(
            org_segments_by_spec.get(spec["name"], ()),
            mch_segments_by_spec.get(spec["name"], ()),
        )
    }
    org_by_mch = {mch: org for org, mch in mch_by_org.items()}
    # Use resolved Tweak names: coincident endpoints matter only if they
    # actually share a control used by a deforming bone.
    deforming_tweaks = {
        point_name
        for spec in deform_specs
        for point_name in tweak_points_by_spec.get(spec["name"], ())
    }
    hidden_tweak_bridge_starts = {}
    for spec in mechanism_specs:
        if (
            spec["only_children"] and spec["hide_controls"]
            and not any((spec["use_deform"], spec["is_target"], spec["use_ik"],
                         spec["use_spline_ik"], spec["switch_direction"], spec["subdivide"]))
        ):
            points = tweak_points_by_spec[spec["name"]]
            if points[0] in deforming_tweaks:
                hidden_tweak_bridge_starts[mch_segments_by_spec[spec["name"]][0]] = points[0]
    isolated_tweak_mch = set()
    tweak_only_sources = {
        spec["source_name"] for spec in mechanism_specs
        if not any(spec[key] for key in ("use_fk", "use_ik", "use_spline_ik", "is_target", "switch_direction"))
    }
    for (_build_step, spec) in _m_mechanics.generation_items(
        org_specs, 0.20451, 0.214118, 'Creating bones',
    ):
        yield _build_step
        for org_name in org_segments_by_spec.get(spec["name"], ()):
            org_bone = edit_bones[org_name]
            parent_name = org_bone.parent.name if org_bone.parent else ""
            if parent_name in mch_by_org:
                parent_spec = spec_by_source.get(spec["parent"])
                # Blender's Spline IK solver requires an uninterrupted ORG
                # chain. Inserting constrained MCH bones into that solver's
                # ancestry would make its own result depend on itself.
                internal_segment = parent_name in org_segments_by_spec[spec["name"]]
                same_spline_chain = spec.get("use_spline_ik") and (
                    internal_segment or (parent_spec and parent_spec.get("use_spline_ik")
                                         and parent_spec.get("rule_uid") == spec.get("rule_uid")))
                # Within a Tweak-only block, the ORG chain is the stable
                # reference for the shared joints. Parenting via the tweaked
                # MCH here would feed deformation back into later controls.
                same_tweak_only_chain = (
                    spec["source_name"] in tweak_only_sources
                    and spec["parent"] in tweak_only_sources
                    and spec["rule_uid"]
                    and parent_spec["rule_uid"] == spec["rule_uid"]
                    and parent_name in org_segments_by_spec[parent_spec["name"]]
                )
                if internal_segment or same_spline_chain or same_tweak_only_chain:
                    continue
                mch_name = mch_by_org[parent_name]
                connected = org_bone.use_connect and (
                    org_bone.head - edit_bones[mch_name].tail).length < 0.000001
                _m_mechanics.set_parent(edit_bones, org_name, mch_name, connected)
                shared_start = hidden_tweak_bridge_starts.get(mch_name)
                if (
                    shared_start
                    and not any((spec["use_fk"], spec["use_ik"], spec["use_spline_ik"],
                                 spec["is_target"], spec["remove_parent"]))
                    and any(
                        point_name != shared_start and edit_bones[point_name].parent == org_bone
                        for point_name in tweak_points_by_spec.get(spec["name"], ())
                    )
                ):
                    # This joint inherits the bridge through its ORG parent.
                    # A directly driven ORG may already replace that motion.
                    isolated_tweak_mch.add(mch_name)

    # A non-deforming connector can anchor a joint shared with a separate
    # deforming chain. Anchor the endpoint to its ORG, never to its own MCH
    # (which reads this Tweak). Keep the deforming chain's existing control name.
    deform_endpoints = {
        name for spec in deform_specs
        if (points := tweak_points_by_spec.get(spec["name"]))
        for name in (points[0], points[-1])
    }
    bridge_anchors = {}
    for source in sorted(tweak_bridges):
        spec = spec_by_source[source]
        points = tweak_points_by_spec[spec["name"]]
        if points[-1] in deform_endpoints and points[-1] != points[0]:
            bridge_anchors.setdefault(points[-1], set()).add(org_last_name(spec))
    if bridge_anchors:
        mch_inputs = {
            name: tuple(tweak_points_by_spec[spec["name"]][index:index + 2])
            for spec in mechanism_specs
            for index, name in enumerate(mch_segments_by_spec[spec["name"]])
        }

        def anchor_depends_on_joint(anchor, joint):
            pending, seen = [anchor], set()
            while pending:
                name = pending.pop()
                if name == joint:
                    return True
                if name in seen:
                    continue
                seen.add(name)
                parent = edit_bones[name].parent
                if parent:
                    pending.append(parent.name)
                pending.extend(mch_inputs.get(name, ()))
            return False

        for joint, anchors in bridge_anchors.items():
            if len(anchors) != 1:
                continue
            anchor = next(iter(anchors))
            if not anchor_depends_on_joint(anchor, joint):
                _m_mechanics.set_parent(edit_bones, joint, anchor)

    # Secondary controls ride on hidden interpolation carriers, never on the
    # stretch chain. Their local channels remain available for manual offsets.
    intermediate_tweak_carriers = []
    subdivide_curves = {}
    tweak_position_samples = {}
    primary_tweaks = {name for points in tweak_points_by_spec.values()
                      for name in (points[0], points[-1]) if points}
    carried_tweaks = set()
    for (_build_step, spec) in _m_mechanics.generation_items(
        mechanism_specs, 0.214118, 0.223725, 'Creating bones',
    ):
        yield _build_step
        points = tweak_points_by_spec.get(spec["name"], ())
        for index, tweak_name in enumerate(points[1:-1], 1):
            if tweak_name in primary_tweaks or tweak_name in carried_tweaks:
                continue
            start, end = edit_bones[points[0]], edit_bones[points[-1]]
            direction = end.head - start.head
            if direction.length < 1e-8:
                continue
            factor = index / (len(points) - 1)
            carrier = edit_bones.new(_m_common.generated_bone_name(_m_common.MCH_PREFIX, spec["name"], f"_Tweak.{index:03d}"))
            carrier.head = start.head.lerp(end.head, factor)
            carrier.tail = carrier.head + direction.normalized() * max(direction.length * .05, .001)
            # Give the secondary control a rest frame aimed along its source
            # bone. Primary control rotations must not define this frame.
            swing = Vector((0.0, 1.0, 0.0)).rotation_difference(direction.normalized())
            carrier.align_roll(swing @ Vector((0.0, 0.0, 1.0)))
            carrier.use_deform = False
            carrier["shot_rig_tweak_interpolation"] = True
            _m_rig_model.set_bbone_display_size(carrier, _m_common.BBONE_SIZE_MCH)
            _m_mechanics.set_parent(edit_bones, carrier.name, org_segments_by_spec[spec["name"]][0], False)
            tweak = edit_bones[tweak_name]
            tweak_length = tweak.length
            if spec["use_deform"] and spec["bbone_segments"] > 1 and spec["smooth_bb_angle"]:
                guide = subdivide_curves.get(spec["name"])
                if guide is None:
                    curve = edit_bones.new(_m_common.generated_bone_name(_m_common.MCH_PREFIX, spec["name"], "_TweakCurve"))
                    _m_shapes.copy_edit_bone_transform(curve, spec)
                    curve.use_deform = False
                    curve.bbone_segments = 32
                    curve["shot_rig_tweak_interpolation"] = True
                    _m_rig_model.set_bbone_display_size(curve, _m_common.BBONE_SIZE_MCH)
                    guide = (curve.name, [])
                    subdivide_curves[spec["name"]] = guide
                carrier.roll = spec["roll"]
                tweak.matrix = carrier.matrix.copy()
                tweak.length = tweak_length
                tweak["shot_rig_subdivide_curve"] = guide[0]
                guide[1].append((carrier.name, factor))
                if spec["use_fk"] or spec["use_ik"] or spec["use_spline_ik"]:
                    _m_mechanics.set_parent(edit_bones, tweak_name, carrier.name, False)
                    intermediate_tweak_carriers.append((spec["source_name"], carrier.name, "", tweak_name,
                                                        points[0], points[-1], factor, "", ""))
                    carried_tweaks.add(tweak_name)
                    continue
                # With no chain controller the unsplit guide cannot see manual
                # motion at interior joints. Reuse the independent aim samples
                # below, retaining the curve carrier and local animator rotation.
            aim = edit_bones.new(_m_common.generated_bone_name(_m_common.MCH_PREFIX, spec["name"], f"_TweakAim.{index:03d}"))
            aim.length = carrier.length
            aim.matrix = carrier.matrix.copy()
            aim.use_deform = False
            aim["shot_rig_tweak_interpolation"] = True
            aim["shot_rig_tweak_aim"] = True
            _m_rig_model.set_bbone_display_size(aim, _m_common.BBONE_SIZE_MCH)
            position = edit_bones.new(_m_common.generated_bone_name(_m_common.MCH_PREFIX, spec["name"], f"_TweakPoint.{index:03d}"))
            position.length = carrier.length
            position.matrix = carrier.matrix.copy()
            position.use_deform = False
            position["shot_rig_tweak_interpolation"] = True
            position["shot_rig_tweak_position"] = True
            _m_rig_model.set_bbone_display_size(position, _m_common.BBONE_SIZE_MCH)
            _m_mechanics.set_parent(edit_bones, position.name, carrier.name, False)
            _m_mechanics.set_parent(edit_bones, aim.name, position.name, False)
            tweak.matrix = carrier.matrix.copy()
            tweak.length = tweak_length
            tweak["shot_rig_tweak_aim_target"] = aim.name
            tweak_position_samples[tweak_name] = position.name
            _m_mechanics.set_parent(edit_bones, tweak_name, carrier.name, False)
            intermediate_tweak_carriers.append((spec["source_name"], carrier.name, aim.name, tweak_name,
                                                points[0], points[-1], factor, points[index - 1], points[index + 1]))
            carried_tweaks.add(tweak_name)

    forward_frames = {}
    for (_build_step, spec) in _m_mechanics.generation_items(
        deform_specs, 0.223725, 0.233333, 'Creating bones',
    ):
        yield _build_step
        segment_count = deform_segment_count(spec)
        previous_def_name = ""
        reversed_branch = (
            spec["switch_direction"] and not spec["use_tweak"]
            and _m_rig_model.generated_root_spec(spec, spec_by_source)["source_name"] in shared_roots
        )
        for segment_index in range(segment_count):
            current_spec = segment_spec(spec, segment_index, segment_count)
            def_bone = edit_bones.new(
                deform_segment_names(spec, _m_common.DEF_PREFIX)[segment_index]
            )
            _m_shapes.copy_edit_bone_transform(def_bone, current_spec)
            def_bone.use_deform = True
            def_bone.bbone_segments = spec["bbone_segments"]
            _m_rig_model.set_bbone_display_size(def_bone, _m_common.BBONE_SIZE_DEF)

            parent_name = previous_def_name or deform_parent_name(spec)
            # Only subdivisions of the same source are welded. At a META
            # joint the child must be free to follow its own posed transform.
            use_connect = bool(previous_def_name)
            if use_connect:
                parent = edit_bones.get(parent_name)
                use_connect = (
                    parent is not None
                    and (def_bone.head - parent.tail).length_squared <= 1e-12
                )
            _m_mechanics.set_parent(
                edit_bones,
                def_bone.name,
                parent_name,
                use_connect,
            )
            previous_def_name = def_bone.name

            if reversed_branch:
                # DEF stays under Root. A forward rest frame on the reversed
                # ORG captures the joint's motion as well as local FK rotation.
                frame = edit_bones.new("MCH-SD-" + def_bone.name)
                _m_shapes.copy_edit_bone_transform(frame, current_spec)
                frame.use_deform = False
                frame.parent = edit_bones[org_segment_names(spec)[-1 - segment_index]]
                forward_frames[def_bone.name] = (spec, frame.name)

            if spec["bbone_segments"] > 1:
                start_handle = _m_rig_model.make_point_bone(
                    edit_bones,
                    bb_start_segments_by_spec[spec["name"]][segment_index],
                    current_spec["head"],
                    current_spec,
                )
                start_handle.use_deform = False
                _m_rig_model.set_bbone_display_size(start_handle, _m_common.BBONE_SIZE_BB)
                _m_mechanics.set_parent(
                    edit_bones,
                    start_handle.name,
                    org_segments_by_spec[spec["name"]][segment_index],
                )

                end_handle = _m_rig_model.make_point_bone(
                    edit_bones,
                    bb_end_segments_by_spec[spec["name"]][segment_index],
                    current_spec["tail"],
                    current_spec,
                )
                end_handle.use_deform = False
                _m_rig_model.set_bbone_display_size(end_handle, _m_common.BBONE_SIZE_BB)
                _m_mechanics.set_parent(
                    edit_bones,
                    end_handle.name,
                    org_segments_by_spec[spec["name"]][segment_index],
                )
                if spec["smooth_bb_angle"]:
                    points = tweak_points_by_spec.get(spec["name"], ())
                    for handle, index in ((start_handle, segment_index), (end_handle, segment_index + 1)):
                        joint = edit_bones[points[index]] if points else None
                        if joint and joint.get("shot_rig_subdivide_curve"):
                            # The sampled rotation lives in the Tweak's parent,
                            # not in its local rotation channels. Inherit it.
                            _m_mechanics.set_parent(edit_bones, handle.name, joint.name)
                            handle["shot_rig_subdivide_curve_handle"] = True
                        else:
                            handle.use_local_location = False
                            handle.use_inherit_rotation = False

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.233333, 0.242941, 'Creating bones',
    ):
        yield _build_step
        if not spec["use_fk"]:
            continue

        fk_bone = edit_bones.new(fk_control_name(spec))
        _m_shapes.copy_control_bone_transform(
            fk_bone,
            spec,
            spec["switch_direction"],
        )
        fk_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(fk_bone, _m_common.BBONE_SIZE_FK)
        _m_shapes.disable_inherit_rotation_from_switched_parent(
            fk_bone,
            spec,
            spec_by_source,
        )

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.242941, 0.252549, 'Creating bones',
    ):
        yield _build_step
        if not spec["use_fk"]:
            continue

        fk_bone = edit_bones.get(fk_control_name(spec))
        if fk_bone is None:
            continue
        parent_spec = spec_by_source.get(spec["parent"])
        if spec.get("switch_parent"):
            continue
        switched_parent_target = (
            switched_fk_parent_targets.get(spec["source_name"])
            or switched_parent_targets.get(spec["source_name"])
        )
        if switched_parent_target:
            _m_mechanics.set_parent(
                edit_bones,
                fk_bone.name,
                switched_parent_target,
                False,
            )
            continue
        if spec["switch_direction"]:
            _m_mechanics.set_parent(
                edit_bones,
                fk_bone.name,
                switched_generated_parent_name(
                    spec,
                    _m_common.FK_PREFIX,
                    fk_meta_names,
                ),
                False,
            )
        elif (
            spec["parent"] in fk_meta_names
            and parent_spec
            and parent_spec.get("rule_uid") == spec.get("rule_uid")
        ):
            _m_mechanics.set_parent(
                edit_bones,
                fk_bone.name,
                fk_control_name(spec_by_source[spec["parent"]]),
                False,
            )
        elif spec["parent"] in spec_source_names:
            # Crossing a Bone Block boundary must follow the evaluated ORG
            # result of the parent block. Parenting to its FK control would
            # ignore the upstream IK/SPL state.
            _m_mechanics.set_parent(
                edit_bones,
                fk_bone.name,
                org_last_name(spec_by_source[spec["parent"]]),
                False,
            )
        else:
            _m_mechanics.set_parent(
                edit_bones,
                fk_bone.name,
                hierarchy_parent_target(spec),
            )

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.252549, 0.262157, 'Creating bones',
    ):
        yield _build_step
        if not spec["use_fk"] or not spec["use_damped_track"]:
            continue

        # An unparented identity transform carries the simulated pose delta.
        # Neither the FK inputs nor the DEF hierarchy depend on a child.
        helper = edit_bones.new("MCH-DYN-" + spec["name"])
        helper.head, helper.tail = (0., 0., 0.), (0., .05, 0.)
        helper.use_deform = False
        helper["shot_rig_dynamic_input"] = fk_control_name(spec)
        _m_rig_model.set_bbone_display_size(helper, _m_common.BBONE_SIZE_MCH)
        dynamic_helpers[spec["source_name"]] = helper.name

    for (_build_step, (root_source_name, root_spec)) in _m_mechanics.generation_items(
        ik_root_specs.items(), 0.262157, 0.271765, 'Creating bones',
    ):
        yield _build_step
        parent_bone = edit_bones.new(_m_common.ik_parent_bone_name(root_spec["name"]))
        _m_shapes.copy_control_bone_transform(
            parent_bone,
            root_spec,
            root_spec["switch_direction"],
        )
        parent_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(parent_bone, _m_common.BBONE_SIZE_IK)
        if root_spec["switch_direction"]:
            outside_parent = switched_chain_outside_parent(root_spec)
            generated_parent_name = (
                org_last_name(spec_by_source[outside_parent])
                if outside_parent in spec_source_names
                else _m_common.ROOT_BONE_NAME
            )
        else:
            generated_parent_name = (
                org_last_name(spec_by_source[root_spec["parent"]])
                if root_spec["parent"] in spec_source_names
                else hierarchy_parent_target(root_spec)
            )
        _m_mechanics.set_parent(
            edit_bones,
            parent_bone.name,
            generated_parent_name,
        )
        ik_parent_bones[root_source_name] = parent_bone.name

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.271765, 0.281373, 'Creating bones',
    ):
        yield _build_step
        if not spec["use_ik"]:
            continue

        ik_bone = edit_bones.new(f"{_m_common.IK_PREFIX}{spec['name']}")
        _m_shapes.copy_control_bone_transform(
            ik_bone,
            spec,
            spec["switch_direction"],
        )
        ik_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(ik_bone, _m_common.BBONE_SIZE_IK)
        _m_shapes.disable_inherit_rotation_from_switched_parent(
            ik_bone,
            spec,
            spec_by_source,
        )
        if spec["source_name"] == spec["ik_root_bone"]:
            ik_bone.use_inherit_rotation = False

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.281373, 0.29098, 'Creating bones',
    ):
        yield _build_step
        if not spec["use_ik"]:
            continue

        ik_bone = edit_bones.get(f"{_m_common.IK_PREFIX}{spec['name']}")
        if ik_bone is None:
            continue
        parent_spec = spec_by_source.get(spec["parent"])
        if spec["switch_direction"]:
            _m_mechanics.set_parent(
                edit_bones,
                ik_bone.name,
                switched_generated_parent_name(
                    spec,
                    _m_common.IK_PREFIX,
                    ik_meta_names,
                )
                if spec["source_name"] != spec["ik_root_bone"]
                else ik_parent_bones.get(spec["ik_root_bone"], _m_common.ROOT_BONE_NAME),
                False,
            )
        elif (
            spec["parent"] in ik_meta_names
            and parent_spec
            and parent_spec["ik_root_bone"] == spec["ik_root_bone"]
        ):
            _m_mechanics.set_parent(
                edit_bones,
                ik_bone.name,
                f"{_m_common.IK_PREFIX}{source_to_name[spec['parent']]}",
            )
        else:
            _m_mechanics.set_parent(
                edit_bones,
                ik_bone.name,
                ik_parent_bones.get(spec["ik_root_bone"], _m_common.ROOT_BONE_NAME),
            )

    for (_build_step, spec) in _m_mechanics.generation_items(
        target_specs, 0.29098, 0.300588, 'Creating bones',
    ):
        yield _build_step
        target_name = target_controller_by_source[spec["source_name"]]
        target_bone = edit_bones.new(target_name)
        _m_shapes.copy_control_bone_transform(
            target_bone,
            spec,
            spec["switch_direction"],
        )
        target_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(target_bone, _m_common.BBONE_SIZE_TGT)
        _m_shapes.disable_inherit_rotation_from_switched_parent(
            target_bone,
            spec,
            spec_by_source,
        )
        target_parent_name = switched_parent_targets.get(
            spec["source_name"],
            (
                org_last_name(spec_by_source[spec["parent"]])
                if spec["parent"] in spec_source_names
                else hierarchy_parent_target(spec)
            ),
        )
        if not spec.get("switch_parent"):
            _m_mechanics.set_parent(edit_bones, target_bone.name, target_parent_name)

    protected_ctrl_sources = {
        source for source, name in target_controller_by_source.items()
        if source in meta_ctrl_owners or name in rig_ctrl_owners or name in target_fk_links
        or _m_rules.keeps_rig_override(rule_map[source], "constraints")
        or _m_rules.keeps_rig_override(rule_map[source], "shapes")
    }
    shared_ctrl_sources, ctrl_joint_followers, ctrl_joint_widgets = _m_simple_control_joints.share_joints(
        edit_bones, specs, target_controller_by_source, tweak_points_by_spec, protected_ctrl_sources,
    )
    if shared_ctrl_sources:
        _m_common.set_id_property(
            rig_obj, _m_simple_control_joints.SOURCES_KEY, json.dumps(sorted(shared_ctrl_sources)),
        )
    else:
        _m_common.delete_id_property(rig_obj, _m_simple_control_joints.SOURCES_KEY)

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.300588, 0.310196, 'Creating bones',
    ):
        yield _build_step
        connector_parent_source = connector_parent_by_source.get(
            spec["source_name"]
        )
        target_parent_name = target_controller_by_source.get(
            connector_parent_source or spec["parent"]
        )
        if not target_parent_name:
            continue

        if spec["use_fk"]:
            _m_mechanics.set_parent(
                edit_bones,
                fk_control_name(spec),
                target_parent_name,
            )

        ik_parent_name = ik_parent_bones.get(spec["source_name"])
        if ik_parent_name:
            _m_mechanics.set_parent(
                edit_bones,
                ik_parent_name,
                target_parent_name,
            )

    for (_build_step, (root_source_name, spec)) in _m_mechanics.generation_items(
        ik_end_specs.items(), 0.310196, 0.319804, 'Creating bones',
    ):
        yield _build_step
        root_spec = spec_by_source.get(spec["ik_root_bone"], spec)
        successor_spec = ik_successor_by_root.get(root_source_name)
        if successor_spec:
            target_bone = edit_bones.new(
                _m_common.ik_target_bone_name(spec["name"])
            )
            _m_shapes.copy_control_bone_transform(
                target_bone,
                successor_spec,
                root_spec["switch_direction"],
            )
        else:
            target_bone = _m_rig_model.make_point_bone(
                edit_bones,
                _m_common.ik_target_bone_name(spec["name"]),
                spec["tail"],
                spec,
                length_scale=1.0,
            )
            target_direction = spec["tail"] - spec["head"]
            parent_length = (root_spec["tail"] - root_spec["head"]).length
            if target_direction.length_squared > 0.000001:
                target_bone.tail = (
                    target_bone.head
                    + target_direction.normalized() * max(parent_length, 0.01)
                )
            if root_spec["switch_direction"]:
                _m_rig_model.reverse_edit_bone_direction(target_bone)
        target_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(target_bone, _m_common.BBONE_SIZE_IK)
        _m_mechanics.set_parent(edit_bones, target_bone.name, _m_common.ROOT_BONE_NAME)

        chain_source_names = _m_rig_model.bone_chain_from_root_to_end(
            meta_obj,
            root_source_name,
            spec["source_name"],
        )
        chain_specs = [
            spec_by_source[source_name]
            for source_name in chain_source_names
            if source_name in spec_by_source
        ]
        pole_position = _m_mechanics.automatic_ik_pole_position(chain_specs)
        if pole_position is None and len(chain_specs) == 2:
            pole_position = _m_mixamo.seed_straight_limb(
                meta_obj, chain_specs,
                edit_bones[_m_common.IK_PREFIX + chain_specs[0]["name"]],
                edit_bones[_m_common.IK_PREFIX + chain_specs[1]["name"]],
            )
        if pole_position is None:
            raise RuntimeError(
                f"IK chain '{root_source_name}' has no usable bend plane."
            )

        pole_name = _m_common.automatic_ik_pole_bone_name(
            root_spec["name"],
            root_spec.get("block_label", ""),
        )
        pole_bone = edit_bones.new(pole_name)
        pole_length = max(
            (root_spec["tail"] - root_spec["head"]).length * 0.25,
            0.01,
        )
        pole_bone.head = pole_position
        pole_bone.tail = pole_position + Vector((0.0, pole_length, 0.0))
        pole_bone.roll = 0.0
        pole_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(pole_bone, _m_common.BBONE_SIZE_IK)
        _m_mechanics.set_parent(
            edit_bones,
            pole_bone.name,
            hierarchy_parent_target(root_spec),
        )
        ik_pole_bones[root_source_name] = pole_bone.name

    # Clone the solver input chain without changing the existing IK hierarchy.
    # It supplies the position-only pose for the zero endpoint of the blend.
    ik_position_bones = {}
    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.319804, 0.319804, 'Creating IK rotation mechanisms',
    ):
        yield _build_step
        if not spec["use_ik"]:
            continue
        name = f"{_m_common.IK_PREFIX}{spec['name']}"
        original = edit_bones[name]
        clone = edit_bones.new(f"{_m_common.MCH_IK_POSITION_PREFIX}{spec['name']}")
        clone.head, clone.tail, clone.roll = original.head, original.tail, original.roll
        clone.use_deform = False
        clone.use_inherit_rotation = original.use_inherit_rotation
        clone.inherit_scale = original.inherit_scale
        _m_rig_model.set_bbone_display_size(clone, _m_common.BBONE_SIZE_MCH)
        ik_position_bones[name] = clone.name
    for name, clone in ik_position_bones.items():
        original = edit_bones[name]
        if original.parent:
            parent_name = original.parent.name
            _m_mechanics.set_parent(edit_bones, clone, ik_position_bones.get(parent_name, parent_name), original.use_connect)

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.319804, 0.329412, 'Creating bones',
    ):
        yield _build_step
        follow_data = ik_follow_by_source.get(spec["source_name"])
        if not follow_data:
            continue

        _root_source_name, end_spec, first_source_name = follow_data
        if spec["source_name"] == first_source_name:
            continue

        follow_bone = edit_bones.new(f"{_m_common.IK_PREFIX}{spec['name']}")
        _m_shapes.copy_control_bone_transform(
            follow_bone,
            spec,
            spec["switch_direction"],
        )
        follow_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(follow_bone, _m_common.BBONE_SIZE_IK)
        _m_shapes.disable_inherit_rotation_from_switched_parent(
            follow_bone,
            spec,
            spec_by_source,
        )

        if spec["parent"] == first_source_name:
            parent_name = _m_common.ik_target_bone_name(end_spec["name"])
        else:
            parent_spec = spec_by_source.get(spec["parent"])
            parent_name = (
                f"{_m_common.IK_PREFIX}{parent_spec['name']}"
                if parent_spec
                else _m_common.ik_target_bone_name(end_spec["name"])
            )
        _m_mechanics.set_parent(
            edit_bones,
            follow_bone.name,
            parent_name,
        )

    for (_build_step, (root_source_name, root_spec)) in _m_mechanics.generation_items(
        spline_root_specs.items(), 0.329412, 0.348627, 'Creating bones',
    ):
        yield _build_step
        chain = spline_chain_for_root(root_source_name)
        chain_specs = [
            spec_by_source[source_name]
            for source_name in chain
            if source_name in spec_by_source
        ]
        if not chain_specs:
            continue
        points, bezier_handles = spline_curve_layout(
            chain_specs,
            root_spec.get("spline_control_count", 0),
        )
        successor_spec = spline_successor_by_root.get(root_source_name)
        control_names = []
        for point_index, point in enumerate(points):
            control_name = _m_common.spline_control_bone_name(
                root_spec["name"],
                point_index,
                len(points),
            )
            if point_index == len(points) - 1 and successor_spec:
                control_bone = edit_bones.new(control_name)
                _m_shapes.copy_control_bone_transform(
                    control_bone,
                    successor_spec,
                    root_spec["switch_direction"],
                )
                direction = control_bone.tail - control_bone.head
                control_bone.head = point
                control_bone.tail = point + direction
            else:
                control_bone = _m_rig_model.make_point_bone(
                    edit_bones,
                    control_name,
                    point,
                    root_spec,
                    length_scale=0.35,
                    rotate_for_tweak=True,
                )
            control_bone.use_deform = False
            _m_rig_model.set_bbone_display_size(control_bone, _m_common.BBONE_SIZE_IK)
            _m_mechanics.set_parent(
                edit_bones,
                control_bone.name,
                hierarchy_parent_target(root_spec),
            )
            control_names.append(control_bone.name)
        spline_controls_by_root[root_source_name] = {
            "chain": chain,
            "controls": control_names,
            "points": [point.copy() for point in points],
            "bezier_handles": [
                (left.copy(), right.copy())
                for left, right in bezier_handles
            ],
            "successor": successor_spec,
        }

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.348627, 0.358235, 'Creating bones',
    ):
        yield _build_step
        follow_data = spline_follow_by_source.get(spec["source_name"])
        if not follow_data:
            continue

        root_source_name, _end_spec, first_source_name = follow_data
        spline_data = spline_controls_by_root.get(root_source_name)
        if not spline_data:
            continue

        follow_bone = edit_bones.new(f"{_m_common.SPL_PREFIX}{spec['name']}")
        _m_shapes.copy_control_bone_transform(
            follow_bone,
            spec,
            spec["switch_direction"],
        )
        follow_bone.use_deform = False
        _m_rig_model.set_bbone_display_size(follow_bone, _m_common.BBONE_SIZE_FK)
        _m_shapes.disable_inherit_rotation_from_switched_parent(
            follow_bone,
            spec,
            spec_by_source,
        )
        if spec["source_name"] == first_source_name:
            parent_name = spline_data["controls"][-1]
        else:
            parent_spec = spec_by_source.get(spec["parent"])
            parent_name = (
                f"{_m_common.SPL_PREFIX}{parent_spec['name']}"
                if parent_spec
                else spline_data["controls"][-1]
            )
        _m_mechanics.set_parent(
            edit_bones,
            follow_bone.name,
            parent_name,
            False,
        )

    bpy.ops.object.mode_set(mode="OBJECT")
    _m_visibility.remove_generated_spline_curves(rig_obj)
    spline_curve_by_root = {}
    for (_build_step, (root_source_name, spline_data)) in _m_mechanics.generation_items(
        spline_controls_by_root.items(), 0.358235, 0.367843, 'Creating bones',
    ):
        yield _build_step
        curve_obj = _m_visibility.make_spline_curve_object(
            context,
            rig_obj,
            root_source_name,
            spline_data["points"],
            spline_data["controls"],
            range(len(spline_data["controls"])),
            spline_data["bezier_handles"],
        )
        spline_curve_by_root[root_source_name] = curve_obj

    _m_visibility.assign_bone_to_collection(
        rig_data,
        _m_common.ROOT_BONE_NAME,
        _m_common.ROOT_BONE_NAME,
        cache=collection_cache,
    )
    rig_data.bones[_m_common.ROOT_BONE_NAME].inherit_scale = "AVERAGE"

    for (_build_step, (source_name, target_parent_name)) in _m_mechanics.generation_items(
        iter_switched_parent_targets(), 0.367843, 0.377451, 'Creating bones',
    ):
        yield _build_step
        spec = spec_by_source.get(source_name)
        if spec:
            assign_generated_bone(spec, target_parent_name, "CTRL")

    for (_build_step, (source_name, proxy_name)) in _m_mechanics.generation_items(
        switched_fk_parent_targets.items(), 0.377451, 0.387059, 'Creating bones',
    ):
        yield _build_step
        spec = spec_by_source.get(source_name)
        if spec:
            assign_generated_bone(
                spec,
                proxy_name,
                "MCH",
                force_hidden=True,
            )

    for (_build_step, (source_name, carrier_name, aim_name, tweak_name, *_points)) in _m_mechanics.generation_items(
        intermediate_tweak_carriers, 0.387059, 0.396667, 'Creating bones',
    ):
        yield _build_step
        assign_generated_bone(spec_by_source[source_name], carrier_name, "MCH", force_hidden=True)
        if aim_name:
            assign_generated_bone(spec_by_source[source_name], aim_name, "MCH", force_hidden=True)
            assign_generated_bone(spec_by_source[source_name], tweak_position_samples[tweak_name], "MCH", force_hidden=True)

    def bind_def_to_org(spec, bone, segment_index):
        frame = forward_frames.get(bone.name)
        target = frame[1] if frame else org_segment_names(spec)[segment_index]
        constraint = _m_mechanics.add_copy_transforms_constraint(bone, rig_obj, target)
        constraint.name = "ORG Copy Transforms"
        if spec["switch_direction"] and not frame:
            constraint.target_space = "LOCAL_OWNER_ORIENT"
            constraint.owner_space = "LOCAL"

    for spec, frame_name in forward_frames.values():
        assign_generated_bone(spec, frame_name, "MCH", force_hidden=True)

    for spec in mechanism_specs:
        if guide := subdivide_curves.get(spec["name"]):
            assign_generated_bone(spec, guide[0], "MCH", force_hidden=True)

    for (_build_step, spec) in _m_mechanics.generation_items(
        connector_specs, 0.396667, 0.406275, 'Creating bones',
    ):
        yield _build_step
        connector_name = connector_bones.get(spec["source_name"])
        if not connector_name:
            continue
        assign_generated_bone(spec, connector_name, "ORG")

    for (_build_step, spec) in _m_mechanics.generation_items(
        mch_only_specs, 0.406275, 0.415882, 'Creating bones',
    ):
        yield _build_step
        assign_generated_bone(
            spec,
            f"{_m_common.MCH_PREFIX}{spec['name']}",
            "MCH",
        )

    for (_build_step, (source_name, bridge_name)) in _m_mechanics.generation_items(
        parent_switch_bridges.items(), 0.415882, 0.42549, 'Creating bones',
    ):
        yield _build_step
        bridge_spec = spec_by_source.get(source_name)
        if bridge_spec:
            assign_generated_bone(
                bridge_spec,
                bridge_name,
                "MCH",
            )

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.42549, 0.435098, 'Creating bones',
    ):
        yield _build_step
        group = spec["collection_group"]
        for org_name in org_segments_by_spec.get(
            spec["name"],
            [f"{_m_common.ORG_PREFIX}{spec['name']}"],
        ):
            assign_generated_bone(spec, org_name, "ORG")
        if spec["use_tweak"]:
            for mch_name in mch_segments_by_spec.get(spec["name"], []):
                assign_generated_bone(spec, mch_name, "MCH")
            for tweak_name in tweak_points_by_spec.get(spec["name"], []):
                if spec["source_name"] in tweak_bridges and tweak_name in deforming_tweaks:
                    continue
                assign_generated_bone(
                    spec, tweak_name, "TWEAK",
                    # The carrier contains the intentional per-axis blend
                    # of the endpoint controls, not incidental parent scale.
                    inherit_average=tweak_name not in carried_tweaks,
                )

        if spec["use_ik"]:
            ik_name = f"{_m_common.IK_PREFIX}{spec['name']}"
            assign_generated_bone(
                spec,
                ik_name,
                "IK",
                force_hidden=True,
                inherit_average=False,
            )

        position_bone = ik_position_bones.get(f"{_m_common.IK_PREFIX}{spec['name']}")
        if position_bone:
            assign_generated_bone(spec, position_bone, "MCH", force_hidden=True)

        if spec["use_fk"]:
            fk_name = fk_control_name(spec)
            assign_generated_bone(spec, fk_name, "FK")
            if helper := dynamic_helpers.get(spec["source_name"]):
                assign_generated_bone(spec, helper, "MCH", force_hidden=True)

        follow_data = ik_follow_by_source.get(spec["source_name"])
        if follow_data and spec["source_name"] != follow_data[2]:
            assign_generated_bone(
                spec,
                f"{_m_common.IK_PREFIX}{spec['name']}",
                "IK",
            )

        if spec["source_name"] in spline_controls_by_root:
            for spl_name in spline_controls_by_root[spec["source_name"]]["controls"]:
                assign_generated_bone(spec, spl_name, "SPL")

        spline_follow_data = spline_follow_by_source.get(spec["source_name"])
        if spline_follow_data:
            assign_generated_bone(
                spec,
                f"{_m_common.SPL_PREFIX}{spec['name']}",
                "SPL",
            )

        if spec["use_deform"]:
            segment_count = deform_segment_count(spec)
            for segment_index, def_name in enumerate(
                deform_segment_names(spec, _m_common.DEF_PREFIX)
            ):
                assign_generated_bone(spec, def_name, "DEF")

                def_bone = rig_data.bones.get(def_name)
                if def_bone:
                    def_bone.bbone_segments = spec["bbone_segments"]
                    _m_mechanics.configure_automatic_bbone_handles(def_bone)

                if spec["bbone_segments"] > 1 and def_bone:
                    start_name = bb_start_segments_by_spec[spec["name"]][
                        segment_index
                    ]
                    end_name = bb_end_segments_by_spec[spec["name"]][
                        segment_index
                    ]
                    start_bone = rig_data.bones.get(start_name)
                    end_bone = rig_data.bones.get(end_name)

                    assign_generated_bone(spec, start_name, "BB")
                    assign_generated_bone(spec, end_name, "BB")

                    def_bone.bbone_handle_type_start = "TANGENT"
                    def_bone.bbone_handle_type_end = "TANGENT"
                    def_bone.bbone_custom_handle_start = start_bone
                    def_bone.bbone_custom_handle_end = end_bone

                    for axis in range(3):
                        def_bone.bbone_handle_use_scale_start[axis] = True
                        def_bone.bbone_handle_use_scale_end[axis] = True

                    def_bone.bbone_handle_use_ease_start = True
                    def_bone.bbone_handle_use_ease_end = True

    for (_build_step, (root_source_name, parent_name)) in _m_mechanics.generation_items(
        ik_parent_bones.items(), 0.435098, 0.444706, 'Creating bones',
    ):
        yield _build_step
        root_spec = spec_by_source[root_source_name]
        assign_generated_bone(
            root_spec,
            parent_name,
            "IK",
        )

    for (_build_step, (root_source_name, pole_name)) in _m_mechanics.generation_items(
        ik_pole_bones.items(), 0.444706, 0.454314, 'Creating bones',
    ):
        yield _build_step
        root_spec = spec_by_source[root_source_name]
        assign_generated_bone(
            root_spec,
            pole_name,
            "IK",
            # This controls the entire chain, not just its source root.
            respect_hidden_source=False,
        )

    for (_build_step, spec) in _m_mechanics.generation_items(
        target_specs, 0.454314, 0.463922, 'Creating bones',
    ):
        yield _build_step
        target_name = f"{_m_common.CTRL_PREFIX}{spec['name']}"
        assign_generated_bone(
            spec,
            target_name,
            "CTRL",
            force_hidden=target_name in ctrl_joint_followers,
            inherit_average=target_name not in ctrl_joint_followers,
        )
        for org_name in org_segments_by_spec.get(
            spec["name"],
            [f"{_m_common.ORG_PREFIX}{spec['name']}"],
        ):
            assign_generated_bone(spec, org_name, "ORG")
        if spec["use_tweak"]:
            for mch_name in mch_segments_by_spec.get(spec["name"], []):
                assign_generated_bone(spec, mch_name, "MCH")
            for tweak_name in tweak_points_by_spec.get(spec["name"], []):
                assign_generated_bone(
                    spec, tweak_name, "TWEAK", inherit_average=tweak_name not in carried_tweaks,
                )
        if spec["use_deform"]:
            segment_count = deform_segment_count(spec)
            for segment_index, def_name in enumerate(
                deform_segment_names(spec, _m_common.DEF_PREFIX)
            ):
                assign_generated_bone(spec, def_name, "DEF")
                def_bone = rig_data.bones.get(def_name)
                if def_bone:
                    def_bone.bbone_segments = spec["bbone_segments"]
                    _m_mechanics.configure_automatic_bbone_handles(def_bone)
                if spec["bbone_segments"] > 1 and def_bone:
                    start_name = bb_start_segments_by_spec[spec["name"]][
                        segment_index
                    ]
                    end_name = bb_end_segments_by_spec[spec["name"]][
                        segment_index
                    ]
                    start_bone = rig_data.bones.get(start_name)
                    end_bone = rig_data.bones.get(end_name)
                    assign_generated_bone(spec, start_name, "BB")
                    assign_generated_bone(spec, end_name, "BB")
                    def_bone.bbone_handle_type_start = "TANGENT"
                    def_bone.bbone_handle_type_end = "TANGENT"
                    def_bone.bbone_custom_handle_start = start_bone
                    def_bone.bbone_custom_handle_end = end_bone
                    for axis in range(3):
                        def_bone.bbone_handle_use_scale_start[axis] = True
                        def_bone.bbone_handle_use_scale_end[axis] = True
                    def_bone.bbone_handle_use_ease_start = True
                    def_bone.bbone_handle_use_ease_end = True

    for widget_name, owner in ctrl_joint_widgets.items():
        assign_generated_bone(owner, widget_name, "CTRL")

    for (_build_step, (root_source_name, spec)) in _m_mechanics.generation_items(
        ik_end_specs.items(), 0.463922, 0.473529, 'Creating bones',
    ):
        yield _build_step
        assign_generated_bone(
            spec,
            _m_common.ik_target_bone_name(spec["name"]),
            "IK",
        )

    if remove_parent_bone_names:
        _m_visibility.activate_object(context, rig_obj)
        bpy.ops.object.mode_set(mode="EDIT")
        for bone_name in remove_parent_bone_names:
            edit_bone = rig_data.edit_bones.get(bone_name)
            if edit_bone is None:
                continue
            edit_bone.parent = None
            edit_bone.use_connect = False
        bpy.ops.object.mode_set(mode="OBJECT")

    _m_collections.remove_empty_bone_collections(rig_data)
    _m_collections.initialize_rig_collection_visibility(rig_obj)

    _m_visibility.activate_object(context, rig_obj)
    bpy.ops.object.mode_set(mode="POSE")

    for (_build_step, (_source, carrier_name, aim_name, tweak_name, start_name, end_name, factor, previous, following)) in _m_mechanics.generation_items(
        intermediate_tweak_carriers, 0.473529, 0.483137, 'Configuring controls and constraints',
    ):
        yield _build_step
        carrier = rig_obj.pose.bones[carrier_name]
        for kind, label in (("COPY_LOCATION", "Location"), ("COPY_SCALE", "Scale")):
            for suffix, target, influence in (("Start", start_name, 1.0), ("End", end_name, factor)):
                constraint = carrier.constraints.new(kind)
                constraint.name = f"Tweak Interpolation {label} {suffix}"
                constraint.target, constraint.subtarget = rig_obj, target
                constraint.owner_space = constraint.target_space = "WORLD"
                constraint.influence = influence
        if not aim_name:
            continue
        aim = rig_obj.pose.bones[aim_name]
        tweak = rig_obj.pose.bones[tweak_name]
        _m_mechanics.drive_tweak_position_sample(rig_obj, rig_obj.pose.bones[tweak_position_samples[tweak_name]], tweak)
        _m_mechanics.guide_subdivide_tweak_tangent(
            rig_obj, aim, tweak_position_samples.get(previous, previous),
            tweak_position_samples.get(following, following),
        )
        # The aim's position sample inherits the same rest axes as the Tweak's carrier. LOCAL
        # aim rotation is applied BEFORE the animator's own local rotation.
        # Location remains native: G and world-axis gizmos are not redirected.
        rotation = tweak.constraints.new("COPY_ROTATION")
        rotation.name = "Tweak Aim Rotation"
        rotation.target, rotation.subtarget = rig_obj, aim_name
        rotation.owner_space = rotation.target_space = "LOCAL"
        rotation.mix_mode = "BEFORE"
    _m_rig_model.apply_root_shape(rig_obj, meta_obj)

    point_widget_lengths = point_widget_segment_lengths(meta_obj, rig_obj, rule_map)

    def apply_point_widget(pose_bone, spec, kind, rotate_x=0.0):
        _m_shapes.apply_custom_shape(
            pose_bone, spec, kind, rotate_x,
            segment_length=point_widget_lengths.get(pose_bone.name) if pose_bone else None,
        )

    for (_build_step, (root_source_name, parent_name)) in _m_mechanics.generation_items(
        ik_parent_bones.items(), 0.483137, 0.492745, 'Configuring controls and constraints',
    ):
        yield _build_step
        _m_shapes.apply_custom_shape(
            rig_obj.pose.bones.get(parent_name),
            spec_by_source[root_source_name],
            "ik",
        )

    for (_build_step, (source_name, target_parent_name)) in _m_mechanics.generation_items(
        iter_switched_parent_targets(), 0.492745, 0.502353, 'Configuring controls and constraints',
    ):
        yield _build_step
        spec = spec_by_source.get(source_name)
        if spec:
            _m_shapes.apply_custom_shape(
                rig_obj.pose.bones.get(target_parent_name),
                spec,
                "tgt",
            )

    # A joint shared by two Tweak endpoints is anchored upstream. Carry
    # only the child's local FK translation across that joint. Never let
    # one child move a whole fork, or feed an MCH back into its own input.
    starts = {}
    for point in tweak_start_by_spec.values():
        starts[point] = starts.get(point, 0) + 1
    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.502353, 0.511961, 'Configuring controls and constraints',
    ):
        yield _build_step
        org_pose_bone = rig_obj.pose.bones.get(f"{_m_common.ORG_PREFIX}{spec['name']}")
        fk_name = fk_control_name(spec)
        fk_pose_bone = rig_obj.pose.bones.get(fk_name)
        if org_pose_bone and fk_pose_bone:
            fk_constraint = _m_mechanics.add_copy_transforms_constraint(org_pose_bone, rig_obj, fk_name)
            fk_constraint.name = "FK Copy Transforms"
            fk_constraint.influence = 1.0
            fk_follow_data = (
                spline_follow_by_source.get(spec["source_name"])
                or ik_follow_by_source.get(spec["source_name"])
            )
            if fk_follow_data:
                root_source_name, _end_spec, _first_source_name = fk_follow_data
                root_spec = spec_by_source.get(root_source_name)
                if root_spec:
                    property_key = _m_visibility.ik_fk_property_key_from_identity(
                        root_spec.get("property_identity") or root_source_name
                    )
                    fk_weight = _m_mechanics.fk_system_expression(
                        root_spec["use_ik"], root_spec.get("use_spline_ik", False),
                    )
                    _m_mechanics.add_system_influence_driver(
                        fk_constraint, rig_obj, property_key, fk_weight,
                        root_spec["ik_fk_blend"],
                    )
            _m_shapes.apply_custom_shape(fk_pose_bone, spec, "fk")
            point = tweak_start_by_spec.get(spec["name"])
            parent_spec = spec_by_source.get(spec["parent"])
            if (point and starts[point] == 1 and parent_spec and parent_spec["use_fk"]
                    and not fk_follow_data and not spec["switch_direction"]
                    and not parent_spec["switch_direction"]
                    and parent_spec["rule_uid"] == spec["rule_uid"]
                    and point == tweak_end_by_spec.get(parent_spec["name"])
                    and fk_pose_bone.parent == rig_obj.pose.bones.get(fk_control_name(parent_spec))
                    and rig_obj.pose.bones[point].parent == rig_obj.pose.bones.get(org_last_name(parent_spec))):
                offset = _m_mechanics.add_copy_location_constraint(rig_obj.pose.bones[point], rig_obj, fk_name)
                offset.name = "FK Joint Offset"
                offset.use_offset = True
                offset.target_space = "LOCAL_OWNER_ORIENT"
                offset.owner_space = "LOCAL"
                if spec["use_ik"] or spec["use_spline_ik"]:
                    _m_mechanics.add_factor_driver(
                        offset, "influence", rig_obj,
                        _m_visibility.ik_fk_property_key_from_identity(spec["property_identity"]),
                        _m_mechanics.fk_system_expression(spec["use_ik"], spec["use_spline_ik"]),
                    )
            if helper := dynamic_helpers.get(spec["source_name"]):
                effect = _m_mechanics.add_copy_transforms_constraint(org_pose_bone, rig_obj, helper)
                effect.name = _m_common.FK_DYNAMICS_CONSTRAINT
                fk_pose_bone.custom_shape_transform = org_pose_bone
                effect.target_space = effect.owner_space = "POSE"
                effect.mix_mode = "BEFORE_SPLIT"
                if fk_follow_data and root_spec:
                    _m_mechanics.add_system_influence_driver(
                        effect, rig_obj, property_key, fk_weight, root_spec["ik_fk_blend"],
                    )

        if spec["use_ik"]:
            ik_name = f"{_m_common.IK_PREFIX}{spec['name']}"
            ik_pose_control = rig_obj.pose.bones.get(ik_name)
            if org_pose_bone and ik_pose_control:
                ik_constraint = _m_mechanics.add_copy_transforms_constraint(
                    org_pose_bone,
                    rig_obj,
                    ik_name,
                )
                ik_constraint.name = "IK Copy Transforms"
                ik_constraint.influence = 0.0
                property_key = _m_visibility.ik_fk_property_key_from_identity(
                    spec.get("property_identity") or spec["ik_root_bone"]
                )
                expression = _m_mechanics.ik_system_expression(
                    spec["use_fk"],
                    spec.get("use_spline_ik", False),
                )
                _m_mechanics.add_system_influence_driver(
                    ik_constraint,
                    rig_obj,
                    property_key,
                    expression,
                    spec["ik_fk_blend"],
                )
        follow_data = ik_follow_by_source.get(spec["source_name"])
        if (
            org_pose_bone
            and follow_data
            and spec["source_name"] != follow_data[2]
        ):
            root_source_name, _end_spec, _first_source_name = follow_data
            root_spec = spec_by_source[root_source_name]
            follow_name = f"{_m_common.IK_PREFIX}{spec['name']}"
            follow_pose_bone = rig_obj.pose.bones.get(follow_name)
            if follow_pose_bone:
                follow_constraint = _m_mechanics.add_copy_transforms_constraint(
                    org_pose_bone,
                    rig_obj,
                    follow_name,
                )
                follow_constraint.name = "IK Follow Copy Transforms"
                follow_constraint.influence = 0.0
                property_key = _m_visibility.ik_fk_property_key_from_identity(
                    root_spec.get("property_identity") or root_source_name
                )
                expression = _m_mechanics.ik_system_expression(
                    root_spec["use_fk"],
                    root_spec.get("use_spline_ik", False),
                )
                _m_mechanics.add_system_influence_driver(
                    follow_constraint,
                    rig_obj,
                    property_key,
                    expression,
                    root_spec["ik_fk_blend"],
                )
                _m_shapes.apply_custom_shape(
                    follow_pose_bone,
                    _m_shapes.follow_ik_shape_spec(spec),
                    "ik",
                )

        mch_name = f"{_m_common.MCH_PREFIX}{spec['name']}"
        mch_pose_bone = rig_obj.pose.bones.get(mch_name)
        if spec["use_tweak"]:
            segment_tweaks = tweak_points_by_spec.get(spec["name"], [])
            for segment_index, mch_segment_name in enumerate(
                mch_segments_by_spec.get(spec["name"], [])
            ):
                mch_segment_pose_bone = rig_obj.pose.bones.get(
                    mch_segment_name
                )
                if (
                    mch_segment_pose_bone
                    and segment_index + 1 < len(segment_tweaks)
                ):
                    _m_mechanics.add_mch_constraints(
                        mch_segment_pose_bone,
                        rig_obj,
                        segment_tweaks[segment_index],
                        segment_tweaks[segment_index + 1],
                        isolate_start=mch_segment_name in isolated_tweak_mch,
                    )

        if spec["use_deform"]:
            for segment_index, def_name in enumerate(
                deform_segment_names(spec, _m_common.DEF_PREFIX)
            ):
                def_pose_bone = rig_obj.pose.bones.get(def_name)
                if def_pose_bone:
                    if spec["use_tweak"]:
                        mch_segment_names = mch_segments_by_spec.get(
                            spec["name"],
                            [],
                        )
                        if segment_index < len(mch_segment_names):
                            _m_mechanics.add_def_constraints(
                                def_pose_bone,
                                rig_obj,
                                mch_segment_names[segment_index],
                            )
                    else:
                        bind_def_to_org(spec, def_pose_bone, segment_index)

            if spec["bbone_segments"] > 1:
                segment_count = deform_segment_count(spec)
                segment_tweaks = tweak_points_by_spec.get(spec["name"], [])
                for segment_index in range(segment_count):
                    start_pose_bone = rig_obj.pose.bones.get(
                        bb_start_segments_by_spec[spec["name"]][segment_index]
                    )
                    end_pose_bone = rig_obj.pose.bones.get(
                        bb_end_segments_by_spec[spec["name"]][segment_index]
                    )
                    if start_pose_bone:
                        if (spec["use_tweak"] and segment_index < len(segment_tweaks)
                                and not start_pose_bone.bone.get("shot_rig_subdivide_curve_handle")):
                            _m_mechanics.add_bb_constraints(
                                start_pose_bone,
                                rig_obj,
                                segment_tweaks[segment_index],
                            )
                        apply_point_widget(start_pose_bone, spec, "bb")
                    if end_pose_bone:
                        if (
                            spec["use_tweak"]
                            and segment_index + 1 < len(segment_tweaks)
                            and not end_pose_bone.bone.get("shot_rig_subdivide_curve_handle")
                        ):
                            _m_mechanics.add_bb_constraints(
                                end_pose_bone,
                                rig_obj,
                                segment_tweaks[segment_index + 1],
                            )
                        apply_point_widget(
                            end_pose_bone,
                            spec,
                            "bb",
                            rotate_x=math.pi,
                        )
        if spec["use_tweak"]:
            for tweak_name in tweak_points_by_spec.get(spec["name"], []):
                if spec["source_name"] in tweak_bridges and tweak_name in deforming_tweaks:
                    continue
                tweak_pose_bone = rig_obj.pose.bones.get(tweak_name)
                apply_point_widget(tweak_pose_bone, spec, "tweak")

        if spec["copy_constraints"] and not spec["is_target"]:
            source_pose_bone = meta_obj.pose.bones.get(spec["source_name"])
            if source_pose_bone:
                destinations = []
                if spec["use_fk"] and fk_pose_bone:
                    destinations.append((fk_pose_bone, "FK"))
                ik_pose_bone = rig_obj.pose.bones.get(
                    f"{_m_common.IK_PREFIX}{spec['name']}"
                )
                if spec["use_ik"] and ik_pose_bone:
                    destinations.append((ik_pose_bone, "IK"))
                follow_data = ik_follow_by_source.get(spec["source_name"])
                follow_pose_bone = rig_obj.pose.bones.get(
                    f"{_m_common.IK_PREFIX}{spec['name']}"
                )
                if (
                    follow_data
                    and spec["source_name"] != follow_data[2]
                    and follow_pose_bone
                ):
                    # This is not a solver bone.  It is the FK-only part of
                    # a hierarchy which follows an earlier FK/IK chain while
                    # that chain is in IK mode.  It must inherit META
                    # constraints just like its FK counterpart; treating it
                    # as an IK solver control here used to discard those
                    # constraints and leave later toe/finger bones behind.
                    destinations.append((follow_pose_bone, "FOLLOW"))
                if follow_data and spec["source_name"] == follow_data[2]:
                    _root_source_name, end_spec, _first_source_name = follow_data
                    follow_target_bone = rig_obj.pose.bones.get(
                        _m_common.ik_target_bone_name(end_spec["name"])
                    )
                    if follow_target_bone:
                        # The first FK-only successor is represented by the
                        # preceding IK chain's target.  It is likewise a
                        # follower control rather than one of the generated
                        # IK solver bones.
                        destinations.append((follow_target_bone, "FOLLOW"))
                spline_follow_data = spline_follow_by_source.get(
                    spec["source_name"]
                )
                spline_follow_pose_bone = rig_obj.pose.bones.get(
                    f"{_m_common.SPL_PREFIX}{spec['name']}"
                )
                if spline_follow_data and spline_follow_pose_bone:
                    destinations.append((spline_follow_pose_bone, "FK"))
                direct_destinations = [
                    (destination_pose_bone, controller_kind)
                    for destination_pose_bone, controller_kind in destinations
                    if controller_kind != "IK"
                ]
                if (
                    not direct_destinations
                    and not spec["use_ik"]
                    and org_pose_bone
                ):
                    direct_destinations.append((org_pose_bone, "ORG"))

                for destination_pose_bone, controller_kind in destinations:
                    if controller_kind == "IK":
                        # IK controls inherit the source channel settings, but
                        # never its constraints: the generated inverse chain
                        # must remain driven by its IK target and solver.
                        _m_mechanics.copy_pose_transform_settings(
                            source_pose_bone,
                            destination_pose_bone,
                        )

                for destination_pose_bone, controller_kind in direct_destinations:
                    _m_constraints.copy_pose_constraints(
                        source_pose_bone,
                        destination_pose_bone,
                        meta_obj,
                        rig_obj,
                        controller_kind,
                        spec_by_source,
                        target_controller_by_source,
                    )

    for (_build_step, spec) in _m_mechanics.generation_items(
        mch_only_specs, 0.511961, 0.521569, 'Configuring controls and constraints',
    ):
        yield _build_step
        if not spec["copy_constraints"]:
            continue
        source_pose_bone = meta_obj.pose.bones.get(spec["source_name"])
        mch_pose_bone = rig_obj.pose.bones.get(f"{_m_common.MCH_PREFIX}{spec['name']}")
        if source_pose_bone and mch_pose_bone:
            _m_constraints.copy_pose_constraints(
                source_pose_bone,
                mch_pose_bone,
                meta_obj,
                rig_obj,
                "ORG",
                spec_by_source,
                target_controller_by_source,
            )

    for (_build_step, spec) in _m_mechanics.generation_items(
        specs, 0.521569, 0.531176, 'Configuring controls and constraints',
    ):
        yield _build_step
        if not spec.get("switch_parent"):
            continue
        control_kind = spec.get("switch_parent_control_kind", "")
        if control_kind == "BRIDGE":
            control_bone_name = _m_rig_model.parent_switch_bridge_bone_name(
                spec["name"]
            )
        else:
            control_prefix = {
                "CTRL": _m_common.CTRL_PREFIX,
                "FK": _m_common.FK_PREFIX,
                "MCH": _m_common.MCH_PREFIX,
            }.get(control_kind, "")
            control_bone_name = (
                _m_common.generated_bone_name(control_prefix, spec["name"])
                if control_prefix
                else ""
            )
        if not control_bone_name:
            continue
        control_pose_bone = rig_obj.pose.bones.get(control_bone_name)
        if control_pose_bone is None:
            continue
        parent_sources = [
            spec.get("switch_parent_primary_source") or "",
            _m_common.PARENT_SWITCH_ROOT_SENTINEL,
            *spec.get("switch_parent_sources", []),
        ]
        property_key = _m_visibility.parent_switch_property_key_from_identity(
            spec.get("property_identity") or spec["source_name"]
        )
        active_index = int(spec.get("parent_switch_index", 0))
        active_value = float(
            spec.get(
                "parent_switch_value",
                _m_visibility.parent_switch_value_for_index(
                    active_index,
                    len(parent_sources),
                ),
            )
        )
        has_visible_control = control_kind in {"CTRL", "FK"}
        if has_visible_control:
            _m_visibility.migrate_parent_switch_animation_to_normalized(
                rig_obj,
                property_key,
                len(parent_sources),
            )
            _m_visibility.set_parent_switch_id_property(
                rig_obj,
                property_key,
                active_value,
                len(parent_sources),
            )
        else:
            active_index = 0
        armature_constraint = control_pose_bone.constraints.new(
            type="ARMATURE"
        )
        armature_constraint.name = "Switch Parent"
        for parent_index, parent_source in enumerate(parent_sources):
            constraint_target = armature_constraint.targets.new()
            constraint_target.target = rig_obj
            parent_spec = spec_by_source.get(parent_source)
            if parent_source == _m_common.PARENT_SWITCH_ROOT_SENTINEL:
                constraint_target.subtarget = _m_common.ROOT_BONE_NAME
            elif parent_spec is not None:
                parent_prefix = (
                    _m_common.MCH_PREFIX
                    if parent_spec.get("use_mch_only")
                    else _m_common.ORG_PREFIX
                )
                constraint_target.subtarget = _m_common.generated_bone_name(
                    parent_prefix,
                    source_to_name[parent_source],
                )
            else:
                constraint_target.subtarget = _m_common.ROOT_BONE_NAME
            constraint_target.weight = _m_visibility.parent_switch_weights(
                active_value,
                len(parent_sources),
            )[parent_index]
            if has_visible_control:
                _m_visibility.add_parent_switch_weight_driver(
                    constraint_target,
                    rig_obj,
                    property_key,
                    parent_index,
                    len(parent_sources),
                )
        if has_visible_control:
            config_identity = property_key.removeprefix(
                "shot_rig_parent_"
            )
            _m_common.set_id_property(
                rig_obj,
                f"shot_rig_runtime_parent_config_{config_identity}",
                json.dumps(
                    {
                        "property": property_key,
                        "bone": control_bone_name,
                        "constraint": armature_constraint.name,
                        "normalized": True,
                    },
                    ensure_ascii=True,
                    separators=(",", ":"),
                ),
                overridable=False,
            )

    for (_build_step, spec) in _m_mechanics.generation_items(
        target_specs, 0.531176, 0.540784, 'Configuring controls and constraints',
    ):
        yield _build_step
        target_bone_name = f"{_m_common.CTRL_PREFIX}{spec['name']}"
        tgt_pose_bone = rig_obj.pose.bones.get(target_bone_name)
        org_pose_bone = rig_obj.pose.bones.get(
            f"{_m_common.ORG_PREFIX}{spec['name']}"
        )
        _m_shapes.apply_custom_shape(tgt_pose_bone, spec, "tgt")
        if org_pose_bone and tgt_pose_bone:
            constraint = _m_mechanics.add_copy_transforms_constraint(
                org_pose_bone,
                rig_obj,
                target_bone_name,
            )
            constraint.name = "Target Copy Transforms"

        if spec["use_tweak"]:
            segment_tweaks = tweak_points_by_spec.get(spec["name"], [])
            for segment_index, mch_segment_name in enumerate(
                mch_segments_by_spec.get(spec["name"], [])
            ):
                mch_segment_pose_bone = rig_obj.pose.bones.get(
                    mch_segment_name
                )
                if (
                    mch_segment_pose_bone
                    and segment_index + 1 < len(segment_tweaks)
                ):
                    _m_mechanics.add_mch_constraints(
                        mch_segment_pose_bone,
                        rig_obj,
                        segment_tweaks[segment_index],
                        segment_tweaks[segment_index + 1],
                    )
            for tweak_name in tweak_points_by_spec.get(spec["name"], []):
                tweak_pose_bone = rig_obj.pose.bones.get(tweak_name)
                apply_point_widget(tweak_pose_bone, spec, "tweak")

        if spec["use_deform"]:
            for segment_index, def_name in enumerate(
                deform_segment_names(spec, _m_common.DEF_PREFIX)
            ):
                def_pose_bone = rig_obj.pose.bones.get(def_name)
                if def_pose_bone:
                    if spec["use_tweak"]:
                        mch_segment_names = mch_segments_by_spec.get(
                            spec["name"],
                            [],
                        )
                        if segment_index < len(mch_segment_names):
                            _m_mechanics.add_def_constraints(
                                def_pose_bone,
                                rig_obj,
                                mch_segment_names[segment_index],
                            )
                    else:
                        bind_def_to_org(spec, def_pose_bone, segment_index)

            if spec["bbone_segments"] > 1:
                segment_count = deform_segment_count(spec)
                segment_tweaks = tweak_points_by_spec.get(spec["name"], [])
                for segment_index in range(segment_count):
                    start_pose_bone = rig_obj.pose.bones.get(
                        bb_start_segments_by_spec[spec["name"]][segment_index]
                    )
                    end_pose_bone = rig_obj.pose.bones.get(
                        bb_end_segments_by_spec[spec["name"]][segment_index]
                    )
                    if start_pose_bone:
                        if (spec["use_tweak"] and segment_index < len(segment_tweaks)
                                and not start_pose_bone.bone.get("shot_rig_subdivide_curve_handle")):
                            _m_mechanics.add_bb_constraints(
                                start_pose_bone,
                                rig_obj,
                                segment_tweaks[segment_index],
                            )
                        apply_point_widget(start_pose_bone, spec, "bb")
                    if end_pose_bone:
                        if (
                            spec["use_tweak"]
                            and segment_index + 1 < len(segment_tweaks)
                            and not end_pose_bone.bone.get("shot_rig_subdivide_curve_handle")
                        ):
                            _m_mechanics.add_bb_constraints(
                                end_pose_bone,
                                rig_obj,
                                segment_tweaks[segment_index + 1],
                            )
                        apply_point_widget(
                            end_pose_bone,
                            spec,
                            "bb",
                            rotate_x=math.pi,
                        )
        if spec["copy_constraints"] and tgt_pose_bone:
            source_pose_bone = meta_obj.pose.bones.get(spec["source_name"])
            if source_pose_bone:
                _m_constraints.copy_pose_constraints(
                    source_pose_bone,
                    tgt_pose_bone,
                    meta_obj,
                    rig_obj,
                    "CTRL",
                    spec_by_source,
                    target_controller_by_source,
                )

    for widget_name, owner in ctrl_joint_widgets.items():
        _m_shapes.apply_custom_shape(rig_obj.pose.bones[widget_name], owner, "tgt")

    for (_build_step, (root_source_name, spline_data)) in _m_mechanics.generation_items(
        spline_controls_by_root.items(), 0.540784, 0.550392, 'Configuring controls and constraints',
    ):
        yield _build_step
        root_spec = spec_by_source.get(root_source_name)
        curve_obj = spline_curve_by_root.get(root_source_name)
        chain = spline_data.get("chain", [])
        if not root_spec or not curve_obj or not chain:
            continue
        controls = spline_data.get("controls", [])
        successor_spec = spline_data.get("successor")
        for control_index, control_name in enumerate(controls):
            shape_spec = (
                _m_shapes.spline_target_shape_spec(root_spec, successor_spec)
                if control_index == len(controls) - 1
                else root_spec
            )
            _m_shapes.apply_custom_shape(
                rig_obj.pose.bones.get(control_name),
                shape_spec,
                "spl",
            )
        end_source_name = chain[-1]
        end_spec = spec_by_source.get(end_source_name)
        end_org = rig_obj.pose.bones.get(
            org_last_name(end_spec)
            if end_spec
            else f"{_m_common.ORG_PREFIX}{source_to_name.get(end_source_name, end_source_name)}"
        )
        if end_org:
            spline_constraint = end_org.constraints.new(type="SPLINE_IK")
            spline_constraint.name = "SPL Copy Transforms"
            spline_constraint.target = curve_obj
            spline_constraint.chain_count = sum(
                org_segment_count(spec_by_source[source_name])
                for source_name in chain
                if source_name in spec_by_source
            )
            spline_constraint.influence = 0.0
            property_key = _m_visibility.ik_fk_property_key_from_identity(
                root_spec.get("property_identity") or root_source_name
            )
            _m_mechanics.add_system_influence_driver(
                spline_constraint,
                rig_obj,
                property_key,
                _m_mechanics.spl_system_expression(
                    root_spec["use_fk"],
                    root_spec["use_ik"],
                ),
                root_spec["ik_fk_blend"],
            )

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.550392, 0.56, 'Configuring controls and constraints',
    ):
        yield _build_step
        follow_data = spline_follow_by_source.get(spec["source_name"])
        if not follow_data:
            continue
        root_source_name, _end_spec, _first_source_name = follow_data
        root_spec = spec_by_source.get(root_source_name)
        spl_name = f"{_m_common.SPL_PREFIX}{spec['name']}"
        spl_pose_bone = rig_obj.pose.bones.get(spl_name)
        org_pose_bone = rig_obj.pose.bones.get(f"{_m_common.ORG_PREFIX}{spec['name']}")
        if root_spec and org_pose_bone and spl_pose_bone:
            _m_shapes.apply_custom_shape(
                spl_pose_bone, _m_shapes.ik_target_shape_spec(root_spec, spec, kind="spl"), "spl",
            )
            follow_constraint = _m_mechanics.add_copy_transforms_constraint(
                org_pose_bone,
                rig_obj,
                spl_name,
            )
            follow_constraint.name = "SPL Follow Copy Transforms"
            follow_constraint.influence = 0.0
            property_key = _m_visibility.ik_fk_property_key_from_identity(
                root_spec.get("property_identity") or root_source_name
            )
            _m_mechanics.add_system_influence_driver(
                follow_constraint,
                rig_obj,
                property_key,
                _m_mechanics.spl_system_expression(
                    root_spec["use_fk"],
                    root_spec["use_ik"],
                ),
                root_spec["ik_fk_blend"],
            )

    ik_rotation_mechanisms = []
    for (_build_step, (root_source_name, spec)) in _m_mechanics.generation_items(
        ik_end_specs.items(), 0.56, 0.88, 'Calibrating IK',
    ):
        yield _build_step
        chain_count = _m_mechanics.ik_chain_count(spec_by_source, root_source_name, spec["source_name"])
        ik_pose_bone = rig_obj.pose.bones.get(f"{_m_common.IK_PREFIX}{spec['name']}")
        target_name = _m_common.ik_target_bone_name(spec["name"])
        root_spec = spec_by_source.get(root_source_name, spec)
        parent_name = ik_parent_bones.get(root_source_name, "")
        parent_pose_bone = rig_obj.pose.bones.get(parent_name)

        pole_name = ik_pole_bones.get(root_source_name, "")

        if parent_pose_bone and rig_obj.pose.bones.get(target_name):
            track_constraint = _m_mechanics.add_damped_track_constraint(
                parent_pose_bone,
                rig_obj,
                target_name,
                1.0,
            )
            track_constraint.name = "IK Target Damped Track"

        root_ik_pose_bone = rig_obj.pose.bones.get(
            f"{_m_common.IK_PREFIX}{root_spec['name']}"
        )
        if root_ik_pose_bone and parent_pose_bone and not pole_name:
            rotation_constraint = _m_mechanics.add_copy_rotation_constraint(
                root_ik_pose_bone,
                rig_obj,
                parent_name,
                target_space="LOCAL_WITH_PARENT",
                owner_space="LOCAL_WITH_PARENT",
            )
            rotation_constraint.name = "IK Parent Copy Rotation"

        ik_constraint = None
        if ik_pose_bone and rig_obj.pose.bones.get(target_name) and chain_count > 0:
            pole_angle = 0.0
            if pole_name:
                chain_source_names = _m_rig_model.bone_chain_from_root_to_end(
                    meta_obj,
                    root_source_name,
                    spec["source_name"],
                )
                pole_angle = _m_mechanics.calculate_ik_pole_angle(
                    rig_obj,
                    chain_source_names,
                    pole_name,
                )
            ik_constraint = _m_mechanics.add_ik_constraint(
                ik_pose_bone,
                rig_obj,
                target_name,
                chain_count,
                pole_name,
            )
            if pole_name:
                ik_constraint.pole_target = rig_obj
                ik_constraint.pole_subtarget = pole_name
                ik_constraint.pole_angle = pole_angle
                cache_key = json.dumps(chain_source_names)
                signature = ik_calibration_signature(rig_obj, chain_source_names, ik_constraint)
                cached = old_angles.get(cache_key, {})
                if reuse_ik_angles and _reuse_calibration(
                        context, rig_obj, chain_source_names, ik_constraint, signature, cached):
                    reused_angles += 1
                    new_angles[cache_key] = cached
                else:
                    ik_constraint.pole_angle = pole_angle
                    yield from _m_mechanics.generation_substeps(
                        _m_mechanics.iter_calibrate_ik_pole_angle(context, rig_obj, chain_source_names, ik_constraint),
                        _build_step["fraction"], _build_step["fraction"] + _build_step["span"],
                    )
                    calibrated_angles += 1
                    if signature is not None:
                        new_angles[cache_key] = {
                            'signature': signature, 'angle': ik_constraint.pole_angle,
                            'solution': _ik_calibration_pose(context, rig_obj, chain_source_names),
                        }
                _m_shapes.apply_custom_shape(
                    rig_obj.pose.bones.get(pole_name),
                    root_spec,
                    "ik",
                )
                pole_pose_bone = rig_obj.pose.bones.get(pole_name)
                pole_shape = bpy.data.objects.get("WGT-SimpleSphere")
                if pole_pose_bone and pole_shape:
                    pole_pose_bone.custom_shape = pole_shape
                    recipe = json.loads(pole_pose_bone[_m_common.FAST_SHAPE_BINDING_KEY])
                    recipe["force_object"] = pole_shape.name
                    pole_pose_bone[_m_common.FAST_SHAPE_BINDING_KEY] = json.dumps(recipe)
            _m_shapes.apply_custom_shape(
                rig_obj.pose.bones.get(target_name),
                _m_shapes.ik_target_shape_spec(
                    root_spec,
                    ik_successor_by_root.get(root_source_name),
                ),
                "ik",
            )

        source_rule = next(
            (rule for rule in rules if rule.enabled and (rule.bone_uid or rule.bone_name)
             == (root_spec["rule_uid"] or root_source_name)),
            None,
        )
        if ik_constraint is not None and source_rule:
            rotation_key = _m_visibility.ik_rotation_property_key(source_rule)
            _m_common.set_factor_id_property(rig_obj, rotation_key, 0.0)
            ik_rotation_mechanisms.append((root_spec, ik_pose_bone, ik_constraint, rotation_key))
        # Full Generate starts in the neutral runtime state. The fast refresh
        # does not enter this build path or change either IK switch.
        stretch_key = _m_visibility.stretch_property_key(source_rule)
        _m_common.set_id_property(rig_obj, stretch_key, False)
        for chain_source_name in _m_rig_model.bone_chain_from_root_to_end(
            meta_obj,
            root_source_name,
            spec["source_name"],
        ):
            chain_pose_bone = rig_obj.pose.bones.get(
                f"{_m_common.IK_PREFIX}{chain_source_name}"
            )
            if chain_pose_bone:
                chain_pose_bone.ik_stretch = 0.0
                _m_mechanics.add_factor_driver(
                    chain_pose_bone,
                    "ik_stretch",
                    rig_obj,
                    stretch_key,
                    "0.05 * blend",
                )
                position_bone = rig_obj.pose.bones.get(ik_position_bones.get(chain_pose_bone.name, ""))
                if position_bone:
                    _m_mechanics.add_factor_driver(position_bone, "ik_stretch", rig_obj, stretch_key, "0.05 * blend")

        successor_spec = ik_successor_by_root.get(root_source_name)
        if successor_spec:
            successor_org = rig_obj.pose.bones.get(
                f"{_m_common.ORG_PREFIX}{successor_spec['name']}"
            )
            if successor_org:
                follow_constraint = _m_mechanics.add_copy_transforms_constraint(
                    successor_org,
                    rig_obj,
                    target_name,
                )
                follow_constraint.name = "IK Target Copy Transforms"
                follow_constraint.influence = 0.0
                property_key = _m_visibility.ik_fk_property_key_from_identity(
                    root_spec.get("property_identity") or root_source_name
                )
                _m_mechanics.add_system_influence_driver(
                    follow_constraint,
                    rig_obj,
                    property_key,
                    _m_mechanics.ik_system_expression(
                        root_spec["use_fk"],
                        root_spec.get("use_spline_ik", False),
                    ),
                    root_spec["ik_fk_blend"],
                )

    for (_build_step, (root_spec, ik_tip, ik_constraint, rotation_key)) in _m_mechanics.generation_items(
        ik_rotation_mechanisms, 0.88, 0.88, 'Configuring IK Rotation',
    ):
        yield _build_step
        position_tip = rig_obj.pose.bones[ik_position_bones[ik_tip.name]]
        position_constraint = _m_mechanics.add_ik_constraint(
            position_tip, rig_obj, ik_constraint.subtarget, ik_constraint.chain_count,
            ik_constraint.pole_subtarget,
        )
        position_constraint.name = "IK Position"
        position_constraint.pole_angle = ik_constraint.pole_angle
        # Blender's native orientation weight is floored at 0.01 and can
        # produce a jump at zero. Blend the two solved poses instead.
        _m_mechanics.add_factor_driver(ik_constraint, "use_rotation", rig_obj, rotation_key, "blend > 0.0")
        original = ik_tip
        for _ in range(ik_constraint.chain_count):
            if original is None or original.name not in ik_position_bones:
                break
            position = rig_obj.pose.bones[ik_position_bones[original.name]]
            parent_rotation = original.constraints.get("IK Parent Copy Rotation")
            if parent_rotation:
                _m_mechanics.add_copy_rotation_constraint(
                    position, rig_obj, parent_rotation.subtarget,
                    target_space=parent_rotation.target_space, owner_space=parent_rotation.owner_space,
                )
            source_name = original.name[len(_m_common.IK_PREFIX):]
            org = rig_obj.pose.bones.get(f"{_m_common.ORG_PREFIX}{source_name}")
            existing = org.constraints.get("IK Copy Transforms") if org else None
            if existing:
                existing.subtarget = position.name
                oriented = _m_mechanics.add_copy_transforms_constraint(org, rig_obj, original.name)
                oriented.name = "IK Rotation Blend"
                org.constraints.move(len(org.constraints) - 1, list(org.constraints).index(existing) + 1)
                system_key = _m_visibility.ik_fk_property_key_from_identity(root_spec.get("property_identity") or root_spec["source_name"])
                system_expression = _m_mechanics.ik_system_expression(root_spec["use_fk"], root_spec["use_spline_ik"])
                # Match sequential constraint blending to the original
                # FK/IK/SPL share: a(1-b) = system*(1-rotation).
                _m_mechanics.add_ik_rotation_blend_drivers(existing, oriented, rig_obj, rotation_key,
                                              system_key, system_expression)
            original = original.parent

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.88, 0.89, 'Finishing rig structure',
    ):
        yield _build_step
        if not spec["use_ik"]:
            continue
        org_pose_bone = rig_obj.pose.bones.get(
            f"{_m_common.ORG_PREFIX}{spec['name']}"
        )
        if org_pose_bone is None:
            continue
        copy_scale = org_pose_bone.constraints.new(type="COPY_SCALE")
        copy_scale.name = "Root Copy Scale"
        copy_scale.target = rig_obj
        copy_scale.subtarget = ik_parent_bones.get(
            spec["ik_root_bone"],
            _m_common.ik_parent_bone_name(spec["ik_root_bone"]),
        )
        copy_scale.use_offset = False
        copy_scale.use_x = True
        copy_scale.use_y = False
        copy_scale.use_z = True
        copy_scale.target_space = "WORLD"
        copy_scale.owner_space = "WORLD"
        copy_scale.mute = False
        copy_scale.influence = 0.0
        root_source_name = spec["ik_root_bone"]
        root_spec = ik_root_specs.get(root_source_name, spec)
        source_rule = next(
            (
                rule
                for rule in rules
                if rule.enabled
                and (rule.bone_uid or rule.bone_name)
                == (root_spec["rule_uid"] or root_source_name)
            ),
            None,
        )
        _m_mechanics.add_ik_stretch_driver(copy_scale, rig_obj, source_rule)

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.89, 0.9, 'Finishing rig structure',
    ):
        yield _build_step
        if spec["source_name"] not in stretch_sources:
            continue
        org_pose_bone = rig_obj.pose.bones.get(
            f"{_m_common.ORG_PREFIX}{spec['name']}"
        )
        if org_pose_bone is None or org_pose_bone.parent is None:
            continue
        if not _m_visibility.meta_bone_is_connected_to_parent(
            meta_obj,
            spec["source_name"],
            connector_parent_by_source,
        ):
            continue

        if spec["use_ik"]:
            root_source_name = spec["ik_root_bone"]
        else:
            follow_data = ik_follow_by_source.get(spec["source_name"])
            root_source_name = follow_data[0] if follow_data else ""
        root_spec = ik_root_specs.get(root_source_name)
        if root_spec is None:
            continue
        source_rule = next(
            (
                rule
                for rule in rules
                if rule.enabled
                and (rule.bone_uid or rule.bone_name)
                == (root_spec["rule_uid"] or root_source_name)
            ),
            None,
        )
        if source_rule is None:
            continue

        connection = _m_mechanics.add_copy_location_constraint(
            org_pose_bone,
            rig_obj,
            # Parenting through MCH must not make the rigid IK connection
            # follow a local deformation tweak at the parent's endpoint.
            org_by_mch.get(org_pose_bone.parent.name, org_pose_bone.parent.name),
        )
        connection.name = "No Stretch Connection"
        connection.head_tail = 1.0
        connection.target_space = "WORLD"
        connection.owner_space = "WORLD"
        connection.influence = 1.0
        _m_mechanics.add_ik_stretch_driver(connection, rig_obj, source_rule, rigid=True)

    _m_bb_guidance.configure(
        rig_obj, spec_by_source, org_segments_by_spec, bb_start_segments_by_spec,
        bb_end_segments_by_spec, tweak_points_by_spec, fk_control_name,
        target_controller_by_source, ik_position_bones, ik_root_specs, spline_root_specs,
        ik_follow_by_source, spline_follow_by_source, rules,
    )
    _m_bb_guidance.configure_subdivide_curves(
        rig_obj, subdivide_curves, bb_start_segments_by_spec, bb_end_segments_by_spec,
    )
    if subdivide_curves:
        _m_bb_guidance.configure_subdivide_handle_scale(rig_obj)

    def transfer_source_transform_settings(source_name, destination_names):
        source_pose_bone = meta_obj.pose.bones.get(source_name)
        if source_pose_bone is None:
            return
        for destination_name in dict.fromkeys(destination_names):
            destination_pose_bone = rig_obj.pose.bones.get(destination_name)
            if destination_pose_bone is None:
                continue
            _m_mechanics.copy_pose_transform_settings(
                source_pose_bone,
                destination_pose_bone,
            )

    for (_build_step, spec) in _m_mechanics.generation_items(
        normal_specs, 0.9, 0.91, 'Finishing rig structure',
    ):
        yield _build_step
        destination_names = [f"{_m_common.ORG_PREFIX}{spec['name']}"]
        if spec["use_fk"]:
            destination_names.append(fk_control_name(spec))
            proxy_name = switched_fk_parent_targets.get(spec["source_name"])
            if proxy_name:
                destination_names.append(proxy_name)
        if spec["use_ik"] or spec["source_name"] in ik_follow_by_source:
            destination_names.append(f"{_m_common.IK_PREFIX}{spec['name']}")
        if spec["source_name"] in spline_follow_by_source:
            destination_names.append(f"{_m_common.SPL_PREFIX}{spec['name']}")
        transfer_source_transform_settings(
            spec["source_name"],
            destination_names,
        )

    for (_build_step, spec) in _m_mechanics.generation_items(
        target_specs, 0.91, 0.92, 'Finishing rig structure',
    ):
        yield _build_step
        transfer_source_transform_settings(
            spec["source_name"],
            (
                f"{_m_common.ORG_PREFIX}{spec['name']}",
                target_controller_by_source[spec["source_name"]],
            ),
        )

    for (_build_step, spec) in _m_mechanics.generation_items(
        mch_only_specs, 0.92, 0.93, 'Finishing rig structure',
    ):
        yield _build_step
        transfer_source_transform_settings(
            spec["source_name"],
            (f"{_m_common.MCH_PREFIX}{spec['name']}",),
        )

    for (_build_step, (root_source_name, end_spec)) in _m_mechanics.generation_items(
        ik_end_specs.items(), 0.93, 0.94, 'Finishing rig structure',
    ):
        yield _build_step
        successor_spec = ik_successor_by_root.get(root_source_name)
        source_spec = successor_spec or end_spec
        transfer_source_transform_settings(
            source_spec["source_name"],
            (_m_common.ik_target_bone_name(end_spec["name"]),),
        )

    driver_bone_map = {
        spec["source_name"]: _m_animation.animation_target_name(
            spec,
            target_controller_by_source,
        )
        for spec in specs
    }
    _m_common.set_id_property(
        rig_obj,
        _m_common.RIG_DRIVER_BONE_MAP_KEY,
        json.dumps(
            driver_bone_map,
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    _m_common.delete_id_property(rig_obj, "shot_rig_switch_direction_sources")
    _m_constraints.copy_meta_pose_custom_properties(
        meta_obj,
        rig_obj,
        driver_bone_map,
    )
    for (_build_step, rule) in _m_mechanics.generation_items(
        rules, 0.94, 0.95, 'Finishing rig structure',
    ):
        yield _build_step
        source_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        source_pose_bone = meta_obj.pose.bones.get(source_name)
        rule.custom_properties_ui_available = bool(
            _m_mechanics.pose_bone_user_property_keys(source_pose_bone)
        )
    driver_bone_alias_map = {
        previous_name: driver_bone_map[source_name]
        for source_name, previous_name in previous_driver_bone_map.items()
        if source_name in driver_bone_map and previous_name
    }
    previous_destination_sources = {
        destination_name: source_name
        for source_name, destination_name in previous_driver_bone_map.items()
    }
    for (_build_step, (previous_name, previous_destination)) in _m_mechanics.generation_items(
        previous_driver_alias_map.items(), 0.95, 0.96, 'Finishing rig structure',
    ):
        yield _build_step
        source_name = previous_destination_sources.get(previous_destination)
        if source_name in driver_bone_map:
            driver_bone_alias_map[previous_name] = driver_bone_map[source_name]
    _m_common.set_id_property(
        rig_obj,
        _m_common.RIG_DRIVER_BONE_ALIAS_MAP_KEY,
        json.dumps(
            driver_bone_alias_map,
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    _m_common.set_id_property(
        rig_obj,
        "shot_rig_copied_meta_pose_drivers",
        _m_drivers.copy_meta_pose_drivers(meta_obj, rig_obj),
    )

    _m_common.set_id_property(
        rig_obj,
        "shot_rig_copied_animation_curves",
        0 if preserve_animation else _m_animation.copy_meta_animation_to_rig(
            meta_obj,
            rig_obj,
            specs,
            target_controller_by_source,
        ),
    )
    _m_constraints.move_switch_parent_constraints_last(rig_obj)
    configure_ik_fk_collection_visibility(
        rig_obj,
        ik_root_specs,
        spline_root_specs,
        normal_specs,
        ik_end_specs,
        ik_follow_by_source,
        spline_follow_by_source,
        target_fk_links,
        ik_pole_bones,
    )
    _m_visibility.update_ik_fk_collection_visibility(rig_obj)
    _m_collections.set_pose_bone_transform_locks(
        rig_obj,
        hidden_bone_names,
        ik_parent_bones.values(),
        forced_rotation_scale_locked_names=ik_pole_bones.values(),
    )
    _m_posing.migrate_shot_rig_system_property_channels(rig_obj, rules, preserve_unbound=True)
    # Retarget Blocks live on the RIG object and intentionally survive
    # regeneration. Recreate their bone constraints after the generated
    # bones and copied META constraints have been rebuilt.
    if hasattr(rig_obj, "shot_rig_retarget_rules"):
        for retarget_rule in rig_obj.shot_rig_retarget_rules:
            owner_name = retarget_rule.owner_bone
            if owner_name in rig_obj.pose.bones:
                continue
            if owner_name.startswith(_m_common.FK_PREFIX):
                source_name = _m_common.source_name_from_generated(
                    owner_name,
                    _m_common.FK_PREFIX,
                    ("_SD",),
                )
                migrated_name = _m_common.generated_bone_name(_m_common.FK_PREFIX, source_name)
                if migrated_name in rig_obj.pose.bones:
                    retarget_rule.owner_bone = migrated_name
        _m_retarget.sync_all_retarget_constraints(rig_obj, context)
    _m_constraints.adapt_cross_block_transform_constraints(
        meta_obj, rig_obj, _m_rig_model.build_rule_map(meta_obj, rules),
    )
    _m_common.set_id_property(rig_obj, 'shot_rig_ik_angle_cache', json.dumps(new_angles))
    _m_common.set_id_property(rig_obj, 'shot_rig_ik_cache_reused', reused_angles)
    _m_common.set_id_property(rig_obj, 'shot_rig_ik_cache_calculated', calibrated_angles)
    _m_common.mark_shot_rig_id_properties_overridable(rig_obj)
    yield _m_mechanics.generation_step(1.0, "Rig structure complete")
    return rig_obj


# Runtime dependencies are imported after definitions to break import cycles.
from . import animation as _m_animation
from . import bb_guidance as _m_bb_guidance
from . import blocks as _m_blocks
from . import collections as _m_collections
from . import common as _m_common
from . import constraints as _m_constraints
from . import drivers as _m_drivers
from . import dynamics as _m_dynamics
from . import handlers as _m_handlers
from . import mechanics as _m_mechanics
from . import mixamo as _m_mixamo
from . import operators as _m_operators
from . import pairing as _m_pairing
from . import posing as _m_posing
from . import retarget as _m_retarget
from . import rig_model as _m_rig_model
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import simple_control_joints as _m_simple_control_joints
from . import snap_mapping as _m_snap_mapping
from . import storage as _m_storage
from . import visibility as _m_visibility
from . import weights as _m_weights

from .common import bl_info
