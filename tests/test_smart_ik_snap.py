"""Preserve an unreachable IK goal only when it already solves the FK pose."""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    context = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    toe = meta.data.edit_bones.new("Toe")
    toe.parent = meta.data.edit_bones["Bone.003"]
    toe.head = toe.parent.tail
    toe.tail = toe.head + Vector((0.3, 0, 0))
    toe.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("Bone.001", "Bone.003"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.fk = True
        rule.ik = name == "Bone.001"
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    addon.switch_to_object_mode(context)
    addon.select_active(context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    rule = props.bone_rules[0]
    addon.set_ik_fk_value_unkeyed(context, rig, rule, 1.0)
    target = rig.pose.bones["IK-Bone.002_Target"]
    goal = target.matrix.copy()
    goal.translation.z += 0.6
    target.matrix = goal
    context.view_layer.update()
    saved = target.matrix_basis.copy()
    assert (target.head - rig.pose.bones["ORG-Bone.003"].head).length > 0.3

    def snap(source, destination):
        assert bpy.ops.shot_rig.snap_chain_system(
            rule_index=0, source_system=source, target_system=destination,
        ) == {"FINISHED"}, props.status_message
        assert addon.current_chain_system(rig, rule) == destination

    snap("IK", "FK")
    rig.pose.bones["FK-Toe"].rotation_mode = "XYZ"
    rig.pose.bones["FK-Toe"].rotation_euler.x += 0.3
    desired = addon.evaluated_pose_matrices(context, rig, ["ORG-Bone.003", "ORG-Toe"])
    context.scene.tool_settings.use_keyframe_insert_auto = True
    try:
        snap("FK", "IK")
    finally:
        context.scene.tool_settings.use_keyframe_insert_auto = False
    assert target.matrix_basis == saved
    distance, angle, _ = addon.snap_pose_error(context, rig, desired)
    assert distance < 1e-4 and angle < 0.001, (distance, angle)
    animation = rig.animation_data
    curves = addon.iter_action_fcurves(animation.action, animation.action_slot)
    paths = {curve.data_path for curve in curves}
    assert target.path_from_id("location") in paths
    assert rig.pose.bones["IK-Toe"].path_from_id("location") in paths
    assert addon.id_property_data_path(addon.ik_fk_property_key(rule)) in paths

    # Rotating the foot alone keeps the ankle in place but requires a new goal.
    animation.action = None
    snap("IK", "FK")
    foot = rig.pose.bones["FK-Bone.003"]
    foot.rotation_mode = "XYZ"
    foot.rotation_euler.y += 0.2
    desired = addon.evaluated_pose_matrices(context, rig, ["ORG-Bone.003"])
    snap("FK", "IK")
    assert target.matrix_basis != saved
    assert addon.snap_pose_error(context, rig, desired)[1] < 0.001
    addon.unregister()
    print("SMART_IK_GOAL_AND_FOLLOWERS_OK")


if __name__ == "__main__":
    main()
