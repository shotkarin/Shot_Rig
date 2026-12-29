import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import math

import bpy


ADDON_PATH = (
    Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"
)


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_switch_parent_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    return module


def make_meta_armature():
    armature = bpy.data.armatures.new("META-Test_Data")
    meta = bpy.data.objects.new("META-Test", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")

    body = armature.edit_bones.new("Body")
    body.head = (0.0, 0.0, 0.0)
    body.tail = (0.0, 0.0, 1.0)

    head = armature.edit_bones.new("Head")
    head.head = (0.0, 0.0, 1.0)
    head.tail = (0.0, 1.0, 1.0)
    head.parent = body

    eye = armature.edit_bones.new("EyeTarget")
    eye.head = (0.0, 1.0, 1.0)
    eye.tail = (0.0, 1.5, 1.0)
    eye.parent = head

    hidden = armature.edit_bones.new("HiddenDeform")
    hidden.head = (0.0, 0.0, 1.0)
    hidden.tail = (0.0, 0.0, 2.0)
    hidden.parent = body

    world = armature.edit_bones.new("WorldSpace")
    world.head = (0.0, 0.0, 0.0)
    world.tail = (0.0, 1.0, 0.0)

    no_block = armature.edit_bones.new("NoBlock")
    no_block.head = (1.0, 0.0, 0.0)
    no_block.tail = (1.0, 0.0, 1.0)

    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_rule(
    props,
    module,
    meta,
    bone_name,
    *,
    target=False,
    deform=False,
):
    bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = bone_uid
    rule.rig_chain_name = bone_name
    rule.enabled = True
    rule.include_children = False
    rule.deform = deform
    rule.fk = not target
    rule.target = target
    return rule


def main():
    module = load_addon()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    if (
        module.sync_shot_rig_bone_names
        in bpy.app.handlers.depsgraph_update_post
    ):
        bpy.app.handlers.depsgraph_update_post.remove(
            module.sync_shot_rig_bone_names
        )
    assert "REGISTER" not in module.SHOTRIG_OT_set_parent_switch.bl_options
    assert "UNDO" in module.SHOTRIG_OT_set_parent_switch.bl_options
    meta = make_meta_armature()
    limit_location = meta.pose.bones["EyeTarget"].constraints.new(
        type="LIMIT_LOCATION"
    )
    limit_location.name = "Eye Local Limit"
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    body_rule = add_rule(
        props,
        module,
        meta,
        "Body",
        deform=True,
    )
    body_rule.tweak = False
    fk_rule = add_rule(props, module, meta, "Head")
    fk_rule.switch_parent = True
    fk_option = fk_rule.switch_parents.add()
    fk_option.bone_name = "WorldSpace"
    fk_option.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["WorldSpace"],
    )
    world_rule = add_rule(props, module, meta, "WorldSpace")
    world_rule.switch_parent = True
    world_rule.switch_parent_primary_name = "Body"
    hidden_rule = add_rule(
        props,
        module,
        meta,
        "HiddenDeform",
        deform=True,
    )
    hidden_rule.fk = False
    hidden_rule.ik = False
    hidden_rule.spline_ik = False
    hidden_rule.target = False
    hidden_rule.tweak = False
    hidden_rule.switch_parent = True
    target_rule = add_rule(
        props,
        module,
        meta,
        "EyeTarget",
        target=True,
    )
    target_rule.switch_parent = True
    target_rule.block_label = "Eye Parent"
    option = target_rule.switch_parents.add()
    option.bone_name = "WorldSpace"
    option.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["WorldSpace"],
    )
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    module.sync_inherited_rig_chain_names(props.bone_rules)
    assert target_rule.switch_parent_ui_name == "Eye Parent"

    errors = module.validate_rules(meta, props.bone_rules)
    assert not errors, errors
    bpy.context.view_layer.objects.active = meta
    bpy.ops.object.mode_set(mode="EDIT")
    body_edit = meta.data.edit_bones["Body"]
    head_edit = meta.data.edit_bones["Head"]
    no_block_edit = meta.data.edit_bones["NoBlock"]
    for edit_bone in meta.data.edit_bones:
        edit_bone.select = False
        edit_bone.select_head = False
        edit_bone.select_tail = False
    for edit_bone in (body_edit, head_edit):
        edit_bone.select = True
        edit_bone.select_head = True
        edit_bone.select_tail = True
    meta.data.edit_bones.active = head_edit
    assert module.sync_active_rule_index(meta, props)
    assert props.bone_rules[props.active_rule_index].bone_name == "Head"
    assert body_edit.select and head_edit.select

    selection_body_rule_index = next(
        index for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Body"
    )
    props.active_rule_index = selection_body_rule_index
    assert meta.data.edit_bones.active == body_edit
    assert body_edit.select and not head_edit.select

    no_block_edit.select = True
    no_block_edit.select_head = True
    no_block_edit.select_tail = True
    meta.data.edit_bones.active = no_block_edit
    assert module.sync_active_rule_index(meta, props)
    assert props.active_rule_index == -1
    assert body_edit.select and not head_edit.select and no_block_edit.select
    bpy.ops.object.mode_set(mode="OBJECT")

    fk_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "Head"
    )
    world_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "WorldSpace"
    )
    hidden_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "HiddenDeform"
    )
    target_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "EyeTarget"
    )
    option = target_rule.switch_parents[0]
    assert module.switch_parent_display_names(meta, fk_rule) == [
        "Body",
        "Root",
        "WorldSpace",
    ]
    assert fk_rule.switch_parent_original_display == "Body"
    assert module.switch_parent_display_names(meta, target_rule) == [
        "Head",
        "Root",
        "WorldSpace",
    ]
    assert target_rule.switch_parent_original_display == "Head"
    assert module.switch_parent_display_names(meta, world_rule) == [
        "Body",
        "Root",
    ]
    assert "<No Parent>" not in module.switch_parent_display_names(
        meta,
        world_rule,
    )

    stats = module.preview_generation_statistics(
        meta,
        props.bone_rules,
    )
    assert stats["blocks"] == 5, stats
    assert stats["fk_bones"] == 3, stats
    assert stats["fk_systems"] == 3, stats
    assert stats["fk"] == stats["fk_systems"], stats
    assert stats["ik_bones"] == 0, stats
    assert stats["ik_systems"] == 0, stats
    assert stats["spl_bones"] == 0, stats
    assert stats["spl_systems"] == 0, stats
    # Body and WorldSpace share a META head; their ORGs remain distinct switch targets.
    assert stats["tgt"] == 2, stats

    stats_body_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "Body"
    )
    stats_fk_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "Head"
    )
    stats_body_rule.ik = True
    stats_fk_rule.spline_ik = True
    system_stats = module.preview_generation_statistics(
        meta,
        props.bone_rules,
    )
    assert system_stats["fk_systems"] == 3, system_stats
    assert system_stats["ik_systems"] == 1, system_stats
    assert system_stats["spl_systems"] == 1, system_stats
    stats_body_rule.ik = False
    stats_fk_rule.spline_ik = False

    snap_message, snap_severity = module.snap_result_message(
        "SPL",
        "FK",
        "EyeTarget",
        0.11579,
        math.radians(0.026),
        2.0,
    )
    assert snap_severity == "WARNING"
    assert snap_message.splitlines() == [
        "Result: SPL → FK (EyeTarget): pose difference.",
        "Details: Pose match: 94.2%.",
        "Action: For a closer match, unlock the relevant transform channels if the rig allows it.",
    ]
    assert abs(module.snap_accuracy_percent(0.1, 0.0, 2.0) - 95.0) < 1e-6
    assert abs(
        module.snap_accuracy_percent(0.0, math.radians(18.0), 2.0)
        - 90.0
    ) < 1e-6

    serialized = module.serialize_bone_rule_storage(target_rule)
    assert serialized["switch_parents"] == [
        {
            "bone_name": "WorldSpace",
            "bone_uid": option.bone_uid,
        }
    ]
    module.save_bone_rules_to_meta(props, meta, force=True)
    props.bone_rules.clear()
    loaded_count = module.load_bone_rules_from_meta(props, meta)
    assert loaded_count == 5
    fk_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "Head"
    )
    target_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "EyeTarget"
    )
    assert target_rule.switch_parent
    assert target_rule.block_label == "Eye Parent"
    assert [item.bone_name for item in target_rule.switch_parents] == [
        "WorldSpace"
    ]

    property_key = module.parent_switch_property_key(target_rule)
    fk_property_key = module.parent_switch_property_key(fk_rule)
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Test",
        props.bone_rules,
    )
    module.ensure_rig_pair_identity(meta, rig)
    props.rig_object = rig
    controls = {bone.name for bone in rig.data.bones if bone.name.startswith("CTRL-")}
    assert controls == {"CTRL-Body_Parent", "CTRL-EyeTarget"}, controls
    assert len(controls) == stats["tgt"]

    fk_data_bone = rig.data.bones["FK-Head"]
    assert fk_data_bone.parent is None
    fk_pose_bone = rig.pose.bones["FK-Head"]
    fk_constraint = fk_pose_bone.constraints["Switch Parent"]
    assert [item.subtarget for item in fk_constraint.targets] == [
        "ORG-Body",
        "Root",
        "ORG-WorldSpace",
    ]
    assert rig[fk_property_key] == 0

    hidden_rule = next(
        rule for rule in props.bone_rules
        if rule.bone_name == "HiddenDeform"
    )
    assert not module.rule_supports_switch_parent(hidden_rule)
    hidden_org = rig.data.bones["ORG-HiddenDeform"]
    hidden_bridge_name = module.parent_switch_bridge_bone_name(
        "HiddenDeform"
    )
    assert hidden_org.parent.name == hidden_bridge_name
    assert rig.data.bones[hidden_bridge_name].parent is None
    hidden_constraint = (
        rig.pose.bones[hidden_bridge_name]
        .constraints["Switch Parent"]
    )
    assert [item.subtarget for item in hidden_constraint.targets] == [
        "ORG-Body",
        "Root",
    ]
    hidden_property_key = module.parent_switch_property_key(hidden_rule)
    assert hidden_property_key not in rig
    assert rig.data.bones["DEF-HiddenDeform"].parent.name == "DEF-Body"
    rig.pose.bones["FK-Body"].location.x = 0.75
    bpy.context.view_layer.update()
    evaluated_rig = rig.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    )
    location_error, rotation_error = module.pose_matrix_delta(
        evaluated_rig.pose.bones["DEF-HiddenDeform"].matrix,
        evaluated_rig.pose.bones["ORG-HiddenDeform"].matrix,
    )
    assert location_error < 0.0001, location_error
    assert rotation_error < math.radians(0.01), rotation_error
    rig.pose.bones["FK-Body"].location.x = 0.0
    bpy.context.view_layer.update()

    target_data_bone = rig.data.bones["CTRL-EyeTarget"]
    assert target_data_bone.parent is None

    target_pose_bone = rig.pose.bones["CTRL-EyeTarget"]
    constraint = target_pose_bone.constraints["Switch Parent"]
    assert constraint.type == "ARMATURE"
    assert target_pose_bone.constraints[-1] == constraint
    assert target_pose_bone.constraints[0].name == "Eye Local Limit"
    assert len(constraint.targets) == 3
    assert [item.subtarget for item in constraint.targets] == [
        "ORG-Head",
        "Root",
        "ORG-WorldSpace",
    ]

    assert rig[property_key] == 0
    bpy.context.view_layer.update()
    assert tuple(round(item.weight) for item in constraint.targets) == (
        1,
        0,
        0,
    )

    module.set_parent_switch_id_property(
        rig,
        property_key,
        1.0,
        3,
    )
    module.update_parent_switch_constraints(rig)
    bpy.context.view_layer.update()
    evaluated_rig = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    evaluated_constraint = (
        evaluated_rig.pose.bones["CTRL-EyeTarget"]
        .constraints["Switch Parent"]
    )
    evaluated_weights = tuple(
        item.weight for item in evaluated_constraint.targets
    )
    print(
        "SWITCH_PARENT_WEIGHTS",
        rig[property_key],
        tuple(item.weight for item in constraint.targets),
        evaluated_weights,
    )
    assert tuple(round(value) for value in evaluated_weights) == (0, 0, 1)

    module.set_parent_switch_id_property(rig, property_key, 0.25, 3)
    module.update_parent_switch_constraints(rig)
    bpy.context.view_layer.update()
    evaluated_rig = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    blended_weights = tuple(
        item.weight
        for item in (
            evaluated_rig.pose.bones["CTRL-EyeTarget"]
            .constraints["Switch Parent"]
            .targets
        )
    )
    assert all(
        abs(actual - expected) < 0.0001
        for actual, expected in zip(blended_weights, (0.5, 0.5, 0.0))
    ), blended_weights
    assert module.parent_switch_weights(0.5, 4) == (
        0.0,
        0.5,
        0.5,
        0.0,
    )
    assert module.parent_switch_value_for_index(3, 4) == 1.0

    module.set_parent_switch_id_property(rig, property_key, 0, 3)
    module.update_parent_switch_constraints(rig)
    rig.pose.bones["FK-Head"].location.x = 1.0
    bpy.context.view_layer.update()
    parented_x = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["CTRL-EyeTarget"].matrix.translation.x
    )
    module.set_parent_switch_id_property(rig, property_key, 1.0, 3)
    module.update_parent_switch_constraints(rig)
    rig.pose.bones["FK-Head"].location.x = 2.0
    bpy.context.view_layer.update()
    world_parent_x = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["CTRL-EyeTarget"].matrix.translation.x
    )
    assert abs(parented_x - world_parent_x) > 0.5

    before_switch = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["CTRL-EyeTarget"].matrix.copy()
    )
    target_rule_index = next(
        index for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "EyeTarget"
    )
    result = bpy.ops.shot_rig.set_parent_switch(
        rule_index=target_rule_index,
        parent_index=1,
    )
    assert "FINISHED" in result
    after_switch = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["CTRL-EyeTarget"].matrix.copy()
    )
    assert rig[property_key] == 0.5

    repeat_before = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["CTRL-EyeTarget"].matrix.copy()
    )
    result = bpy.ops.shot_rig.set_parent_switch(
        rule_index=target_rule_index,
        parent_index=1,
    )
    assert "FINISHED" in result
    repeat_after = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["CTRL-EyeTarget"].matrix.copy()
    )
    location_error, rotation_error = module.pose_matrix_delta(
        repeat_before,
        repeat_after,
    )
    assert location_error < 0.000001, location_error
    assert rotation_error < math.radians(0.0001), rotation_error

    for parent_index in (0, 2, 1, 0, 1):
        cycle_before = (
            rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
            .pose.bones["CTRL-EyeTarget"].matrix.copy()
        )
        result = bpy.ops.shot_rig.snap_parent_switch(
            rule_index=target_rule_index,
            parent_index=parent_index,
        )
        assert "FINISHED" in result
        cycle_after = (
            rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
            .pose.bones["CTRL-EyeTarget"].matrix.copy()
        )
        location_error, rotation_error = module.pose_matrix_delta(
            cycle_before,
            cycle_after,
        )
        assert location_error < 0.0001, (
            parent_index,
            location_error,
        )
        assert rotation_error < math.radians(0.01), (
            parent_index,
            rotation_error,
        )

    before_fk_switch = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["FK-Head"].matrix.copy()
    )
    fk_rule_index = next(
        index for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Head"
    )
    result = bpy.ops.shot_rig.snap_parent_switch(
        rule_index=fk_rule_index,
        parent_index=1,
    )
    assert "FINISHED" in result
    after_fk_switch = (
        rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        .pose.bones["FK-Head"].matrix.copy()
    )
    location_error, rotation_error = module.pose_matrix_delta(
        before_fk_switch,
        after_fk_switch,
    )
    assert location_error < 0.0001, location_error
    assert rotation_error < math.radians(0.01), rotation_error

    bpy.context.scene.frame_set(1)
    module.set_parent_switch_id_property(rig, property_key, 0, 3)
    module.keyframe_rig_system_property(rig, property_key)
    bpy.context.scene.frame_set(10)
    module.set_parent_switch_id_property(rig, property_key, 1.0, 3)
    module.keyframe_rig_system_property(rig, property_key)
    assert rig.animation_data is not None
    assert rig.animation_data.action is not None
    bpy.context.scene.frame_set(1)
    assert tuple(round(item.weight) for item in constraint.targets) == (
        1,
        0,
        0,
    )
    bpy.context.scene.frame_set(10)
    assert tuple(round(item.weight) for item in constraint.targets) == (
        0,
        0,
        1,
    )

    body_rule_index = next(
        index for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Body"
    )
    head_rule_index = next(
        index for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Head"
    )
    body_rule = props.bone_rules[body_rule_index]
    head_rule = props.bone_rules[head_rule_index]
    body_rule.ik = True
    head_rule.ik = True
    body_rule.generated_ui_order = 0
    head_rule.generated_ui_order = 1
    props.generated_ui_active_rule_index = -1
    props.generated_ui_active_block_kind = ""
    generated_entries = module.generated_ui_block_entries(
        props.bone_rules
    )
    assert generated_entries
    selected_key = module.resolved_generated_ui_active_block(
        props,
        generated_entries,
    )
    props.generated_ui_active_block_kind, props.generated_ui_active_rule_index = selected_key
    assert (
        props.generated_ui_active_block_kind,
        props.generated_ui_active_rule_index,
    ) == ("", -1)
    result = bpy.ops.shot_rig.select_generated_ui_block(
        rule_index=head_rule_index,
    )
    assert "FINISHED" in result
    assert props.generated_ui_active_rule_index == head_rule_index
    result = bpy.ops.shot_rig.move_generated_ui_block(
        direction="UP",
    )
    assert "FINISHED" in result
    ordered_names = [
        rule.bone_name
        for kind, _index, rule in module.generated_ui_block_entries(
            props.bone_rules
        )
        if kind == "SYSTEM"
    ]
    assert ordered_names[:2] == ["Head", "Body"], ordered_names
    result = bpy.ops.shot_rig.toggle_generated_ui_block(
        rule_index=head_rule_index,
    )
    assert "FINISHED" in result
    assert head_rule.generated_ui_hidden

    target_rule_index = next(
        index for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "EyeTarget"
    )
    target_rule = props.bone_rules[target_rule_index]
    assert target_rule.switch_parent_ui_name == "Eye Parent"
    target_rule.switch_parent_ui_name = "Editable Eye Parent"
    assert target_rule.switch_parent_ui_name == "Editable Eye Parent"
    result = bpy.ops.shot_rig.select_generated_ui_block(
        rule_index=target_rule_index,
        block_kind="PARENT",
    )
    assert "FINISHED" in result
    assert props.generated_ui_active_rule_index == target_rule_index
    assert props.generated_ui_active_block_kind == "PARENT"
    result = bpy.ops.shot_rig.move_generated_ui_block(
        direction="UP",
    )
    assert "FINISHED" in result
    result = bpy.ops.shot_rig.toggle_generated_ui_block(
        rule_index=target_rule_index,
        block_kind="PARENT",
    )
    assert "FINISHED" in result
    assert target_rule.switch_parent_ui_hidden

    print("SWITCH_PARENT_TEST_OK")


if __name__ == "__main__":
    main()
