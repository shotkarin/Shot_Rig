# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig mechanics."""

import bpy
import math
import time

def set_parent(edit_bones, child_name, parent_name, use_connect=False):
    child = edit_bones.get(child_name)
    parent = edit_bones.get(parent_name)
    if child and parent:
        child.parent = parent
        # The synthetic Root supplies hierarchy, not a rest-position joint.
        child.use_connect = use_connect and parent.name != _m_common.ROOT_BONE_NAME

def clear_edit_bone_selection(armature_obj):
    for bone in armature_obj.data.edit_bones:
        bone.select = False
        bone.select_head = False
        bone.select_tail = False
    armature_obj.data.edit_bones.active = None

def add_copy_location_constraint(pose_bone, target_obj, subtarget):
    constraint = pose_bone.constraints.new(type="COPY_LOCATION")
    constraint.target = target_obj
    constraint.subtarget = subtarget
    return constraint

def add_bb_constraints(pose_bone, target_obj, subtarget):
    add_copy_location_constraint(pose_bone, target_obj, subtarget)

    copy_rotation = pose_bone.constraints.new(type="COPY_ROTATION")
    copy_rotation.target = target_obj
    copy_rotation.subtarget = subtarget
    copy_rotation.mix_mode = "ADD"
    copy_rotation.target_space = "LOCAL_OWNER_ORIENT"
    copy_rotation.owner_space = "LOCAL"

    copy_scale = pose_bone.constraints.new(type="COPY_SCALE")
    copy_scale.target = target_obj
    copy_scale.subtarget = subtarget
    copy_scale.use_offset = True
    copy_scale.target_space = "LOCAL_OWNER_ORIENT"
    copy_scale.owner_space = "LOCAL"

def add_mch_constraints(
    pose_bone, target_obj, start_subtarget, end_subtarget, *, isolate_start=False,
):
    location = add_copy_location_constraint(pose_bone, target_obj, start_subtarget)
    if isolate_start:
        location.mute = True

    stretch = pose_bone.constraints.new(type="STRETCH_TO")
    stretch.target = target_obj
    stretch.subtarget = end_subtarget
    stretch.volume = "NO_VOLUME"

def clear_generated_tweak_aim_drivers(rig_obj):
    """Remove only our channel-forwarding drivers before replacing bones."""
    for bone in rig_obj.pose.bones:
        if bone.bone.get("shot_rig_tweak_aim") or bone.bone.get("shot_rig_tweak_position"):
            for axis in range(3):
                bone.driver_remove("location", axis)


def drive_tweak_position_sample(rig, sample, tweak):
    # Read the animator's channels, not the evaluated control matrix. A
    # neighbour must be able to read this point without depending on its aim.
    for axis in range(3):
        driver = sample.driver_add("location", axis).driver
        driver.type = "SCRIPTED"
        while driver.variables:
            driver.variables.remove(driver.variables[0])
        variable = driver.variables.new()
        variable.name, variable.type = "offset", "SINGLE_PROP"
        variable.targets[0].id = rig
        variable.targets[0].data_path = tweak.path_from_id("location") + f"[{axis}]"
        driver.expression = "offset"


def guide_subdivide_tweak_tangent(rig, aim, previous_name, next_name):
    # Aim forward, then rotate halfway toward the incoming direction. The
    # shared tangent bisects the two segment directions even after local edits.
    for suffix, target, axis, influence in (
        ("Outgoing", next_name, "TRACK_Y", 1.0),
        ("Incoming", previous_name, "TRACK_NEGATIVE_Y", .5),
    ):
        track = aim.constraints.new("DAMPED_TRACK")
        track.name = f"Subdivide Tweak Tangent {suffix}"
        track.target, track.subtarget = rig, target
        track.track_axis, track.influence = axis, influence

def is_solver_driver(rig_obj, fcurve):
    """Identify Shot_Rig solver channels even after an old IK → FK remap."""
    path = fcurve.data_path
    if path.endswith(".ik_stretch"):
        key, expression = '["shot_rig_stretch_', "0.05 * blend"
    elif path.endswith('.constraints["IK"].use_rotation'):
        key, expression = '["shot_rig_ik_rotation_', "blend > 0.0"
    else:
        return False
    driver = fcurve.driver
    if driver.expression != expression or len(driver.variables) != 1:
        return False
    variable = driver.variables[0]
    return (variable.type == "SINGLE_PROP" and variable.name == "blend"
            and variable.targets[0].id == rig_obj and variable.targets[0].data_path.startswith(key))


