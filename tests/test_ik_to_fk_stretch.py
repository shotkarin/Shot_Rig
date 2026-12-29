"""Transfer a stretched pose to FK, including a separately parented foot."""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def verify_stretch(addon, subdivisions):
    context = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    foot = meta.data.edit_bones.new("Foot.R")
    foot.parent = meta.data.edit_bones["Bone.003"]
    foot.head = foot.parent.tail.copy()
    foot.tail = foot.head + Vector((0.35, -0.2, 0.15))
    foot.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    for name in ("Bone.002", "Foot.R"):
        meta.pose.bones[name].lock_location = (True,) * 3
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("Bone.001", "Foot.R"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.fk = True
        if name == "Bone.001":
            rule.ik = True
            rule.subdivide = subdivisions

    def generate():
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
        result = props.rig_object
        assert not any(bone.name.startswith(addon.MCH_STRETCH_PREFIX) for bone in result.data.bones)
        assert any(bone.name.startswith(addon.MCH_IK_POSITION_PREFIX) for bone in result.data.bones)
        addon.switch_to_object_mode(context)
        addon.select_active(context, result)
        bpy.ops.object.mode_set(mode="POSE")
        return result

    rig = generate()
    rule = props.bone_rules[0]
    assert rule.bone_name == "Bone.001"
    assert bpy.ops.shot_rig.toggle_stretch(rule_index=0) == {"FINISHED"}
    target = rig.pose.bones["IK-Bone.003_Target"]
    assert target.parent.name == "Root"
    assert rig.pose.bones["FK-Foot.R"].parent.name == addon.org_segment_names_for_source(rig, "Bone.003")[-1]
    names = addon.org_segment_names_for_sources(rig, ["Bone.001", "Bone.002", "Bone.003", "Foot.R"])
    assert len(names) == 3 * (subdivisions + 1) + 1
    addon.set_ik_fk_value_unkeyed(context, rig, rule, 1.0)
    offset = target.matrix.copy()
    neutral = offset.copy()
    offset.translation += (offset.translation - rig.pose.bones["IK-Bone.001_Parent"].head).normalized() * 0.5
    target.matrix = offset
    desired = addon.evaluated_pose_matrices(context, rig, names)
    assert desired["ORG-Bone.001"].to_scale().y > 1.03
    assert bpy.ops.shot_rig.snap_ik_fk(rule_index=0, direction="IK_TO_FK") == {"FINISHED"}
    evaluated = addon.evaluated_pose_matrices(context, rig, names)
    for name in names:
        pos, angle = addon.pose_bone_visual_delta(desired[name], evaluated[name], rig.data.bones[name].length)
        assert pos < 0.001, (name, pos)
        # An angled foot cannot reproduce all three axes of an unscaled IK
        # world matrix under a nonuniformly scaled parent without local shear.
        angle_limit = 0.07 if name == "ORG-Foot.R" else 0.015
        assert angle < angle_limit, (name, angle)
    assert all(rig.pose.bones["FK-Bone.002"].lock_location)
    assert all(rig.pose.bones["FK-Foot.R"].lock_location)

    # Stretch can't write a translation into a locked channel, even if the
    # requested destination would need that offset.
    foot_goal = evaluated["ORG-Foot.R"].copy()
    foot_goal.translation += Vector((0.03, -0.01, 0.02))
    addon.snap_fk_chain_to_matrices(
        context, rig, ["Foot.R"], {"ORG-Foot.R": foot_goal}, transfer_stretch=True,
    )
    assert rig.pose.bones["FK-Foot.R"].location.length < 1e-6

    # Fast refresh keeps an existing offset even in locked channels.
    rig.pose.bones["FK-Foot.R"].location = (0.03, -0.01, 0.02)
    rig.pose.bones["FK-Foot.R"][addon.FK_STRETCH_OFFSET_KEY] = True
    saved = rig.pose.bones["FK-Foot.R"].location.copy()
    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert (rig.pose.bones["FK-Foot.R"].location - saved).length < 1e-5
    assert rig.pose.bones["FK-Foot.R"].get(addon.FK_STRETCH_OFFSET_KEY, False)

    # A full Generate clears the old offset without changing the locks.
    rig = generate()
    assert rig.pose.bones["FK-Foot.R"].location.length < 1e-6
    assert not rig.pose.bones["FK-Foot.R"].get(addon.FK_STRETCH_OFFSET_KEY, False)
    assert all(rig.pose.bones["FK-Foot.R"].lock_location)

    # A later snap preserves an existing locked value; scale remains editable.
    rig.pose.bones["FK-Foot.R"].location = saved
    target = rig.pose.bones["IK-Bone.003_Target"]
    target.matrix = neutral
    rule = props.bone_rules[0]
    rig[addon.stretch_property_key(rule)] = False
    addon.set_ik_fk_value_unkeyed(context, rig, rule, 1.0)
    assert bpy.ops.shot_rig.snap_ik_fk(rule_index=0, direction="IK_TO_FK") == {"FINISHED"}
    assert (rig.pose.bones["FK-Foot.R"].location - saved).length < 1e-6
    assert tuple(rig.pose.bones["FK-Bone.002"].scale) == (1.0, 1.0, 1.0)

    if subdivisions == 0:
        rig.pose.bones["FK-Foot.R"].location = (0.0, 0.0, 0.0)
        rig[addon.stretch_property_key(rule)] = True
        addon.set_ik_fk_value_unkeyed(context, rig, rule, 1.0)
        target.matrix = offset
        context.scene.tool_settings.use_keyframe_insert_auto = True
        try:
            assert bpy.ops.shot_rig.snap_ik_fk(rule_index=0, direction="IK_TO_FK") == {"FINISHED"}
            animation = rig.animation_data
            curves = list(addon.iter_action_fcurves(animation.action, animation.action_slot))
            paths = {curve.data_path for curve in curves}
            assert rig.pose.bones["FK-Bone.002"].path_from_id("scale") in paths
            assert rig.pose.bones["FK-Foot.R"].path_from_id("location") in paths
        finally:
            context.scene.tool_settings.use_keyframe_insert_auto = False

    addon.switch_to_object_mode(context)
    bpy.data.objects.remove(rig, do_unlink=True)
    bpy.data.objects.remove(meta, do_unlink=True)


def main():
    addon = load_addon()
    verify_stretch(addon, 0)
    verify_stretch(addon, 2)
    print("IK_TO_FK_STRETCH_PRESERVES_SCALE_OFFSETS_LOCKS_AND_NEUTRAL_SNAP")
    addon.unregister()


if __name__ == "__main__":
    main()
