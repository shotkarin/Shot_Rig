# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep a shared local bend and individual offsets across a driven FK/IK switch."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_snap_follower_dependencies import add_rule, copy_local_rotation, load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta(ctx)
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    add_rule(addon, props, meta, "A", ik=True)
    add_rule(addon, props, meta, "C", ik=False)
    for name in ("Carrier", "Knob"):
        rule = add_rule(addon, props, meta, name, ik=False)
        rule.fk = rule.deform = False
        rule.target = True
        assert not rule.snap_shared_rotation
        rule.snap_shared_rotation = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, rig)
    bpy.ops.object.mode_set(mode="POSE")
    bones = rig.pose.bones
    master, roll = bones["CTRL-Knob"], bones["CTRL-Carrier"]
    master.rotation_mode = roll.rotation_mode = "XYZ"
    rule = props.bone_rules[0]
    key = addon.ik_fk_property_key(rule)
    con = copy_local_rotation(master, rig, roll.name)
    driver = con.driver_add("influence").driver
    var = driver.variables.new()
    var.name = "blend"
    var.type = "SINGLE_PROP"
    var.targets[0].id = rig
    var.targets[0].data_path = addon.id_property_data_path(key)
    driver.expression = "blend"
    limit = master.constraints.new("LIMIT_ROTATION")
    limit.owner_space = "LOCAL"
    limit.use_limit_x = True
    limit.min_x, limit.max_x = -1., 1.
    limit.use_limit_z = True
    limit.min_z = limit.max_z = 0.
    for prefix in ("IK-", "FK-"):
        for name in ("Branch", "Driver"):
            bone = bones[prefix + name]
            bone.rotation_mode = "XYZ"
            copy_local_rotation(bone, rig, master.name)
    addon.set_ik_fk_value_unkeyed(ctx, rig, rule, 1.)
    roll.rotation_euler.x = .8
    master.rotation_euler.x = .1
    master.rotation_euler.z = -.05
    bones["IK-Branch"].rotation_euler.x = .2
    bones["IK-Driver"].rotation_euler.x = -.3

    def snap(source, dest, expected, individual=.2):
        before = addon.evaluated_pose_matrices(ctx, rig, ["ORG-C", "ORG-Branch", "ORG-Driver"])
        assert bpy.ops.shot_rig.snap_chain_system(
            rule_index=0, source_system=source, target_system=dest,
        ) == {"FINISHED"}, props.status_message
        assert abs(master.rotation_euler.x - expected) < 1e-5, master.rotation_euler[:]
        assert abs(master.rotation_euler.z + .05) < 1e-5
        assert abs(bones[dest + "-Branch"].rotation_euler.x - individual) < 1e-5
        assert abs(bones[dest + "-Driver"].rotation_euler.x + .3) < 1e-5
        distance, rotation, _ = addon.snap_pose_error(ctx, rig, before)
        assert distance < 1e-5 and rotation < .001, (distance, rotation)

    for _ in range(3):
        snap("IK", "FK", .9)
        snap("FK", "IK", .1)  # .9 + .8 would exceed the rotation limit.
    snap("IK", "FK", .9)
    master.rotation_euler.x = .4
    bones["FK-Branch"].rotation_euler.x = -.1
    snap("FK", "IK", -.4, -.1)
    snap("IK", "FK", .4, -.1)
    roll.rotation_euler.x = 0.
    ctx.scene.tool_settings.use_keyframe_insert_auto = True
    snap("FK", "IK", .4, -.1)
    anim = rig.animation_data
    paths = {f.data_path for f in addon.iter_action_fcurves(anim.action, anim.action_slot)}
    assert master.path_from_id("rotation_euler") in paths
    assert master.path_from_id("location") not in paths
    assert roll.path_from_id("rotation_euler") not in paths
    ctx.scene.tool_settings.use_keyframe_insert_auto = False
    anim.action = None
    roll.rotation_euler.x = .2
    ctx.preferences.edit.use_global_undo = True
    rig_name, control = rig.name, master.name
    assert bpy.ops.ed.undo_push(message="Before shared snap") == {"FINISHED"}
    snap("IK", "FK", .6, -.1)
    assert bpy.ops.ed.undo_push(message="After shared snap") == {"FINISHED"}
    assert bpy.ops.ed.undo() == {"FINISHED"}
    assert abs(bpy.data.objects[rig_name].pose.bones[control].rotation_euler.x - .4) < 1e-5
    assert bpy.ops.ed.redo() == {"FINISHED"}
    assert abs(bpy.data.objects[rig_name].pose.bones[control].rotation_euler.x - .6) < 1e-5
    addon.unregister()
    print("SHARED_ROTATION_FK_IK_OK")


if __name__ == "__main__":
    main()