def clear_generated_ik_rotation_drivers(rig_obj):
    """Remove generated IK channels, including stale copies on FK controls."""
    animation = rig_obj.animation_data
    if animation is None:
        return
    for fcurve in list(animation.drivers):
        path = fcurve.data_path
        if (path.startswith(f'pose.bones["{_m_common.MCH_IK_POSITION_PREFIX}') and path.endswith(".ik_stretch")
                or path.startswith(f'pose.bones["{_m_common.ORG_PREFIX}') and path.endswith('constraints["IK Rotation Blend"].influence')
                or path.startswith((f'pose.bones["{_m_common.IK_PREFIX}', f'pose.bones["{_m_common.FK_PREFIX}'))
                and is_solver_driver(rig_obj, fcurve)):
            animation.drivers.remove(fcurve)

def configure_automatic_bbone_handles(def_bone):
    if def_bone is None:
        return
    def_bone.bbone_handle_type_start = "AUTO"
    def_bone.bbone_handle_type_end = "AUTO"
    def_bone.bbone_custom_handle_start = None
    def_bone.bbone_custom_handle_end = None
    for axis in range(3):
        def_bone.bbone_handle_use_scale_start[axis] = False
        def_bone.bbone_handle_use_scale_end[axis] = False
    def_bone.bbone_handle_use_ease_start = False
    def_bone.bbone_handle_use_ease_end = False

def add_def_constraints(pose_bone, target_obj, mch_subtarget):
    add_copy_transforms_constraint(pose_bone, target_obj, mch_subtarget)

def add_ik_constraint(pose_bone, target_obj, target_subtarget, chain_count, pole_subtarget=""):
    constraint = pose_bone.constraints.new(type="IK")
    constraint.target = target_obj
    constraint.subtarget = target_subtarget
    constraint.chain_count = chain_count
    if pole_subtarget:
        constraint.pole_target = target_obj
        constraint.pole_subtarget = pole_subtarget
    return constraint

def signed_angle_around_axis(source, target, axis):
    source = source.normalized()
    target = target.normalized()
    axis = axis.normalized()
    return math.atan2(axis.dot(source.cross(target)), source.dot(target))

def calculate_ik_pole_angle(rig_obj, chain_source_names, pole_name):
    chain_bones = [
        rig_obj.data.bones.get(f"{_m_common.IK_PREFIX}{source_name}")
        for source_name in chain_source_names
    ]
    chain_bones = [bone for bone in chain_bones if bone]
    pole_pose_bone = rig_obj.pose.bones.get(pole_name)
    if len(chain_bones) < 2 or pole_pose_bone is None:
        return 0.0

    root_bone = chain_bones[0]
    start = root_bone.head_local
    end = chain_bones[-1].tail_local
    chain_axis = end - start
    root_axis = root_bone.tail_local - root_bone.head_local
    if (
        chain_axis.length_squared <= 0.000001
        or root_axis.length_squared <= 0.000001
    ):
        return 0.0

    pole_vector = pole_pose_bone.head - start
    pole_normal = chain_axis.cross(pole_vector)
    projected_pole_axis = pole_normal.cross(root_axis)
    root_x_axis = root_bone.x_axis
    if (
        pole_normal.length_squared <= 0.000001
        or projected_pole_axis.length_squared <= 0.000001
        or root_x_axis.length_squared <= 0.000001
    ):
        return 0.0

    projected_pole_axis.normalize()
    root_x_axis.normalize()
    angle = root_x_axis.angle(projected_pole_axis)
    if root_x_axis.cross(projected_pole_axis).dot(root_axis) < 0.0:
        angle = -angle
    return angle

def generation_step(fraction, stage, detail="", span=0.0):
    return {"fraction": max(0.0, min(1.0, fraction)), "stage": stage,
            "detail": detail, "span": span}

def generation_items(items, start, end, stage):
    sequence = tuple(items)
    span = (end - start) / max(1, len(sequence))
    for index, item in enumerate(sequence):
        yield generation_step(start + span * index, stage,
                              f"{index + 1}/{len(sequence)}", span), item

