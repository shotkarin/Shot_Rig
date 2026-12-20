# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Explicit META links for IK goals and the shared bend of FK/IK followers."""

import json

from . import animation, bb_guidance, common, mechanics, posing, rig_model, shapes, visibility


STATE_KEY = "shot_rig_snap_mapping"
LOCAL_SPACES = {"LOCAL", "LOCAL_OWNER_ORIENT"}


def state(rig):
    if rig is None:
        return {}
    try:
        data = json.loads(rig.get(STATE_KEY, "{}"))
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def rotation_links(owner, armature, source):
    if owner:
        for con in owner.constraints:
            if (not con.mute and con.type in {"TRANSFORM", "COPY_ROTATION"}
                    and con.target == armature and con.subtarget == source
                    and (con.type != "TRANSFORM" or con.map_to == "ROTATION")):
                yield con


def for_system(rig, system):
    """Use the generated configuration, not pending edits on META."""
    plan = state(rig).get("plan", {})
    return next((item for item in plan.values() if item["system"] == system.bone_name), {})


def local_inputs(bone, rig):
    return {con.subtarget for con in bone.constraints
            if not con.mute and getattr(con, "target", None) == rig
            and getattr(con, "subtarget", "") and con.target_space in LOCAL_SPACES} if bone else set()


def links(item):
    # 0.72 stored its sole pair directly on the system.
    return item.get("links", [item] if "control" in item else [])


def migrate(meta, rig, rules):
    """Translate old opt-ins once. Do not infer driver logic from constraint names."""
    from . import generation
    if not rig or rig == meta or not rig.pose:
        return
    pending = [r for r in rules if r.enabled and r.ik and not r.snap_migrated]
    if not pending:
        return
    old = {r.bone_name: r for r in rules if r.enabled and r.target and r.snap_shared_rotation}
    manual = generation.manual_ik_goal_parents(rig)
    manual = generation.snapshot_kept_ik_goal_parents(rig, set(manual))
    owners = rig_model.build_rule_map(meta, rules)
    converted = set()
    for rule in pending:
        chain = visibility.rule_ik_chain_names(meta, rule, rules)
        if not chain:
            continue
        goal = common.ik_target_bone_name(chain[-1])
        if goal not in rig.pose.bones:
            continue
        unresolved = False
        if (not (rule.snap_mapping and rule.snap_parent) and rule.keep_rig_overrides
                and rule.keep_rig_relations and goal in manual):
            parent = manual[goal]
            unresolved = True
            for name, owner in owners.items():
                prefix = common.CTRL_PREFIX if owner.target else common.MCH_PREFIX
                if not owner.target and any((owner.fk, owner.ik, owner.spline_ik, owner.tweak, owner.deform)):
                    continue
                if common.generated_bone_name(prefix, name) == parent:
                    rule.snap_parent = name
                    rule.snap_mapping = True
                    unresolved = False
                    break
        if rule.fk and old and not rule.snap_compensate:
            followers = posing.ik_follow_chain_names(meta, rule, rules)[1:]
            for name in old:
                ctrl = common.generated_bone_name(common.CTRL_PREFIX, name)
                if not any(all(ctrl in local_inputs(posing.snap_control_for_source(rig, prefix, follower), rig)
                               for prefix in (common.FK_PREFIX, common.IK_PREFIX)) for follower in followers):
                    continue
                link = rule.snap_links.add() if rule.snap_compensate else rule
                link.snap_controller = name
                link.snap_source = ""
                rule.snap_mapping = rule.snap_compensate = True
                converted.add(name)
        rule.snap_migrated = not unresolved
    for name in converted:
        old[name].snap_shared_rotation = False


def build_plan(meta, rules):
    active = [r for r in rules if r.enabled and r.ik and r.snap_mapping]
    if not active:
        return {}
    owners = rig_model.build_rule_map(meta, rules)
    graph = bb_guidance.rotation_dependencies(meta)
    for r in rules:
        if r.enabled and r.relations and r.switch_parent:
            graph[r.bone_name].update(shapes.resolved_switch_parent_names(meta, r))
    plan = {}
    assigned = set()
    for rule in active:
        label = f"IK Target Setup ({rule.bone_name}): "
        chain = visibility.rule_ik_chain_names(meta, rule, rules)
        if not chain:
            raise ValueError(label + "no IK chain.")
        goal = common.ik_target_bone_name(chain[-1])
        parent = rule.snap_parent
        rotate = rule.fk and rule.snap_compensate
        if not parent and not rotate:
            raise ValueError(label + "choose an IK Target Parent or enable Rotation Compensation.")
        fields = [(rule, "snap_parent")] if parent else []
        if rotate:
            for link in (rule, *rule.snap_links):
                fields.append((link, "snap_controller"))
                if link.snap_source:
                    fields.append((link, "snap_source"))
        for link, field in fields:
            name = getattr(link, field)
            uid = getattr(link, field + "_uid")
            if (name not in owners or (uid and meta.data.bones[name].get(common.BONE_UID_KEY) != uid)):
                raise ValueError(label + f"choose a generated META bone for {rule.bl_rna.properties[field].name}: {name}.")
        item = {"system": rule.bone_name}
        if parent:
            owner = owners[parent]
            if owner.target:
                prefix = common.CTRL_PREFIX
            elif not any((owner.fk, owner.ik, owner.spline_ik, owner.tweak, owner.deform)):
                prefix = common.MCH_PREFIX
            else:
                raise ValueError(label + f"{parent} must generate a Simple Control or a mechanism-only MCH.")
            # A goal is an input to its entire solver. Include previously
            # planned links so two valid-looking chains cannot parent each other.
            if any(bb_guidance.depends_on(graph, parent, name) for name in chain):
                raise ValueError(label + f"IK Target Parent {parent} would create a dependency cycle.")
            for name in chain:
                graph[name].add(parent)
            item["parent"] = common.generated_bone_name(prefix, parent)
        for link in ((rule, *rule.snap_links) if rotate else ()):
            control, source = link.snap_controller, link.snap_source
            if not owners[control].target or (source and not owners[source].target) or control == source:
                raise ValueError(label + "choose two different Simple Controls.")
            if control in assigned:
                raise ValueError(label + f"{control} already belongs to another IK Target Setup.")
            assigned.add(control)
            if source and bb_guidance.depends_on(graph, source, control):
                raise ValueError(label + f"{source} depends on {control}.")
            if source and not any(rotation_links(meta.pose.bones.get(control), meta, source)):
                raise ValueError(label + f"no active Transformation (rotation) or Copy Rotation from {source} on {control}.")
            followers = posing.ik_follow_chain_names(meta, rule, rules)[1:]
            if source and not any(control in local_inputs(meta.pose.bones.get(name), meta) for name in followers):
                raise ValueError(label + f"no FK/IK follower reads {control} in local space.")
            entry = dict(control=common.generated_bone_name(common.CTRL_PREFIX, control),
                         source=common.generated_bone_name(common.CTRL_PREFIX, source) if source else "",
                         key=visibility.ik_fk_property_key(rule),
                         expression=mechanics.ik_system_expression(rule.fk, rule.spline_ik))
            item.setdefault("links", []).append(entry)
        plan[goal] = item
    return plan


