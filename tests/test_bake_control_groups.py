import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_bake_control_groups_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    return module


def make_meta():
    armature = bpy.data.armatures.new("META-BakeGroups_Data")
    meta = bpy.data.objects.new("META-BakeGroups", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    target = armature.edit_bones.new("Target")
    target.head = (0.0, 0.0, 0.0)
    target.tail = (0.0, 0.0, 1.0)
    deform = armature.edit_bones.new("Deform")
    deform.head = (2.0, 0.0, 0.0)
    deform.tail = (2.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_rule(module, props, meta, bone_name):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule.enabled = True
    return rule


def action_paths(module, rig):
    animation_data = rig.animation_data
    action = animation_data.action if animation_data else None
    slot = animation_data.action_slot if animation_data else None
    return {
        fcurve.data_path
        for fcurve in module.iter_action_fcurves(action, slot)
    }


def main():
    module = load_addon()
    assert (
        "source_system"
        not in module.SHOTRIG_OT_bake_current_pose_to_system.bl_rna.properties
    )
    assert not hasattr(bpy.types.Object, "shot_rig_retarget_bake_bbone")
    assert all(
        not prop.is_animatable
        for prop in bpy.types.Object.bl_rna.properties
        if prop.identifier.startswith("shot_rig_retarget_")
    )
    assert all(
        prop.is_overridable
        for prop in bpy.types.Object.bl_rna.properties
        if prop.identifier.startswith("shot_rig_retarget_")
    )
    assert all(
        not prop.is_animatable
        for prop in module.ShotRigRetargetRule.bl_rna.properties
        if prop.identifier != "rna_type"
    )
    non_overridable_rule_properties = [
        prop.identifier
        for prop in module.ShotRigRetargetRule.bl_rna.properties
        if prop.identifier not in {"rna_type", "name"}
        and not prop.is_overridable
    ]
    assert not non_overridable_rule_properties, non_overridable_rule_properties
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    target_rule = add_rule(module, props, meta, "Target")
    target_rule.deform = False
    target_rule.target = True
    target_rule.fk = False
    target_rule.ik = False
    target_rule.spline_ik = False
    target_rule.tweak = False
    deform_rule = add_rule(module, props, meta, "Deform")
    deform_rule.deform = True
    deform_rule.target = False
    deform_rule.fk = False
    deform_rule.ik = False
    deform_rule.spline_ik = False
    deform_rule.tweak = True
    deform_rule.bb_handles = True
    deform_rule.bbone_segments = 2
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-BakeGroups",
        props.bone_rules,
    )
    module.ensure_rig_pair_identity(meta, rig)
    props.rig_object = rig
    props.loaded_meta_name = meta.name
    module.LOADED_META_OBJECTS[props.id_data.as_pointer()] = meta
    module.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    rig.shot_rig_retarget_frame_start = 1
    rig.shot_rig_retarget_frame_end = 2
    rig.shot_rig_retarget_bake_location = True
    rig.shot_rig_retarget_bake_rotation = True
    rig.shot_rig_retarget_bake_scale = False
    rig.shot_rig_retarget_bake_properties = False
    assert not rig.shot_rig_retarget_only_selected

    expected_prefixes = {
        "TGT": (module.CTRL_PREFIX,),
        "TWEAK": (
            module.TWEAK_START_PREFIX,
            module.TWEAK_END_PREFIX,
            module.TWEAK_MERGED_PREFIX,
        ),
        "BB": (module.BBSH_PREFIX, module.BBEH_PREFIX),
    }
    rig.shot_rig_retarget_only_selected = True
    for control_group, prefixes in expected_prefixes.items():
        controls = module.control_group_pose_bones(rig, control_group)
        assert controls, control_group
        assert all(bone.name.startswith(prefixes) for bone in controls)
        for pose_bone in rig.pose.bones:
            pose_bone.select = False
        controls[0].select = True
        result = bpy.ops.shot_rig.bake_control_group(
            control_group=control_group,
        )
        assert "FINISHED" in result, (control_group, result)
        paths = action_paths(module, rig)
        escaped = bpy.utils.escape_identifier(controls[0].name)
        selected_prefix = f'pose.bones["{escaped}"]'
        assert any(path.startswith(selected_prefix) for path in paths)
        for pose_bone in controls[1:]:
            escaped = bpy.utils.escape_identifier(pose_bone.name)
            prefix = f'pose.bones["{escaped}"]'
            assert not any(path.startswith(prefix) for path in paths), (
                control_group,
                pose_bone.name,
            )

    rig.shot_rig_retarget_only_selected = False
    tgt_controls = module.control_group_pose_bones(rig, "TGT")
    result = bpy.ops.shot_rig.bake_control_group(control_group="TGT")
    assert "FINISHED" in result
    paths = action_paths(module, rig)
    for pose_bone in tgt_controls:
        escaped = bpy.utils.escape_identifier(pose_bone.name)
        prefix = f'pose.bones["{escaped}"]'
        assert any(path.startswith(prefix) for path in paths)

    module.unregister()
    print("BAKE_CONTROL_GROUPS_TEST_OK")


if __name__ == "__main__":
    main()