def generation_substeps(iterator, start, end):
    while True:
        try:
            step = next(iterator)
        except StopIteration as completed:
            return completed.value
        yield generation_step(start + (end - start) * step["fraction"],
                              step["stage"], step.get("detail", ""),
                              (end - start) * step.get("span", 0.0))

def consume_generation_steps(iterator):
    """Keep the original blocking API for explicit EXEC_DEFAULT/background use."""
    while True:
        try:
            next(iterator)
        except StopIteration as completed:
            return completed.value

def generation_running():
    return bool(_m_common.GENERATION_PROGRESS.get("running"))

def update_generation_progress(context, step):
    state = _m_common.GENERATION_PROGRESS
    state["fraction"] = max(state.get("fraction", 0.0), step["fraction"])
    state["stage"], state["detail"] = step["stage"], step.get("detail", "")
    state["updates"] = state.get("updates", 0) + 1
    if not bpy.app.background:
        context.window_manager.progress_update(state["fraction"] * 100)

def redraw_generation_info(context):
    # Updating a small progress bar must not force a full shaded/MultiRes
    # viewport redraw after every IK sample on a production character.
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                for region in area.regions:
                    if region.type == "UI":
                        region.tag_redraw()

def draw_generation_progress(layout, context):
    state = _m_common.GENERATION_PROGRESS
    if not state or state.get("scene") != context.scene.as_pointer():
        return
    if not state.get("running"):
        meta_obj = _m_common.get_props(context).meta_object
        if meta_obj is None or meta_obj.name != state.get("meta_name"):
            return
    elapsed = (time.perf_counter() - state["started_at"] if state.get("running")
               else state.get("elapsed", 0.0))
    operation = _m_localization.interface(state["operation"])
    layout.progress(factor=state["fraction"], type="BAR",
                    text=f"{operation} — {state['fraction'] * 100:.1f}%")
    stage = state["stage"]
    caption, separator, name = stage.partition(": ")
    if separator and caption in {"Calibrating IK", "IK calibration complete"}:
        stage = _m_localization.interface(caption) + separator + name
    _m_common.draw_wrapped_ui_text(layout, context, stage, width_fraction=.9, translation="interface")
    detail = state.get("detail", "")
    if detail.startswith("Angle sample "):
        sample, separator, total = detail.removeprefix("Angle sample ").partition("/")
        if separator:
            detail = _m_localization.interface("Angle sample {sample}/{total}", sample=sample, total=total)
    duration = _m_localization.interface("{elapsed} s", elapsed=f"{elapsed:.1f}")
    layout.label(text=f"{detail}   {duration}".strip(), translate=False)
    if state.get("running"):
        _m_common.draw_wrapped_ui_text(layout, context, "Generation in progress; editing is paused.",
                                      width_fraction=.9, translation="interface")

def calibrate_ik_pole_angle(context, rig_obj, chain_source_names, ik_constraint):
    return consume_generation_steps(iter_calibrate_ik_pole_angle(
        context, rig_obj, chain_source_names, ik_constraint,
    ))

