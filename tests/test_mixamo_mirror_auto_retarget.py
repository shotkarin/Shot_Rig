import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_mixamo_retarget_test",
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
        bone.head = (float(index), 0.0, 0.0)
        bone.tail = (float(index), 0.0, 1.0)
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
    assert module.bone_name_side("mixamorig:LeftUpLeg") == "L"
    assert module.bone_name_side("mixamorig:RightUpLeg") == "R"
    assert (
        module.flip_side_name("mixamorig:LeftUpLeg")
        == "mixamorig:RightUpLeg"
    )
    assert (
        module.flip_side_name("mixamorig:RightForeArm")
        == "mixamorig:LeftForeArm"
    )
    assert (
        module.mirror_side_text("Parent mixamorig:LeftHand")
        == "Parent mixamorig:RightHand"
    )

    bone_names = (
        "mixamorig:Hips",
        "mixamorig:LeftUpLeg",
        "mixamorig:RightUpLeg",
    )
    meta = new_armature("META-Mixamo", bone_names)
    target = new_armature("Target-Mixamo", bone_names)
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    add_fk_rule(
        module,
        props,
        meta,
        "mixamorig:Hips",
        switch_direction=True,
    )
    add_fk_rule(module, props, meta, "mixamorig:LeftUpLeg")
    add_fk_rule(module, props, meta, "mixamorig:RightUpLeg")
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Mixamo",
        props.bone_rules,
    )
    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    rig.shot_rig_retarget_target = target

    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    result = bpy.ops.shot_rig.auto_retarget_rules()
    assert "FINISHED" in result

    pairs = {
        rule.owner_bone: rule.target_bone
        for rule in rig.shot_rig_retarget_rules
    }
    assert "CTRL-mixamorig:Hips_Parent" not in rig.pose.bones
    assert pairs.get("MCH-mixamorig:Hips_SD") == "mixamorig:Hips", (
        pairs,
        module.runtime_switch_direction_sources(rig),
        tuple(rig.pose.bones.keys()),
    )
    assert pairs["FK-mixamorig:LeftUpLeg"] == "mixamorig:LeftUpLeg"
    assert pairs["FK-mixamorig:RightUpLeg"] == "mixamorig:RightUpLeg"
    assert len(pairs) == 3
    left_rule = next(
        rule for rule in rig.shot_rig_retarget_rules
        if rule.owner_bone == "FK-mixamorig:LeftUpLeg"
    )
    right_rule = next(
        rule for rule in rig.shot_rig_retarget_rules
        if rule.owner_bone == "FK-mixamorig:RightUpLeg"
    )
    assert module.retarget_rule_has_matching_mirror(
        left_rule, rig.shot_rig_retarget_rules
    )
    assert module.retarget_rule_has_matching_mirror(
        right_rule, rig.shot_rig_retarget_rules
    )
    for rule in rig.shot_rig_retarget_rules:
        assert rule.target_space == "LOCAL"
        assert rule.owner_space == "LOCAL"

    # Re-running Auto preserves the manually edited block and adds no copies.
    hips_rule = next(
        rule
        for rule in rig.shot_rig_retarget_rules
        if rule.owner_bone == "MCH-mixamorig:Hips_SD"
    )
    hips_rule.target_bone = "mixamorig:LeftUpLeg"
    assert "FINISHED" in bpy.ops.shot_rig.auto_retarget_rules()
    assert len(rig.shot_rig_retarget_rules) == 3
    assert hips_rule.target_bone == "mixamorig:LeftUpLeg"

    module.unregister()
    print("MIXAMO_MIRROR_AUTO_RETARGET_OK")


if __name__ == "__main__":
    main()
