import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import uuid

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_retarget_bake_per_block_test",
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


def make_armature(name, bone_names):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for index, bone_name in enumerate(bone_names):
        bone = data.edit_bones.new(bone_name)
        bone.head = (index * 2.0, 0.0, 0.0)
        bone.tail = (index * 2.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def action_paths(module, rig):
    animation_data = rig.animation_data
    action = animation_data.action if animation_data else None
    slot = animation_data.action_slot if animation_data else None
    return {
        fcurve.data_path
        for fcurve in module.iter_action_fcurves(action, slot)
    }


def add_rule(module, rig, owner_bone, target_bone, channels):
    rule = rig.shot_rig_retarget_rules.add()
    rule.uid = uuid.uuid4().hex
    rule.owner_bone = owner_bone
    rule.target_bone = target_bone
    rule.bake_location = "LOCATION" in channels
    rule.bake_rotation = "ROTATION" in channels
    rule.bake_scale = "SCALE" in channels
    rule.bake_properties = "PROPS" in channels
    return rule


def main():
    module = load_addon()
    rig = make_armature("RIG-PerBlockBake", ("A", "B"))
    target = make_armature("Target-PerBlockBake", ("TA", "TB"))
    rig.shot_rig_retarget_target = target

    location_rule = add_rule(
        module,
        rig,
        "A",
        "TA",
        {"LOCATION"},
    )
    rotation_rule = add_rule(
        module,
        rig,
        "B",
        "TB",
        {"ROTATION"},
    )

    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    module.sync_all_retarget_constraints(rig, bpy.context)
    assert "FINISHED" in bpy.ops.shot_rig.set_all_blocks_enabled(
        target="RETARGET",
        enabled=False,
    )
    assert all(
        constraint.mute
        for pose_bone in rig.pose.bones
        for constraint in pose_bone.constraints
    )
    assert "FINISHED" in bpy.ops.shot_rig.set_all_blocks_enabled(
        target="RETARGET",
        enabled=True,
    )
    assert all(rule.enabled for rule in rig.shot_rig_retarget_rules)

    props = bpy.context.scene.shot_rig_props
    props.bone_rules.add().enabled = True
    props.bone_rules.add().enabled = True
    assert "FINISHED" in bpy.ops.shot_rig.set_all_blocks_enabled(
        target="BONE",
        enabled=False,
    )
    assert not any(rule.enabled for rule in props.bone_rules)
    rig.shot_rig_retarget_frame_start = 1
    rig.shot_rig_retarget_frame_end = 2
    bpy.ops.object.mode_set(mode="OBJECT")
    result = bpy.ops.shot_rig.bake_retarget_animation()
    assert "FINISHED" in result, result
    assert bpy.context.mode == "OBJECT"

    location_constraint = rig.pose.bones["A"].constraints.get(
        module.retarget_constraint_name(location_rule.uid)
    )
    rotation_constraint = rig.pose.bones["B"].constraints.get(
        module.retarget_constraint_name(rotation_rule.uid)
    )
    assert location_constraint is not None
    assert rotation_constraint is not None
    assert location_constraint.mute and rotation_constraint.mute
    assert not location_rule.enabled and not rotation_rule.enabled

    paths = action_paths(module, rig)
    assert 'pose.bones["A"].location' in paths, paths
    assert not any(
        path.startswith('pose.bones["A"].rotation') for path in paths
    ), paths
    assert any(
        path.startswith('pose.bones["B"].rotation') for path in paths
    ), paths
    assert 'pose.bones["B"].location' not in paths, paths

    assert module.retarget_rule_bake_channel_letters(location_rule) == "L"
    assert module.retarget_rule_bake_channel_letters(rotation_rule) == "R"
    location_uid = location_rule.uid
    assert "FINISHED" in bpy.ops.shot_rig.remove_retarget_rule(index=0)
    assert rig.pose.bones["A"].constraints.get(
        module.retarget_constraint_name(location_uid)
    ) is None
    module.unregister()
    print("RETARGET_BAKE_PER_BLOCK_OK")


if __name__ == "__main__":
    main()