def iter_calibrate_ik_pole_angle(
    context,
    rig_obj,
    chain_source_names,
    ik_constraint,
):
    ik_names = [
        f"{_m_common.IK_PREFIX}{source_name}"
        for source_name in chain_source_names
        if f"{_m_common.IK_PREFIX}{source_name}" in rig_obj.pose.bones
    ]
    if not ik_names:
        return ik_constraint.pole_angle

    reference_matrices = {
        f"{_m_common.IK_PREFIX}{source_name}": rig_obj.data.bones[
            f"{_m_common.ORG_PREFIX}{source_name}"
        ].matrix_local.copy()
        for source_name in chain_source_names
        if (
            f"{_m_common.IK_PREFIX}{source_name}" in rig_obj.pose.bones
            and f"{_m_common.ORG_PREFIX}{source_name}" in rig_obj.data.bones
        )
    }
    if not reference_matrices:
        return ik_constraint.pole_angle

    chain_length = max(
        sum(rig_obj.pose.bones[name].length for name in ik_names),
        0.001,
    )

    def evaluate(angle):
        ik_constraint.pole_angle = angle
        context.view_layer.update()
        matrices = _m_posing.evaluated_pose_matrices(
            context,
            rig_obj,
            tuple(reference_matrices),
        )
        score = 0.0
        for bone_name, reference_matrix in reference_matrices.items():
            matrix = matrices.get(bone_name)
            if matrix is None:
                continue
            location_error, rotation_error = _m_posing.pose_matrix_delta(
                matrix,
                reference_matrix,
            )
            score = max(
                score,
                rotation_error + location_error / chain_length,
            )
        return score

    sample_count = 24
    step = (2.0 * math.pi) / sample_count
    best_angle = -math.pi
    best_score = math.inf
    completed_evaluations = 0
    for sample_index in range(sample_count):
        angle = -math.pi + sample_index * step
        score = evaluate(angle)
        completed_evaluations += 1
        yield generation_step(completed_evaluations / 49, "Calibrating IK: " + chain_source_names[0], f"Angle sample {completed_evaluations}/49")
        if score < best_score:
            best_angle = angle
            best_score = score

    for _iteration in range(8):
        step *= 0.5
        for angle in (
            best_angle - step,
            best_angle,
            best_angle + step,
        ):
            score = evaluate(angle)
            completed_evaluations += 1
            yield generation_step(completed_evaluations / 49, "Calibrating IK: " + chain_source_names[0], f"Angle sample {completed_evaluations}/49")
            if score < best_score:
                best_angle = angle
                best_score = score

    ik_constraint.pole_angle = best_angle
    context.view_layer.update()
    yield generation_step(1.0, "IK calibration complete: " + chain_source_names[0], "Angle sample 49/49")
    return best_angle

def automatic_ik_pole_position(chain_specs):
    if len(chain_specs) < 2:
        return None

    start = chain_specs[0]["head"]
    end = chain_specs[-1]["tail"]
    chain_axis = end - start
    if chain_axis.length_squared <= 0.000001:
        return None

    best_joint = None
    best_offset = None
    best_offset_length = 0.0
    for spec in chain_specs[1:]:
        joint = spec["head"]
        projected = start + chain_axis * (
            (joint - start).dot(chain_axis) / chain_axis.length_squared
        )
        offset = joint - projected
        if offset.length_squared > best_offset_length:
            best_joint = joint
            best_offset = offset
            best_offset_length = offset.length_squared

    if (
        best_joint is None
        or best_offset is None
        or best_offset.length_squared <= 0.000001
    ):
        return None

    chain_length = sum(
        (spec["tail"] - spec["head"]).length
        for spec in chain_specs
    )
    distance = max(
        chain_length * 0.5,
        math.sqrt(best_offset_length) * 2.0,
        0.1,
    )
    return best_joint + best_offset.normalized() * distance

def add_damped_track_constraint(
    pose_bone,
    target_obj,
    subtarget,
    influence=0.9,
    target_space=None,
    owner_space=None,
):
    constraint = pose_bone.constraints.new(type="DAMPED_TRACK")
    constraint.target = target_obj
    constraint.subtarget = subtarget
    constraint.influence = influence
    if target_space:
        constraint.target_space = target_space
    if owner_space:
        constraint.owner_space = owner_space
    return constraint

def add_copy_rotation_constraint(
    pose_bone,
    target_obj,
    subtarget,
    target_space="LOCAL",
    owner_space="LOCAL",
):
    constraint = pose_bone.constraints.new(type="COPY_ROTATION")
    constraint.target = target_obj
    constraint.subtarget = subtarget
    constraint.mix_mode = "REPLACE"
    constraint.target_space = target_space
    constraint.owner_space = owner_space
    return constraint

def add_copy_transforms_constraint(pose_bone, target_obj, subtarget):
    copy_transforms = pose_bone.constraints.new(type="COPY_TRANSFORMS")
    copy_transforms.target = target_obj
    copy_transforms.subtarget = subtarget
    copy_transforms.mix_mode = "REPLACE"
    copy_transforms.target_space = "WORLD"
    copy_transforms.owner_space = "WORLD"
    return copy_transforms

def add_factor_driver(target_data, data_path, rig_obj, property_key, expression="blend"):
    fcurve = target_data.driver_add(data_path)
    driver = fcurve.driver
    driver.type = "SCRIPTED"
    variable = driver.variables.new()
    variable.name = "blend"
    target = variable.targets[0]
    target.id = rig_obj
    target.data_path = _m_posing.id_property_data_path(property_key)
    driver.expression = expression
    return driver

