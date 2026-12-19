"""Exercise keyed IK orientation on the evaluated Blender skeleton."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk, rule.ik, rule.tweak = True, True, True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    rule = props.bone_rules[0]
    key = addon.ik_rotation_property_key(rule)
    assert type(rig[key]) is float and rig[key] == 0.0
    ik_end = next(b for b in rig.pose.bones if b.name.startswith("IK-")
                  and any(c.type == "IK" for c in b.constraints))
    constraint = next(c for c in ik_end.constraints if c.type == "IK")
    assert constraint.pole_subtarget
    target = rig.pose.bones[constraint.subtarget]
    target.rotation_mode = "XYZ"
    target.rotation_euler.x += .6
    addon.set_factor_id_property(rig, addon.ik_fk_property_key(rule), 1.0)
    scene = ctx.scene
    scene.tool_settings.use_keyframe_insert_auto = False

    def sample(frame):
        scene.frame_set(int(frame), subframe=frame % 1)
        evaluated = rig.evaluated_get(ctx.evaluated_depsgraph_get())
        bone = evaluated.pose.bones[ik_end.name]
        con = bone.constraints[constraint.name]
        org = evaluated.pose.bones["ORG-" + ik_end.name.removeprefix("IK-")]
        blend = org.constraints["IK Rotation Blend"]
        return (evaluated[key], con.use_rotation, blend.influence,
                org.matrix.to_quaternion(), org.tail.copy())

    scene.frame_set(1)
    assert bpy.ops.shot_rig.toggle_ik_rotation(rule_index=0) == {"FINISHED"}
    assert bpy.ops.shot_rig.key_controls() == {"FINISHED"}
    scene.frame_set(10)
    assert bpy.ops.shot_rig.toggle_ik_rotation(rule_index=0) == {"FINISHED"}
    assert bpy.ops.shot_rig.key_controls() == {"FINISHED"}
    frames = [sample(frame) for frame in (1, 3, 5.5, 8, 10)]
    print("IK_ROTATION_SAMPLES", [(r[0], r[1], r[2], tuple(r[4])) for r in frames])
    assert frames[0][:3] == (1.0, True, 1.0) and frames[-1][:2] == (0.0, False), frames
    for weight, enabled, orientation, _rotation, _tail in frames[1:-1]:
        assert enabled and 0.01 < weight < 1.0 and abs(weight - orientation) < 1e-6
    assert all(a[0] > b[0] for a, b in zip(frames, frames[1:]))
    end_rotation = frames[-1][3]
    angles = [frame[3].rotation_difference(end_rotation).angle for frame in frames]
    print("IK_ROTATION_ANGLES", angles)
    assert angles[0] > .03 and all(a > b for a, b in zip(angles, angles[1:])), angles
    assert (sample(9.99)[3].rotation_difference(end_rotation).angle) < .03
    assert constraint.use_location and constraint.influence == 1.0
    system_key = addon.ik_fk_property_key(rule)
    stretch_key = addon.stretch_property_key(rule)
    rule.keep_rig_overrides = rule.keep_rig_constraints = True
    rule.rig_chain_name = "Renamed IK"
    assert addon.ik_fk_property_key(rule) == system_key and addon.stretch_property_key(rule) == stretch_key
    assert addon.ik_rotation_property_key(rule) == key
    scene.frame_set(20)
    scene.tool_settings.use_keyframe_insert_auto = True
    assert bpy.ops.shot_rig.toggle_ik_rotation(rule_index=0) == {"FINISHED"}
    assert sample(20)[0] == 1.0
    scene.tool_settings.use_keyframe_insert_auto = False
    ik_end_name = ik_end.name
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    assert key in rig and rig.pose.bones[ik_end_name].constraints.get("IK")
    assert props.bone_rules[0].rig_chain_name == "Renamed IK"
    assert system_key in rig and stretch_key in rig
    assert any(fcurve.data_path == addon.id_property_data_path(key)
               and len(fcurve.keyframe_points) == 3
               for fcurve in addon.iter_action_fcurves(rig.animation_data.action))
    assert not any(k.startswith("shot_rig_ik_rotation_") and k != key for k in rig.keys())
    ik_end = rig.pose.bones[ik_end_name]
    constraint = ik_end.constraints["IK"]
    driver_path = constraint.path_from_id("use_rotation")
    driver_pointer = rig.animation_data.drivers.find(driver_path).as_pointer()
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert rig.animation_data.drivers.find(driver_path).as_pointer() == driver_pointer
    assert abs(sample(5.5)[0] - .5) < 1e-6
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    props.bone_rules[0].fk = False
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    ik_end = rig.pose.bones[ik_end_name]
    constraint = ik_end.constraints["IK"]
    assert abs(sample(5.5)[2] - .5) < 1e-6
    addon.unregister()
    print("IK_ROTATION_NATIVE_INTERPOLATION_AND_REBUILD_OK")


if __name__ == "__main__":
    main()
