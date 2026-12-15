import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def main():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_retarget_direction_cleanup_test",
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

    data = bpy.data.armatures.new("Cleanup_Data")
    rig = bpy.data.objects.new("RIG-Cleanup", data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = data.edit_bones.new("CTRL-Hips_Parent")
    bone.head = (0.0, 0.0, 0.0)
    bone.tail = (0.0, 1.0, 0.0)
    bone_name = bone.name
    bpy.ops.object.mode_set(mode="POSE")
    pose_bone = rig.pose.bones[bone_name]
    for name in (
        "Shot_Rig Retarget Dir [old]",
        "Shot_Rig Retarget Original Direction [old]",
    ):
        constraint = pose_bone.constraints.new("CHILD_OF")
        constraint.name = name
    rule = rig.shot_rig_retarget_rules.add()
    assert not hasattr(rule, "ignore_switch_direction")
    assert module.remove_retired_retarget_direction_constraints(rig) == 2
    assert not tuple(pose_bone.constraints)
    module.unregister()
    print("RETARGET_DIRECTION_CLEANUP_OK")


if __name__ == "__main__":
    main()
