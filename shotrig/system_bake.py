# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Transfer evaluated rig animation without feeding output keys into the source."""

from dataclasses import dataclass
from math import tau

import bpy
from mathutils import Euler, Quaternion, Vector

from . import animation, common, dynamics, posing, snap_mapping, visibility


@dataclass(frozen=True)
class Chain:
    rule: object
    bones: tuple
    followers: tuple
    org_names: tuple
    controls: tuple
    shared: dict


def plan_chains(context, rig, meta, rules, target, rule_index, selected):
    result = {}
    for i, rule in enumerate(rules):
        if (rule_index >= 0 and i != rule_index or not rule.enabled or rule.target
                or not posing.rule_supports_system(rule, target)
                or sum((rule.fk, rule.ik, rule.spline_ik)) < 2):
            continue
        chain = visibility.rule_ik_chain_names(meta, rule, rules)
        followers = posing.ik_follow_chain_names(meta, rule, rules)
        controls = posing.target_system_pose_bones(context, rig, meta, rule, rules, target)
        key = visibility.ik_fk_property_key(rule)
        if not (chain and controls and key in rig):
            continue
        shared = (posing.shared_snap_controls(rig, rules, followers, rule)
                  if target in {"FK", "IK"} and rule.fk and rule.ik else {})
        if selected is not None:
            # A user animating in IK normally has an IK control selected, not
            # one of the hidden FK controls. Select complete chains in either mode.
            if not any(bone.name in selected for bone in shared) and not any(
                       control.name in selected for system in ("FK", "IK", "SPL")
                       if posing.rule_supports_system(rule, system)
                       for control in posing.target_system_pose_bones(context, rig, meta, rule, rules, system)):
                continue
        org_names = posing.org_segment_names_for_sources(rig, [*chain, *followers])
        result.setdefault(key, Chain(rule, tuple(chain), tuple(followers), tuple(org_names), tuple(controls), shared))
    # Match parents before downstream blocks even if the UI order was changed.
    return sorted(result.values(), key=lambda plan: len(rig.data.bones[plan.org_names[0]].parent_recursive)
                  if plan.org_names and plan.org_names[0] in rig.data.bones else 0)


def rotation_channel(bone):
    return {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
        bone.rotation_mode, "rotation_euler",
    )


def control_channels(bone):
    return {path: tuple(getattr(bone, path)) for path in ("location", rotation_channel(bone), "scale")}


def continuous_rotation(values, previous, mode):
    if mode == "QUATERNION":
        return tuple(-v for v in values) if Quaternion(values).dot(Quaternion(previous)) < 0 else values
    if mode == "AXIS_ANGLE":
        # Equivalent axis-angle values can differ by a sign or full turns.
        angle, axis = values[0], Vector(values[1:])
        if axis.dot(Vector(previous[1:])) < 0:
            angle, axis = -angle, -axis
        angle += round((previous[0] - angle) / tau) * tau
        return (angle, *axis)
    compatible = Euler(values, mode)
    compatible.make_compatible(Euler(previous, mode))
    return tuple(compatible)


def match_chain(context, rig, meta, plan, target, desired, *, rotations=True):
    source = posing.current_chain_system(rig, plan.rule)
    if source == target:
        value = posing.system_value_for_rule(plan.rule, target)
        if abs(posing.runtime_ik_fk_value(rig, plan.rule) - value) > 1e-8:
            posing.set_bake_system_value(context, rig, plan.rule, value)
        return plan.controls
    if target == "SPL":
        changed = posing.snap_spline_controls_to_matrices(context, rig, meta, plan.rule, plan.bones, desired)
        if not changed:
            return None
        posing.set_bake_system_value(context, rig, plan.rule, posing.system_value_for_rule(plan.rule, target))
        return [*changed, *posing.snap_follow_controls(context, rig, common.SPL_PREFIX, plan.followers, desired)]
    if (source == "FK" and target == "IK" and snap_mapping.for_system(rig, plan.rule)
            and posing._reuse_matching_ik(context, rig, plan.rule, plan.bones, plan.followers,
                                         desired, plan.shared if rotations else {}, baking=True)):
        return plan.controls
    return posing.SHOTRIG_OT_snap_ik_fk.match_pose(
        context, rig, plan.rule, plan.bones, plan.followers, desired,
        "IK_TO_FK" if target == "FK" else "FK_TO_IK", source, target, baking=True,
        shared=plan.shared if rotations and source in {"FK", "IK"} else None,
    )