def add_system_influence_driver(
    constraint,
    rig_obj,
    property_key,
    expression,
    default_value=0.0,
):
    _m_common.set_factor_id_property(rig_obj, property_key, default_value)
    add_factor_driver(
        constraint,
        "influence",
        rig_obj,
        property_key,
        expression,
    )

def add_ik_stretch_driver(constraint, rig_obj, rule, *, rigid=False):
    """Stretch corrections belong to the IK share, not the whole ORG stack."""
    stretch_key = _m_visibility.stretch_property_key(rule)
    if not _m_visibility.rule_uses_system_switch_property(rule):
        add_factor_driver(constraint, "influence", rig_obj, stretch_key,
                          "1.0 - blend" if rigid else "blend")
        return
    driver = add_factor_driver(constraint, "influence", rig_obj, _m_visibility.ik_fk_property_key(rule))
    variable = driver.variables.new()
    variable.name = "stretch"
    variable.targets[0].id = rig_obj
    variable.targets[0].data_path = _m_posing.id_property_data_path(stretch_key)
    share = ik_system_expression(rule.fk, rule.spline_ik)
    # IK Copy Transforms already blends the solver's transverse scale.
    # A second blend would leave part of that unwanted X/Z stretch behind.
    driver.expression = (f"({share}) * (1.0 - stretch)" if rigid
                         else f"stretch if ({share}) > 0.0 else 0.0")


def add_ik_rotation_blend_drivers(position, oriented, rig_obj, rotation_key,
                                  system_key, system_expression):
    position.driver_remove("influence")
    system = f"({system_expression})"
    rotation = "min(1.0, max(0.0, rotation))"
    oriented_share = f"({system} * {rotation})"
    for constraint, expression in (
        (position, f"{system} * (1.0 - {rotation}) / max(1e-12, 1.0 - {oriented_share})"),
        (oriented, oriented_share),
    ):
        driver = add_factor_driver(constraint, "influence", rig_obj, system_key)
        variable = driver.variables.new()
        variable.name = "rotation"
        variable.targets[0].id = rig_obj
        variable.targets[0].data_path = _m_posing.id_property_data_path(rotation_key)
        driver.expression = expression

def ik_system_expression(has_fk, has_spl):
    if has_fk and has_spl:
        return "blend * 2.0 if blend < 0.5 else max(0.0, 2.0 - blend * 2.0)"
    if has_fk:
        return "blend"
    if has_spl:
        return "1.0 - blend"
    return "1.0"

def fk_system_expression(has_ik, has_spl):
    if has_ik and has_spl:
        return "1.0 - min(1.0, blend * 2.0)"
    if has_ik or has_spl:
        return "1.0 - blend"
    return "1.0"

def spl_system_expression(has_fk, has_ik):
    if has_fk and has_ik:
        return "0.0 if blend < 0.5 else (blend - 0.5) * 2.0"
    if has_fk or has_ik:
        return "blend"
    return "1.0"

def ik_chain_count(spec_by_source, root_source_name, end_source_name):
    count = 0
    current = end_source_name

    while current in spec_by_source:
        count += 1
        if current == root_source_name:
            return count
        current = spec_by_source[current]["parent"]

    root_spec = spec_by_source.get(root_source_name)
    if not root_spec or not root_spec.get("switch_direction"):
        return 0

    current = end_source_name
    count = 0
    visited = set()
    while current in spec_by_source and current not in visited:
        visited.add(current)
        count += 1
        if current == root_source_name:
            return count
        children = [
            source_name
            for source_name, spec in spec_by_source.items()
            if (
                spec.get("parent") == current
                and spec.get("ik_root_bone") == root_source_name
            )
        ]
        if len(children) != 1:
            break
        current = children[0]

    return 0

