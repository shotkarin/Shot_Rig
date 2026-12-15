# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Build automatic B-Bone tangents from the rig's active systems."""

from collections import defaultdict
from dataclasses import dataclass
import json

from . import common, mechanics, posing, rig_model, visibility


@dataclass(frozen=True)
class Endpoint:
    source: str
    org: str
    handle: str
    start: bool
    manual: bool
    tweak: str


def clear_drivers(rig):
    if rig.animation_data is None:
        return
    tag = f'.constraints["{common.BB_GUIDE_CONSTRAINT_PREFIX}'
    for curve in list(rig.animation_data.drivers):
        if tag in curve.data_path:
            rig.animation_data.drivers.remove(curve)


def rotation_dependencies(rig):
    """Include parents, constraints and the external inputs of chain solvers."""
    graph = defaultdict(set)
    for bone in rig.pose.bones:
        if bone.parent:
            graph[bone.name].add(bone.parent.name)
        for constraint in bone.constraints:
            targets = set()
            if getattr(constraint, "target", None) == rig:
                targets.add(getattr(constraint, "subtarget", ""))
            if getattr(constraint, "pole_target", None) == rig:
                targets.add(getattr(constraint, "pole_subtarget", ""))
            if constraint.type == "ARMATURE":
                targets.update(item.subtarget for item in constraint.targets if item.target == rig)
            if constraint.type == "SPLINE_IK" and constraint.target:
                targets.update(mod.subtarget for mod in constraint.target.modifiers
                               if mod.type == "HOOK" and mod.object == rig)
            targets.discard("")
            graph[bone.name].update(targets)
            if constraint.type in {"IK", "SPLINE_IK"}:
                link = bone.parent
                for _ in range(max(constraint.chain_count - 1, 0)):
                    if link is None:
                        break
                    graph[link.name].update(targets)
                    link = link.parent
    return graph


def depends_on(graph, source, owner):
    remaining = [source]
    seen = set()
    while remaining:
        name = remaining.pop()
        if name == owner:
            return True
        if name not in seen:
            seen.add(name)
            remaining.extend(graph[name] - seen)
    return False


def anchor_after_parent_rotation(bone, rig, orgs=()):
    """Keep the generated location anchor after the guide's pose-space transform."""
    stack = bone.constraints
    guide = stack.get(f"{common.BB_GUIDE_CONSTRAINT_PREFIX}Parent Rotation")
    anchor = stack.get("Copy Location")
    if guide is None or guide.type != "CHILD_OF" or guide.target != rig:
        return
    guide_index = stack.find(guide.name)
    if anchor is None:
        if stack.get(f"{common.BB_GUIDE_CONSTRAINT_PREFIX}ORG Position") is not None:
            return
        # Without Tweak, take the position from the actual endpoint of the
        # ORG segment. Its orientation remains under the automatic guide.
        for org in orgs:
            if org is None:
                continue
            distances = [(bone.bone.head_local - endpoint).length_squared
                         for endpoint in (org.bone.head_local, org.bone.tail_local)]
            if min(distances) > 1e-10:
                continue
            anchor = mechanics.add_copy_location_constraint(bone, rig, org.name)
            anchor.name = f"{common.BB_GUIDE_CONSTRAINT_PREFIX}ORG Position"
            anchor.head_tail = float(distances[1] < distances[0])
            stack.move(len(stack) - 1, guide_index + 1)
            break
        return
    if anchor.type != "COPY_LOCATION" or anchor.target != rig or not anchor.subtarget.startswith("Tweak"):
        return
    anchor_index = stack.find(anchor.name)
    if anchor_index < guide_index:
        # Move only the generated anchor, not any user constraints that
        # already follow the guide. Disabling Child Of's location axes is
        # insufficient: pose-space conversion can still shift the handle.
        stack.move(anchor_index, guide_index)