def sample_frames(context, rig, meta, plans, target, frames, guards, channels, extra_keys):
    scene = context.scene
    system_keys = {visibility.ik_fk_property_key(plan.rule) for plan in plans}
    property_keys = tuple(sorted(system_keys | set(extra_keys)))
    controls = {bone.name: bone for plan in plans for bone in plan.controls}
    shared = {bone.name: bone for plan in plans for bone in plan.shared if "ROTATION" in channels}
    rotation_only = shared.keys() - controls.keys()
    controls.update(shared)
    helpers = {}
    if target == "FK" and dynamics.is_baked(rig, "FK"):
        helpers = {bone.get("shot_rig_dynamic_input"): rig.pose.bones[bone.name]
                   for bone in rig.data.bones if bone.get("shot_rig_dynamic_input") in controls}
        controls.update((bone.name, bone) for bone in helpers.values())
    helper_names = {bone.name for bone in helpers.values()}
    output = {}
    reference = {}
    required_scale = set()
    last_rotations = {}
    matrix_names = tuple(dict.fromkeys(name for plan in plans for name in plan.org_names))
    deform_names = tuple(bone.name for bone in rig.data.bones if bone.use_deform) or matrix_names

    def rows(pose_samples, properties):
        values = {posing.id_property_data_path(key): (key, (value,)) for key, value in properties.items()}
        for name, bone in controls.items():
            for path, channel in (("location", "LOCATION"), (rotation_channel(bone), "ROTATION"), ("scale", "SCALE")):
                if name in rotation_only and channel != "ROTATION":
                    continue
                if name in helper_names and channel == "SCALE":
                    continue
                if name in helper_names or channel in channels or (target == "FK" and channel == "SCALE"):
                    values[bone.path_from_id(path)] = (name, pose_samples[name][path])
        return values

    # Preserve the source's system and destination channels on either side.
    for frame in guards:
        scene.frame_set(frame)
        output[frame] = rows({name: control_channels(bone) for name, bone in controls.items()},
                             {key: rig[key] for key in property_keys})
    for frame in frames:
        scene.frame_set(frame)
        properties = {key: rig[key] for key in property_keys}
        matrices = posing.evaluated_pose_matrices(context, rig, (*matrix_names, *deform_names))
        reference[frame] = {name: matrices[name] for name in deform_names if name in matrices}
        # Don't leave a temporary transform on an unkeyed control between samples.
        saved = {name: control_channels(bone) for name, bone in controls.items()}
        try:
            for plan in plans:
                desired = {name: matrices[name] for name in plan.org_names if name in matrices}
                # The matched pose already contains the visible simulation.
                # Do not add a previously hidden FK offset after switching.
                if helpers and posing.current_chain_system(rig, plan.rule) != "FK":
                    for bone in plan.controls:
                        if helper := helpers.get(bone.name):
                            helper.location = (0., 0., 0.)
                            helper.rotation_quaternion = (1., 0., 0., 0.)
                    context.view_layer.update()
                changed = match_chain(context, rig, meta, plan, target, desired, rotations="ROTATION" in channels)
                if not changed:
                    raise ValueError(f"{plan.rule.bone_name}: could not match {target} on frame {frame}.")
            for plan in plans:
                if abs(posing.runtime_ik_fk_value(rig, plan.rule) - posing.system_value_for_rule(plan.rule, target)) > 1e-6:
                    raise ValueError(f"{plan.rule.bone_name}: failed to activate {target} on frame {frame}.")
            fitted = {name: control_channels(bone) for name, bone in controls.items()}
            if "ROTATION" in channels:
                for name, values in fitted.items():
                    bone = controls[name]
                    path = rotation_channel(bone)
                    if name in last_rotations:
                        values[path] = continuous_rotation(values[path], last_rotations[name], bone.rotation_mode)
                    last_rotations[name] = values[path]
            if target == "FK" and "SCALE" not in channels:
                # FK cannot reach a stretched (or compressed) IK pose without
                # the changed scale axes. Leave the other scale F-Curves alone.
                for name, values in fitted.items():
                    path = controls[name].path_from_id("scale")
                    required_scale.update((path, i) for i, (a, b) in enumerate(zip(saved[name]["scale"], values["scale"]))
                                          if abs(a - b) > 1e-5)
            output[frame] = rows(fitted, {key: rig[key] for key in property_keys})
        finally:
            for name, values in saved.items():
                for path, value in values.items():
                    if tuple(getattr(controls[name], path)) != value:
                        setattr(controls[name], path, value)
            for key, value in properties.items():
                rig[key] = value
            rig.update_tag()
    return output, reference, {posing.id_property_data_path(key) for key in system_keys}, required_scale


