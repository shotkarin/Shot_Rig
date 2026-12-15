import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_multi_bone_block_selection_test",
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


def make_armature(name):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for index, bone_name in enumerate(("A", "B")):
        bone = data.edit_bones.new(bone_name)
        bone.head = (index * 2.0, 0.0, 0.0)
        bone.tail = (index * 2.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props

    meta = make_armature("META-MultiSelection")
    props.meta_object = meta
    for bone_name in ("A", "B"):
        rule = props.bone_rules.add()
        rule.bone_name = bone_name
        rule.bone_uid = module.ensure_unique_bone_uid(
            meta,
            meta.data.bones[bone_name],
        )

    module.select_active(bpy.context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    for bone in meta.data.edit_bones:
        bone.select = True
        bone.select_head = True
        bone.select_tail = True
    meta.data.edit_bones.active = meta.data.edit_bones["B"]
    assert module.sync_active_rule_index(meta, props)
    assert props.active_rule_index == 1
    assert {bone.name for bone in meta.data.edit_bones if bone.select} == {"A", "B"}
    # A delayed property callback/timer must recognize that B is already the
    # active viewport bone and preserve the Shift multi-selection.
    module.update_active_rule_index(props, bpy.context)
    assert {bone.name for bone in meta.data.edit_bones if bone.select} == {"A", "B"}

    props.active_rule_index = 0
    assert meta.data.edit_bones.active.name == "A"
    assert {bone.name for bone in meta.data.edit_bones if bone.select} == {"A"}

    # Bone Block selection is bidirectional in META Pose Mode as well.
    bpy.ops.object.mode_set(mode="POSE")
    for pose_bone in meta.pose.bones:
        pose_bone.select = True
    meta.data.bones.active = meta.data.bones["B"]
    assert module.sync_active_rule_index(meta, props)
    assert props.active_rule_index == 1
    assert {bone.name for bone in meta.pose.bones if bone.select} == {"A", "B"}
    module.update_active_rule_index(props, bpy.context)
    assert {bone.name for bone in meta.pose.bones if bone.select} == {"A", "B"}

    props.active_rule_index = 0
    assert meta.data.bones.active.name == "A"
    assert {bone.name for bone in meta.pose.bones if bone.select} == {"A"}

    bpy.ops.object.mode_set(mode="OBJECT")
    rig = make_armature("RIG-MultiSelection")
    props.retarget_owner_object = rig
    for bone_name in ("A", "B"):
        rule = rig.shot_rig_retarget_rules.add()
        rule.owner_bone = bone_name

    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    for pose_bone in rig.pose.bones:
        pose_bone.select = True
    rig.data.bones.active = rig.data.bones["B"]
    assert module.sync_active_retarget_rule(bpy.context)
    assert rig.shot_rig_retarget_active_index == 1
    assert {bone.name for bone in rig.pose.bones if bone.select} == {"A", "B"}
    module.update_retarget_active_index(rig, bpy.context)
    assert {bone.name for bone in rig.pose.bones if bone.select} == {"A", "B"}

    rig.shot_rig_retarget_active_index = 0
    assert rig.data.bones.active.name == "A"
    assert {bone.name for bone in rig.pose.bones if bone.select} == {"A"}

    module.unregister()
    print("MULTI_BONE_BLOCK_SELECTION_OK")


if __name__ == "__main__":
    main()