def repair_position_anchors(rig, org_segments, def_segments, rule_map):
    for bone in rig.pose.bones:
        if (not bone.name.startswith((common.BBSH_PREFIX, common.BBEH_PREFIX))
                or not bone.constraints.get(f"{common.BB_GUIDE_CONSTRAINT_PREFIX}Parent Rotation")):
            continue
        recipe = json.loads(bone.get(common.FAST_SHAPE_BINDING_KEY, "{}"))
        source = recipe.get("transform_source") or recipe.get("source")
        names = org_segments.get(source, ())
        defs = def_segments.get(source, ())
        suffix = bone.name.split("-", 1)[1]
        deform = common.DEF_PREFIX + suffix
        if deform in defs and len(names) == len(defs):
            index = defs.index(deform)
            if getattr(rule_map.get(source), "switch_direction", False):
                index = len(names) - 1 - index
            names = (names[index],)
        anchor_after_parent_rotation(bone, rig, (
            rig.pose.bones.get(name) for name in names
        ))


def configure_subdivide_curves(rig, curves, starts, ends):
    """Sample an independent, unsplit B-Bone, not the output DEF chain."""
    if not curves:
        return
    bones = rig.pose.bones
    graph = rotation_dependencies(rig)
    for source, (guide_name, samples) in curves.items():
        start, end = starts[source][0], ends[source][-1]
        if any(depends_on(graph, endpoint, carrier) for endpoint in (start, end)
               for carrier, _ in samples):
            # A reused endpoint may be downstream of this source. In that
            # case keep the carrier's linear fallback rather than feed back.
            continue
        guide = bones[guide_name]
        guide.bone.bbone_handle_type_start = guide.bone.bbone_handle_type_end = "TANGENT"
        guide.bone.bbone_custom_handle_start = bones[start].bone
        guide.bone.bbone_custom_handle_end = bones[end].bone
        mechanics.add_mch_constraints(guide, rig, start, end)
        graph[guide_name].update((start, end))
        for carrier_name, factor in samples:
            carrier = bones[carrier_name]
            for label in ("Start", "End"):
                carrier.constraints.remove(carrier.constraints[f"Tweak Interpolation Location {label}"])
            sample = carrier.constraints.new("COPY_TRANSFORMS")
            sample.name = "Tweak Curve Sample"
            sample.target, sample.subtarget = rig, guide_name
            sample.owner_space = sample.target_space = "WORLD"
            sample.head_tail, sample.use_bbone_shape = factor, True
            carrier.constraints.move(len(carrier.constraints) - 1, 0)
            graph[carrier_name].add(guide_name)


def configure_subdivide_handle_scale(rig):
    """Transfer explicit Tweak scale without baking it into the parent space."""
    for handle in rig.pose.bones:
        if not handle.bone.get("shot_rig_subdivide_curve_handle"):
            continue
        tweak = handle.parent
        if not tweak or not tweak.bone.get("shot_rig_subdivide_curve"):
            continue
        # Blender reads the handle's *local* scale for B-Bone thickness and
        # ease. Inherited scale does not count; do not apply it a second time.
        handle.bone.inherit_scale = "NONE"
        scale = next((c for c in handle.constraints if c.type == "COPY_SCALE"
                      and c.name == common.SUBDIVIDE_BB_SCALE_CONSTRAINT), None)
        if scale is None:
            scale = handle.constraints.new("COPY_SCALE")
            scale.name = common.SUBDIVIDE_BB_SCALE_CONSTRAINT
            handle.constraints.move(len(handle.constraints) - 1, 0)
        scale.target, scale.subtarget = rig, tweak.name
        scale.owner_space = scale.target_space = "LOCAL"
        # Multiply the Tweak scale with any existing manual BB scale.
        scale.use_offset = True