def ik_chain_end_specs(normal_specs):
    specs_by_root = {}
    for spec in normal_specs:
        if spec["use_ik"] and spec["ik_root_bone"]:
            specs_by_root.setdefault(spec["ik_root_bone"], []).append(spec)

    result = {}
    for root_source_name, chain_specs in specs_by_root.items():
        chain_names = {spec["source_name"] for spec in chain_specs}
        root_spec = next(
            (
                spec
                for spec in chain_specs
                if spec["source_name"] == root_source_name
            ),
            None,
        )
        if root_spec and root_spec.get("switch_direction"):
            ends = [
                spec
                for spec in chain_specs
                if spec["parent"] not in chain_names
            ]
        else:
            parent_names = {
                spec["parent"]
                for spec in chain_specs
                if spec["parent"] in chain_names
            }
            ends = [
                spec
                for spec in chain_specs
                if spec["source_name"] not in parent_names
            ]
        if len(ends) == 1:
            result[root_source_name] = ends[0]
    return result

def ik_successor_specs(normal_specs, ik_end_specs):
    result = {}
    for root_source_name, end_spec in ik_end_specs.items():
        for spec in normal_specs:
            if (
                spec["parent"] == end_spec["source_name"]
                and spec["rule_uid"] != end_spec["rule_uid"]
                and spec["use_fk"]
                and not spec["use_ik"]
                and not spec.get("use_spline_ik")
                and not spec["is_target"]
            ):
                result[root_source_name] = spec
                break
    return result

def ik_follow_specs(normal_specs, ik_end_specs, successor_by_root):
    result = {}

    for root_source_name, successor_spec in successor_by_root.items():
        end_spec = ik_end_specs.get(root_source_name)
        if end_spec:
            result[successor_spec["source_name"]] = (
                root_source_name,
                end_spec,
                successor_spec["source_name"],
            )

    changed = True
    while changed:
        changed = False
        for spec in normal_specs:
            if spec["source_name"] in result:
                continue
            parent_data = result.get(spec["parent"])
            if (
                parent_data
                and spec["use_fk"]
                and not spec["use_ik"]
                and not spec.get("use_spline_ik")
                and not spec["is_target"]
            ):
                result[spec["source_name"]] = parent_data
                changed = True

    return result

def target_fk_constraint_links(meta_obj, rule_map):
    """Infer visibility only when all known constraint consumers are FK controls."""
    candidates = {
        name for name, rule in rule_map.items()
        if rule.target and not _m_rig_model.rule_hides_generated_features(meta_obj, rule, name)
        and not meta_obj.data.bones[name].children
    }
    links, ambiguous = {}, set()
    if not candidates:
        return links
    for bone in meta_obj.pose.bones:
        rule = rule_map.get(bone.name)
        for con in bone.constraints:
            if con.type == "ARMATURE":
                ambiguous.update(slot.subtarget for slot in con.targets
                                 if slot.target == meta_obj and slot.subtarget in candidates)
            if (getattr(con, "pole_target", None) == meta_obj
                    and con.pole_subtarget in candidates):
                ambiguous.add(con.pole_subtarget)
            name = getattr(con, "subtarget", "")
            if name not in candidates or getattr(con, "target", None) != meta_obj:
                continue
            if (rule and rule.fk and rule.ik and not rule.target
                    and con.type in {"COPY_ROTATION", "COPY_SCALE", "COPY_TRANSFORMS", "TRANSFORM"}):
                links.setdefault(name, set()).add(_m_visibility.ik_fk_property_key(rule))
            else:
                ambiguous.add(name)
    return {name: sorted(keys) for name, keys in links.items() if name not in ambiguous}

def generated_constraint_subtarget(
    source_subtarget,
    controller_kind,
    rig_obj,
    spec_by_source,
    target_controller_by_source,
):
    if not source_subtarget:
        return ""

    target_spec = spec_by_source.get(source_subtarget)
    if target_spec is None:
        return ""

    if target_spec["is_target"]:
        candidate = target_controller_by_source.get(source_subtarget, "")
        return candidate if rig_obj.pose.bones.get(candidate) else ""
    if target_spec.get("use_mch_only"):
        candidate = f"{_m_common.MCH_PREFIX}{target_spec['name']}"
        return candidate if rig_obj.pose.bones.get(candidate) else ""

    candidates = []
    if controller_kind == "FK":
        candidates.append(
            _m_common.existing_control_bone_name(
                rig_obj,
                _m_common.FK_PREFIX,
                target_spec["name"],
            )
        )
    elif controller_kind == "IK":
        candidates.append(f"{_m_common.IK_PREFIX}{target_spec['name']}")
    candidates.append(f"{_m_common.ORG_PREFIX}{target_spec['name']}")

    for candidate in candidates:
        if rig_obj.pose.bones.get(candidate):
            return candidate
    return ""

