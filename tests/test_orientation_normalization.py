import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import math

import bpy
from mathutils import Vector


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_orientation_normalization_test",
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


def make_armature(name, bones):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for bone_name, head, tail, roll in bones:
        bone = data.edit_bones.new(bone_name)
        bone.head = head
        bone.tail = tail
        bone.roll = roll
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def activate(module, obj):
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    module.select_active(bpy.context, obj)


def bone_z_axis(obj, bone_name):
    bone = obj.data.bones[bone_name]
    return (
        bone.matrix_local.to_3x3() @ Vector((0.0, 0.0, 1.0))
    ).normalized()


def main():
    module = load_addon()
    meta = make_armature(
        "META-Orientation",
        (
            ("Arm.L", (0, 0, 0), (0, 2, 0), 0.0),
            ("Arm.R", (1, 0, 0), (1, 2, 0), 0.0),
            ("thigh.L", (2, 0, 0), (2, 0, -2), 0.0),
        ),
    )
    target = make_armature(
        "Mixamo-Orientation",
        (
            ("mixamorig:Arm.L", (5, 0, 0), (5, 4, 0), 0.63),
            ("mixamorig:Arm.R", (-5, 0, 0), (-5, 4, 0), -0.41),
            (
                "mixamorig:LeftUpLeg",
                (4, 0, 0),
                (4, 0, -4),
                0.27,
            ),
        ),
    )
    activate(module, meta)
    meta.shot_rig_orientation_target = target
    original_geometry = {
        bone.name: (bone.head_local.copy(), bone.tail_local.copy())
        for bone in meta.data.bones
    }

    bpy.ops.object.mode_set(mode="EDIT")
    assert "FINISHED" in bpy.ops.shot_rig.auto_orientation_rules()
    assert len(meta.shot_rig_orientation_rules) == 3
    assert {
        rule.owner_bone: rule.target_bone
        for rule in meta.shot_rig_orientation_rules
    } == {
        "Arm.L": "mixamorig:Arm.L",
        "Arm.R": "mixamorig:Arm.R",
        "thigh.L": "mixamorig:LeftUpLeg",
    }
    assert module.orientation_rule_has_matching_mirror(
        meta.shot_rig_orientation_rules[0],
        meta.shot_rig_orientation_rules,
    )

    # Object Mode keeps the row selected by the user instead of clearing it
    # because there is no active pose/edit bone in that mode.
    meta.shot_rig_orientation_active_index = 1
    assert not module.sync_active_orientation_rule(bpy.context)
    assert meta.shot_rig_orientation_active_index == 1

    # Clicking an Orientation Block in Edit Mode selects only its EditBone.
    # Viewport multi-selection still remains intact when the list merely
    # follows the active bone through sync_active_orientation_rule().
    activate(module, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    arm_bone = meta.data.edit_bones["Arm.L"]
    arm_bone.select = True
    meta.data.edit_bones.active = arm_bone
    thigh_index = next(
        index
        for index, rule in enumerate(meta.shot_rig_orientation_rules)
        if rule.owner_bone == "thigh.L"
    )
    meta.shot_rig_orientation_active_index = thigh_index
    assert meta.data.edit_bones.active.name == "thigh.L"
    assert meta.data.edit_bones["thigh.L"].select
    assert not meta.data.edit_bones["Arm.L"].select
    assert not module.sync_active_orientation_rule(bpy.context)
    assert meta.shot_rig_orientation_active_index == thigh_index
    # When the list follows an already active viewport bone, a delayed
    # callback must not clear the viewport multi-selection.
    meta.data.edit_bones["Arm.L"].select = True
    meta.data.edit_bones["Arm.L"].select_head = True
    meta.data.edit_bones["Arm.L"].select_tail = True
    module.update_orientation_active_index(meta, bpy.context)
    assert meta.data.edit_bones["Arm.L"].select
    assert meta.data.edit_bones["thigh.L"].select
    bpy.ops.object.mode_set(mode="OBJECT")

    # Selecting TARGET in Object Mode still resolves the META orientation
    # list, even when the same TARGET is also used for animation retargeting.
    rig = make_armature(
        "RIG-Orientation",
        (("FK-Arm.L", (0, 0, 0), (0, 1, 0), 0.0),),
    )
    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(
        bpy.context.scene.shot_rig_props,
        meta_obj=meta,
        rig_obj=rig,
    )
    # Orientation and animation workflows expose one shared TARGET.
    rig.shot_rig_retarget_target = target
    assert meta.shot_rig_orientation_target == target
    meta.shot_rig_orientation_target = None
    assert rig.shot_rig_retarget_target is None
    meta.shot_rig_orientation_target = target
    assert rig.shot_rig_retarget_target == target
    activate(module, target)
    assert module.orientation_context_meta(bpy.context) == meta
    navigation_rig, navigation_target = (
        module.retarget_object_navigation_pair(
            bpy.context,
            orientation_meta=meta,
        )
    )
    assert navigation_rig == rig
    assert navigation_target == target
    meta.shot_rig_orientation_active_index = 2
    assert not module.sync_active_orientation_rule(bpy.context)
    assert meta.shot_rig_orientation_active_index == 2

    # Shot_Retarget uses Edit Mode for META <-> TARGET orientation and
    # Pose Mode for RIG <-> TARGET animation retargeting.
    activate(module, meta)
    arm_l_index = next(
        index
        for index, rule in enumerate(meta.shot_rig_orientation_rules)
        if rule.owner_bone == "Arm.L"
    )
    meta.shot_rig_orientation_active_index = arm_l_index
    meta.shot_rig_orientation_rules[arm_l_index].target_bone = ""
    assert "FINISHED" in bpy.ops.shot_rig.switch_retarget_rig()
    assert bpy.context.object == target
    assert bpy.context.mode == "EDIT_ARMATURE"
    assert module.orientation_context_meta(bpy.context) == meta
    for edit_bone in target.data.edit_bones:
        edit_bone.select = False
        edit_bone.select_head = False
        edit_bone.select_tail = False
    target_arm = target.data.edit_bones["mixamorig:Arm.L"]
    target_arm.select = True
    target_arm.select_head = True
    target_arm.select_tail = True
    target.data.edit_bones.active = target_arm
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="SWITCH",
        scope="RETARGET",
    )
    assert bpy.context.object == meta
    assert bpy.context.mode == "EDIT_ARMATURE"
    assert (
        meta.shot_rig_orientation_rules[arm_l_index].target_bone
        == "mixamorig:Arm.L"
    )
    bpy.ops.object.mode_set(mode="OBJECT")

    activate(module, rig)
    bpy.ops.object.mode_set(mode="POSE")
    assert "FINISHED" in bpy.ops.shot_rig.switch_retarget_rig()
    assert bpy.context.object == target
    assert bpy.context.mode == "POSE"
    assert "FINISHED" in bpy.ops.shot_rig.switch_retarget_rig()
    assert bpy.context.object == rig
    assert bpy.context.mode == "POSE"
    bpy.ops.object.mode_set(mode="OBJECT")

    activate(module, meta)
    assert "FINISHED" in bpy.ops.shot_rig.go_to_retarget_object(
        target="TARGET",
        target_mode="EDIT",
    )
    assert bpy.context.object == target
    assert bpy.context.mode == "EDIT_ARMATURE"
    bpy.ops.object.mode_set(mode="OBJECT")

    # Explicit compact navigation routes expose both TARGET modes and both
    # destinations when working from TARGET.
    activate(module, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    assert "FINISHED" in bpy.ops.shot_rig.switch_retarget_rig(
        destination="TARGET",
        target_mode="POSE",
    )
    assert bpy.context.object == target
    assert bpy.context.mode == "POSE"
    assert "FINISHED" in bpy.ops.shot_rig.switch_retarget_rig(
        destination="META",
    )
    assert bpy.context.object == meta
    assert bpy.context.mode == "EDIT_ARMATURE"
    assert "FINISHED" in bpy.ops.shot_rig.switch_retarget_rig(
        destination="TARGET",
        target_mode="EDIT",
    )
    assert bpy.context.object == target
    assert bpy.context.mode == "EDIT_ARMATURE"
    assert "FINISHED" in bpy.ops.shot_rig.switch_retarget_rig(
        destination="RIG",
    )
    assert bpy.context.object == rig
    assert bpy.context.mode == "POSE"
    bpy.ops.object.mode_set(mode="OBJECT")

    activate(module, meta)

    # Disabled Orientation Blocks are never normalized.
    disabled_rule = next(
        rule
        for rule in meta.shot_rig_orientation_rules
        if rule.owner_bone == "Arm.R"
    )
    disabled_rule.enabled = False
    disabled_axis = bone_z_axis(meta, "Arm.R")
    assert "FINISHED" in bpy.ops.shot_rig.normalize_meta_orientation()
    assert bone_z_axis(meta, "Arm.R").dot(disabled_axis) > 0.999999
    disabled_rule.enabled = True

    assert "FINISHED" in bpy.ops.shot_rig.normalize_meta_orientation()
    for meta_name, target_name in (
        ("Arm.L", "mixamorig:Arm.L"),
        ("Arm.R", "mixamorig:Arm.R"),
        ("thigh.L", "mixamorig:LeftUpLeg"),
    ):
        assert bone_z_axis(meta, meta_name).dot(
            bone_z_axis(target, target_name)
        ) > 0.99999
        head, tail = original_geometry[meta_name]
        assert (meta.data.bones[meta_name].head_local - head).length < 1e-8
        assert (meta.data.bones[meta_name].tail_local - tail).length < 1e-8

    if bpy.context.mode != "EDIT_ARMATURE":
        bpy.ops.object.mode_set(mode="EDIT")
    assert "FINISHED" in bpy.ops.shot_rig.copy_orientation_set()
    destination = make_armature(
        "META-OrientationCopy",
        (
            ("Arm.L", (0, 0, 0), (0, 1, 0), 0.0),
            ("Arm.R", (1, 0, 0), (1, 1, 0), 0.0),
            ("thigh.L", (2, 0, 0), (2, 0, -1), 0.0),
        ),
    )
    activate(module, destination)
    bpy.ops.object.mode_set(mode="EDIT")
    assert "FINISHED" in bpy.ops.shot_rig.paste_orientation_set()
    assert len(destination.shot_rig_orientation_rules) == 3
    assert {
        rule.owner_bone: rule.target_bone
        for rule in destination.shot_rig_orientation_rules
    } == {
        "Arm.L": "mixamorig:Arm.L",
        "Arm.R": "mixamorig:Arm.R",
        "thigh.L": "mixamorig:LeftUpLeg",
    }

    module.unregister()
    print("ORIENTATION_NORMALIZATION_TEST_OK")


if __name__ == "__main__":
    main()