def configure(rig, specs, segment_orgs, starts, ends, tweaks, fk_name, ctrl_names,
              ik_positions, ik_roots, spline_roots, ik_follow, spline_follow, rules):
    """Add the sampled bend once per safe shared Tweak, or on its own handle."""
    bones = rig.pose.bones
    points = defaultdict(list)
    for spec in specs.values():
        name = spec["name"]
        if name not in starts:
            continue
        path = tweaks.get(name, ())
        orgs = segment_orgs[name]
        if spec["switch_direction"]:
            orgs = orgs[::-1]
        for i, (start, end) in enumerate(zip(starts[name], ends[name])):
            for handle, index, at_start in ((start, i, True), (end, i + 1, False)):
                if bones[handle].bone.get("shot_rig_subdivide_curve_handle"):
                    continue
                tweak = path[index] if index < len(path) else ""
                use_manual = not spec["smooth_bb_angle"]
                edge = Endpoint(spec["source_name"], orgs[i], handle, at_start, use_manual, tweak)
                points[rig_model.point_key(bones[handle].bone.head_local)].append(edge)
    if not any(not edge.manual for edges in points.values() for edge in edges):
        return

    graph = rotation_dependencies(rig)
    rotation_keys = {(rule.bone_uid or rule.bone_name): visibility.ik_rotation_property_key(rule)
                     for rule in rules if rule.enabled and rule.ik}

    def samples(edge):
        source = edge.source
        spec = specs[source]
        if spec["is_target"]:
            return [("CTRL", ctrl_names[source], "", "1.0", "")]

        ik_core = ik_roots.get(spec.get("ik_root_bone")) if spec["use_ik"] else None
        spline_core = spline_roots.get(spec.get("spline_root_bone")) if spec["use_spline_ik"] else None
        ik_follow_data = ik_follow.get(source)
        spl_follow_data = spline_follow.get(source)
        ik_root = ik_core or (ik_roots.get(ik_follow_data[0]) if ik_follow_data else None)
        spl_root = spline_core or (spline_roots.get(spl_follow_data[0]) if spl_follow_data else None)
        root = ik_root or spl_root
        fallback = [("ORG", edge.org, "", "1.0", "")]
        # The simulated rotation lives on the evaluated result, never on the FK
        # input. The ORG already includes the current FK/IK/SPL blend.
        if spec.get("use_damped_track"):
            return [("ORG", segment_orgs[spec["name"]][0], "", "1.0", "")]
        if root is None:
            return [("FK", fk_name(spec), "", "1.0", "")] if spec["use_fk"] else fallback
        has_fk, has_ik, has_spl = root["use_fk"], root["use_ik"], root["use_spline_ik"]
        key = visibility.ik_fk_property_key_from_identity(root["property_identity"] or root["source_name"])
        if key not in rig:
            key = ""
        result = []
        if has_fk and spec["use_fk"]:
            result.append(("FK", fk_name(spec), key, mechanics.fk_system_expression(has_ik, has_spl), ""))
        if ik_root:
            expression = mechanics.ik_system_expression(has_fk, has_spl)
            raw_ik = common.IK_PREFIX + spec["name"]
            position_ik = ik_positions.get(raw_ik)
            rotation_key = rotation_keys.get(root["rule_uid"], "")
            if ik_core and position_ik and rotation_key in rig:
                # ADD constraints accumulate; use the raw weights instead of
                # the sequential REPLACE compensation used by ORG.
                factor = "min(1.0, max(0.0, rotation))"
                result.append(("IK Position", position_ik, key, f"({expression}) * (1.0 - {factor})", rotation_key))
                result.append(("IK Rotation", raw_ik, key, f"({expression}) * {factor}", rotation_key))
            else:
                if ik_follow_data and source == ik_follow_data[2]:
                    raw_ik = common.ik_target_bone_name(ik_follow_data[1]["name"])
                result.append(("IK", raw_ik, key, expression, ""))
        if spl_root:
            result.append(("SPL", edge.org, key, mechanics.spl_system_expression(has_fk, has_ik), ""))
        return result or fallback

    def apply(owner, joint):
        for i, edge in enumerate(joint):
            weight = 1.0 if i == 0 else 0.5
            for label, target, key, expression, rotation_key in samples(edge):
                if target not in bones or depends_on(graph, target, owner):
                    continue
                constraint = mechanics.add_copy_rotation_constraint(
                    bones[owner], rig, target, target_space="LOCAL_OWNER_ORIENT", owner_space="LOCAL",
                )
                constraint.name = f"{common.BB_GUIDE_CONSTRAINT_PREFIX}{label} {'Incoming' if i == 0 else 'Bend'}"
                constraint.mix_mode = "ADD"
                if key or rotation_key:
                    driver = mechanics.add_factor_driver(
                        constraint, "influence", rig, key or rotation_key, f"{weight} * ({expression})",
                    )
                    if rotation_key:
                        variable = driver.variables.new()
                        variable.name, variable.type = "rotation", "SINGLE_PROP"
                        variable.targets[0].id = rig
                        variable.targets[0].data_path = posing.id_property_data_path(rotation_key)
                else:
                    constraint.influence = weight
                graph[owner].add(target)

    def shared_control_parent(joint):
        # Switch Direction can route FK through a proxy while ORG retains its
        # original parent. Find the shared frame above the sampled rotations
        # (excluding the samples themselves so their local angles aren't counted twice).
        targets = {target for edge in joint for _, target, _, _, _ in samples(edge) if target in bones}

        def parents(name):
            bone = bones[name]
            while bone.parent and bone.bone.use_inherit_rotation:
                bone = bone.parent
                yield bone.name

        paths = [tuple(parents(name)) for name in sorted(targets)]
        if not paths:
            return None
        common_parents = set(paths[0]).intersection(*paths[1:])
        return next((bones[name] for name in paths[0] if name in common_parents), None)

    def follow_parent_space(edge, joint, control_parent):
        # Local system angles describe the bend, not the rotation of the
        # whole limb. Restore the upstream pose rotation explicitly because
        # these handles cannot inherit rotation from their own ORG parents.
        owner = edge.handle
        base_org = segment_orgs[specs[joint[0].source]["name"]][0]
        parent = control_parent or bones[base_org].parent
        while parent and depends_on(graph, parent.name, owner):
            parent = parent.parent
        if parent is None:
            parent = bones.get(common.ROOT_BONE_NAME)
        if parent is None or depends_on(graph, parent.name, owner):
            return
        space = bones[owner].constraints.new("CHILD_OF")
        space.name = f"{common.BB_GUIDE_CONSTRAINT_PREFIX}Parent Rotation"
        space.target, space.subtarget = rig, parent.name
        space.target_space = space.owner_space = "POSE"
        space.use_location_x = space.use_location_y = space.use_location_z = False
        space.use_scale_x = space.use_scale_y = space.use_scale_z = False
        space.set_inverse_pending = False
        space.inverse_matrix = parent.bone.matrix_local.inverted()
        org = bones.get(edge.org)
        anchor_after_parent_rotation(bones[owner], rig, (org,) if not depends_on(graph, edge.org, owner) else ())
        graph[owner].add(parent.name)

    for edges in points.values():
        automatic = [edge for edge in edges if not edge.manual]
        if not automatic:
            continue
        incoming, outgoing = (next((e for e in edges if e.start == start), None) for start in (False, True))
        pair = None
        if (len(edges) == 2 and incoming and outgoing
                and (incoming.source == outgoing.source or specs[outgoing.source]["parent"] == incoming.source)):
            pair = (incoming,) if incoming.source == outgoing.source else (incoming, outgoing)
        guide_tweak = automatic[0].tweak
        if (guide_tweak and len(automatic) == len(edges) and (len(edges) == 1 or pair)
                and all(edge.tweak == guide_tweak for edge in edges)):
            if not bones[guide_tweak].bone.get("shot_rig_tweak_aim_target"):
                apply(guide_tweak, pair or (automatic[0],))
        else:
            for edge in automatic:
                apply(edge.handle, pair or (edge,))
        shared_parent = shared_control_parent(pair) if pair and any(
            specs[node.source]["switch_direction"] for node in pair
        ) else None
        for edge in automatic:
            joint = pair or (edge,)
            parent = shared_parent
            if not pair and specs[edge.source]["switch_direction"]:
                parent = shared_control_parent(joint)
            follow_parent_space(edge, joint, parent)