def remapped_constraint_target(
    source_target,
    source_subtarget,
    controller_kind,
    meta_obj,
    rig_obj,
    spec_by_source,
    target_controller_by_source,
):
    remapped_subtarget = (
        generated_constraint_subtarget(
            source_subtarget,
            controller_kind,
            rig_obj,
            spec_by_source,
            target_controller_by_source,
        )
        if source_target == meta_obj
        else ""
    )
    target_obj = (
        rig_obj
        if source_target == meta_obj
        and (remapped_subtarget or not source_subtarget)
        else source_target
    )
    return target_obj, remapped_subtarget or source_subtarget

def copy_constraint_space_properties(source_constraint, destination):
    for identifier in (
        "target_space",
        "owner_space",
        "mix_mode",
        "euler_order",
        "target_space_object",
        "owner_space_object",
    ):
        if not hasattr(source_constraint, identifier):
            continue
        try:
            setattr(
                destination,
                identifier,
                getattr(source_constraint, identifier),
            )
        except (AttributeError, TypeError, ValueError):
            continue

def copy_armature_constraint_targets(
    source_constraint,
    destination,
    controller_kind,
    meta_obj,
    rig_obj,
    spec_by_source,
    target_controller_by_source,
):
    if source_constraint.type != "ARMATURE":
        return
    try:
        while destination.targets:
            destination.targets.remove(destination.targets[0])
    except (AttributeError, RuntimeError):
        return

    for source_target in source_constraint.targets:
        try:
            destination_target = destination.targets.new()
        except RuntimeError:
            continue
        target_obj, subtarget = remapped_constraint_target(
            source_target.target,
            source_target.subtarget,
            controller_kind,
            meta_obj,
            rig_obj,
            spec_by_source,
            target_controller_by_source,
        )
        try:
            destination_target.target = target_obj
            destination_target.subtarget = subtarget
            destination_target.weight = source_target.weight
        except (AttributeError, TypeError, ValueError):
            continue

def copy_pose_transform_settings(source_pose_bone, destination_pose_bone):
    destination_pose_bone.rotation_mode = source_pose_bone.rotation_mode
    copy_pose_transform_locks(source_pose_bone, destination_pose_bone)


def copy_pose_transform_locks(source_pose_bone, destination_pose_bone):
    """Refresh channel protection without reinterpreting existing rotation keys."""
    for identifier in (
        "lock_location",
        "lock_rotation",
        "lock_scale",
        "lock_rotation_w",
        "lock_rotations_4d",
    ):
        value = getattr(source_pose_bone, identifier)
        current = getattr(destination_pose_bone, identifier)
        if not isinstance(value, bool):
            value, current = tuple(value), tuple(current)
        if current != value:
            setattr(destination_pose_bone, identifier, value)

def id_property_plain_value(value):
    if hasattr(value, "to_dict"):
        return {
            key: id_property_plain_value(item)
            for key, item in value.to_dict().items()
        }
    if hasattr(value, "to_list"):
        return [id_property_plain_value(item) for item in value.to_list()]
    return value

def pose_bone_user_property_keys(pose_bone):
    if pose_bone is None:
        return []
    try:
        result = []
        for key in pose_bone.keys():
            property_name = str(key)
            if (
                property_name == "_RNA_UI"
                or property_name in _m_common.TECHNICAL_POSE_PROPERTY_NAMES
                or property_name.startswith(
                    ("shot_rig_",) + _m_common.TECHNICAL_POSE_PROPERTY_PREFIXES
                )
            ):
                continue
            value = pose_bone.get(key)
            # Nested IDProperty groups are configuration payloads rather than
            # animator-facing values and cannot be represented as one control.
            if hasattr(value, "to_dict"):
                continue
            result.append(property_name)
        return result
    except (AttributeError, ReferenceError, TypeError):
        return []


# Runtime dependencies are imported after definitions to break import cycles.
from . import common as _m_common
from . import localization as _m_localization
from . import posing as _m_posing
from . import rig_model as _m_rig_model
from . import visibility as _m_visibility

from .common import bl_info