def write_action(context, rig, target, output, frames, guards, switch_paths, required_scale, channels, reference):
    anim = rig.animation_data_create()
    source = anim.action
    slot = anim.action_slot
    baked = source.copy() if source else bpy.data.actions.new(common.baked_action_name(rig.name))
    if source:
        baked.name = common.baked_action_name(source.name)
    try:
        anim.action = baked
        if slot is not None:
            anim.action_slot_handle = slot.handle
        existing = {(f.data_path, f.array_index): f for f in animation.iter_action_fcurves(baked, anim.action_slot)}
        template = output[frames[0]]
        bake_frames = set(frames)
        for path, (group, values) in template.items():
            for i in range(len(values)):
                if path.endswith(".scale") and "SCALE" not in channels and (path, i) not in required_scale:
                    continue
                curve = existing.get((path, i)) or baked.fcurve_ensure_for_datablock(
                    rig, path, index=i, group_name=group,
                )
                points = curve.keyframe_points
                if curve.sampled_points or any(not modifier.mute for modifier in curve.modifiers):
                    raise ValueError(f"Bake channel has samples or F-Curve modifiers: {path}.")
                old_points = list(points)
                right_mode = next((point.interpolation for point in reversed(old_points)
                                   if point.co.x <= guards[1]), "LINEAR")
                for point in reversed(old_points):
                    if frames[0] <= point.co.x <= frames[-1]:
                        points.remove(point, fast=True)
                for frame in (*guards, *frames):
                    point = points.insert(frame, output[frame][path][1][i], options={"FAST"})
                    if frame in bake_frames or (path in switch_paths and frame == guards[0]):
                        point.interpolation = "CONSTANT" if path in switch_paths else "LINEAR"
                    elif frame == guards[1]:
                        point.interpolation = right_mode
                curve.update_autoflags(rig)
                curve.update()
        measured = measure_playback(context, rig, reference, {path: template[path][1][0] for path in switch_paths})
    except Exception:
        anim.action = source
        if slot is not None:
            anim.action_slot = slot
        bpy.data.actions.remove(baked)
        raise
    if source is not None and common.id_data_is_editable(source):
        source.use_fake_user = True
    return measured


def measure_playback(context, rig, reference, switch_values):
    worst = (100.0, False)
    for frame, desired in reference.items():
        context.scene.frame_set(frame)
        evaluated = rig.evaluated_get(context.evaluated_depsgraph_get())
        if any(abs(evaluated.path_resolve(path) - value) > 1e-6 for path, value in switch_values.items()):
            raise ValueError(f"The baked system switch did not take effect on frame {frame}.")
        loc, rot, size = posing.snap_pose_error(context, rig, desired)
        match = posing.snap_accuracy_percent(loc, rot, size)
        notice = match < 99.95 or posing.snap_has_residual_notice(loc, rot, size)
        worst = min(worst[0], match), worst[1] or notice
    return worst