def parents(plan):
    return {goal: item["parent"] for goal, item in plan.items() if "parent" in item}


def managed_curve(curve, rig, record):
    """Do not mistake hand-authored or subsequently edited drivers for ours."""
    driver = curve.driver
    if (driver.type != "SCRIPTED" or driver.expression != record["expression"]
            or len(driver.variables) != 1 or curve.mute or curve.modifiers):
        return False
    var = driver.variables[0]
    return (var.name == "sr_snap_ik" and var.type == "SINGLE_PROP"
            and var.targets[0].id == rig and var.targets[0].data_path == record["path"])


def install(rig, plan):
    """Drive only the declared pair; avoid changing existing driver expressions."""
    managed = {}
    warnings = []
    anim = rig.animation_data
    keyed = set()
    driven = [link for system in plan.values() for link in links(system) if link["source"]]
    if anim and driven:
        clips = [anim, *(strip for track in anim.nla_tracks for strip in track.strips if strip.action)]
        keyed = {curve.data_path for clip in clips
                 for curve in animation.iter_action_fcurves(clip.action, clip.action_slot)}
    for item in driven:
        bone = rig.pose.bones.get(item["control"])
        constraints = list(rotation_links(bone, rig, item["source"]))
        if not constraints or item["key"] not in rig:
            warnings.append(f"IK Target Setup: check constraints on {item['control']}.")
            continue
        for con in constraints:
            path = con.path_from_id("influence")
            if anim and anim.drivers.find(path):
                continue
            if path in keyed:
                warnings.append(f"IK Target Setup: kept animated Influence on {item['control']} / {con.name}.")
                continue
            strength = con.influence
            expression = item["expression"].replace("blend", "sr_snap_ik")
            if strength != 1.0:
                expression = f"{strength!r} * ({expression})"
            driver = mechanics.add_factor_driver(con, "influence", rig, item["key"])
            driver.variables[0].name = "sr_snap_ik"
            driver.expression = expression
            managed[path] = dict(strength=strength, expression=expression,
                                 path=driver.variables[0].targets[0].data_path)
    if plan:
        common.set_id_property(rig, STATE_KEY, json.dumps(dict(plan=plan, managed=managed)), overridable=False)
    else:
        common.delete_id_property(rig, STATE_KEY)
    common.IK_FK_VISIBILITY_CACHE.pop(rig.as_pointer(), None)
    return warnings


def check_refresh(meta, rig, rules):
    plan = build_plan(meta, rules)
    saved = state(rig)
    if saved.get("plan", {}) != plan:
        raise ValueError("IK Target Setup changed. Use Generate RIG to rebuild IK parents and drivers.")
    for name, parent in parents(plan).items():
        bone = rig.data.bones.get(name)
        if not bone or not bone.parent or bone.parent.name != parent:
            raise ValueError(f"IK Target Setup: use Generate RIG to restore {name} → {parent}.")
    for path in saved.get("managed", {}):
        if not rig.animation_data or not rig.animation_data.drivers.find(path):
            raise ValueError("IK Target Setup driver missing. Use Generate RIG to rebuild it.")
    return plan


def check_constraints(meta, rig, rule_map, controls, cache):
    # Fast refresh must never remove/recreate the owner of a mapped driver.
    # Only the evaluated Influence is expected to differ between poses.
    from . import generation, rules
    bindings = json.loads(rig.get(common.FAST_CONSTRAINT_BINDINGS_KEY, "{}"))
    managed = json.loads(rig.get(common.RIG_META_CONSTRAINT_MAP_KEY, "{}"))
    for name in controls:
        source = bindings.get(name, [None])[0]
        if source and rules.keeps_rig_override(rule_map[source], "constraints"):
            continue
        signature = cache.get("constraints", {}).get(name)
        if source and signature:
            before = json.loads(signature)
            after = json.loads(generation.fast_constraint_signature(meta, rig, source, name, managed))
            driven = {con.name for con in rig.pose.bones[name].constraints
                      if rig.animation_data and rig.animation_data.drivers.find(con.path_from_id("influence"))}
            for record in (before, after):
                for con in record[1]:
                    if con["name"] in driven:
                        con["properties"].pop("influence", None)
            if before == after:
                continue
        raise ValueError(f"IK Target Setup constraints changed on {name}. Use Generate RIG.")
