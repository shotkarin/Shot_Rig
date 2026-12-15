import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_humangen_mixamo_auto_retarget_test",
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


def new_armature(name, bone_names):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for index, bone_name in enumerate(bone_names):
        bone = data.edit_bones.new(bone_name)
        bone.head = (0.0, 0.0, float(index))
        bone.tail = (0.0, 0.0, float(index + 1))
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.select_set(False)
    return obj


def add_fk_rule(module, props, meta, bone_name, switch_direction=False):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    rule.ik = False
    rule.spline_ik = False
    rule.target = False
    rule.tweak = False
    rule.switch_direction = switch_direction
    return rule


def main():
    module = load_addon()
    meta_names = (
        "spine",
        "thigh.L",
        "shin.L",
        "foot.L",
        "toe.L",
        "thigh.R",
        "shin.R",
        "foot.R",
        "toe.R",
        "spine.002",
        "spine.003",
        "shoulder.L",
        "upper_arm.L",
        "forearm.L",
        "hand.L",
        "shoulder.R",
        "upper_arm.R",
        "forearm.R",
        "hand.R",
        "neck",
        "head",
    )
    target_names = (
        "mixamorig:Hips",
        "mixamorig:LeftUpLeg",
        "mixamorig:LeftLeg",
        "mixamorig:LeftFoot",
        "mixamorig:LeftToeBase",
        "mixamorig:RightUpLeg",
        "mixamorig:RightLeg",
        "mixamorig:RightFoot",
        "mixamorig:RightToeBase",
        "mixamorig:Spine1",
        "mixamorig:Spine2",
        "mixamorig:LeftShoulder",
        "mixamorig:LeftArm",
        "mixamorig:LeftForeArm",
        "mixamorig:LeftHand",
        "mixamorig:RightShoulder",
        "mixamorig:RightArm",
        "mixamorig:RightForeArm",
        "mixamorig:RightHand",
        "mixamorig:Neck",
        "mixamorig:Head",
    )
    finger_names = ("thumb", "index", "middle", "ring", "pinky")
    meta_fingers = tuple(
        f"f_{finger}.{segment:02d}.{side}"
        for side in ("L", "R")
        for finger in finger_names
        for segment in range(1, 4)
    )
    target_fingers = tuple(
        f"mixamorig:{side_name}Hand{finger.title()}{segment}"
        for side_name in ("Left", "Right")
        for finger in finger_names
        for segment in range(1, 4)
    )
    meta_names += meta_fingers
    target_names += target_fingers
    meta = new_armature("META-HumanGen", meta_names)
    target = new_armature("TARGET-Mixamo", target_names)
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    meta.shot_rig_orientation_target = target

    for scene_obj in bpy.context.scene.objects:
        scene_obj.select_set(False)
    meta.select_set(True)
    bpy.context.view_layer.objects.active = meta
    bpy.ops.object.mode_set(mode="EDIT")
    result = bpy.ops.shot_rig.auto_orientation_rules()
    assert "FINISHED" in result, result
    bpy.ops.object.mode_set(mode="OBJECT")
    orientation_pairs = {
        rule.owner_bone: rule.target_bone
        for rule in meta.shot_rig_orientation_rules
    }
    for meta_name, target_name in zip(meta_fingers, target_fingers):
        assert orientation_pairs.get(meta_name) == target_name, (
            meta_name,
            orientation_pairs.get(meta_name),
            target_name,
        )

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    for bone_name in meta_names:
        add_fk_rule(
            module,
            props,
            meta,
            bone_name,
            switch_direction=(bone_name == "spine"),
        )
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-HumanGen",
        props.bone_rules,
    )
    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    rig.shot_rig_retarget_target = target

    # Auto Retarget mutates blocks and therefore runs in the native Pose Mode.
    active = bpy.context.view_layer.objects.active
    if active is not None and active.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for scene_obj in bpy.context.scene.objects:
        scene_obj.select_set(False)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    assert bpy.context.mode == "POSE"
    result = bpy.ops.shot_rig.auto_retarget_rules()
    assert "FINISHED" in result, result

    expected = {
        "CTRL-spine_Parent": "mixamorig:Hips",
        "FK-thigh.L": "mixamorig:LeftUpLeg",
        "FK-shin.L": "mixamorig:LeftLeg",
        "FK-foot.L": "mixamorig:LeftFoot",
        "FK-toe.L": "mixamorig:LeftToeBase",
        "FK-thigh.R": "mixamorig:RightUpLeg",
        "FK-shin.R": "mixamorig:RightLeg",
        "FK-foot.R": "mixamorig:RightFoot",
        "FK-toe.R": "mixamorig:RightToeBase",
        "FK-spine.002": "mixamorig:Spine1",
        "FK-spine.003": "mixamorig:Spine2",
        "FK-shoulder.L": "mixamorig:LeftShoulder",
        "FK-upper_arm.L": "mixamorig:LeftArm",
        "FK-forearm.L": "mixamorig:LeftForeArm",
        "FK-hand.L": "mixamorig:LeftHand",
        "FK-shoulder.R": "mixamorig:RightShoulder",
        "FK-upper_arm.R": "mixamorig:RightArm",
        "FK-forearm.R": "mixamorig:RightForeArm",
        "FK-hand.R": "mixamorig:RightHand",
        "FK-neck": "mixamorig:Neck",
        "FK-head": "mixamorig:Head",
    }
    expected.update(
        {
            f"FK-{meta_name}": target_name
            for meta_name, target_name in zip(meta_fingers, target_fingers)
        }
    )
    pairs = {
        rule.owner_bone: rule.target_bone
        for rule in rig.shot_rig_retarget_rules
    }
    assert pairs == expected, pairs

    for rule in rig.shot_rig_retarget_rules:
        assert rule.target_space == "LOCAL"
        assert rule.owner_space == "LOCAL"
        target_bone = target.data.bones[rule.target_bone]
        assert rule.bake_location == (target_bone.parent is None)
        assert rule.bake_rotation
        assert not rule.bake_scale
        assert not rule.bake_properties
        pose_bone = rig.pose.bones[rule.owner_bone]
        constraint = pose_bone.constraints.get(
            module.retarget_constraint_name(rule.uid)
        )
        assert constraint is not None, rule.owner_bone
        assert constraint.target == target
        assert constraint.subtarget == expected[rule.owner_bone]
        assert constraint.target_space == "LOCAL"
        assert constraint.owner_space == "LOCAL"

    module.unregister()
    print("HUMANGEN_MIXAMO_AUTO_RETARGET_OK")


if __name__ == "__main__":
    main()
