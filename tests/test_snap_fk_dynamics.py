"""Snap a subdivided, stretched IK chain with live FK Dynamics and a head follower."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    bones = meta.data.edit_bones
    head = bones.new("Head")
    head.parent = bones["Bone.003"]
    head.head = head.parent.tail
    head.tail = head.head + Vector((0, -.3, .4))
    bpy.ops.object.mode_set(mode="OBJECT")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("Bone.001", "Head"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.fk = name == "Head"
        rule.ik = name != "Head"
        rule.tweak = rule.deform = True
        rule.subdivide = int(rule.ik)

    def generate():
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
        return props.rig_object

    # Changing from IK only to IK + FK leaves aliases for user driver targets.
    generate()
    props.bone_rules[0].fk = True
    props.bone_rules[0].damped_track = True
    rig = generate()
    assert addon.build_driver_bone_map(rig)["IK-Bone.003"] == "FK-Bone.003"
    drivers = rig.animation_data.drivers
    for suffix in (".ik_stretch", '.constraints["IK"].use_rotation'):
        path = 'pose.bones["IK-Bone.003"]' + suffix
        assert drivers.find(path) and not drivers.find(path.replace("IK-", "FK-"))
        # Simulate the stale driver paths found in older files.
        drivers.find(path).data_path = path.replace("IK-", "FK-")
    rig = generate()
    assert not any(d.data_path.startswith('pose.bones["FK-') and addon.is_solver_driver(rig, d)
                   for d in rig.animation_data.drivers)
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, rig)
    bpy.ops.object.mode_set(mode="POSE")
    rule = props.bone_rules[0]
    pose = rig.pose.bones
    target = pose["IK-Bone.003_Target"]
    target.location = (.25, .6, .3)
    target.rotation_mode = "XYZ"
    target.rotation_euler.x = .18
    names = [b.name for b in pose if b.name.startswith(("ORG-", "DEF-"))]
    for stretch, rotation in ((True, False), (False, False), (True, True)):
        rig[addon.stretch_property_key(rule)] = stretch
        rig[addon.ik_rotation_property_key(rule)] = float(rotation)
        rig.update_tag()
        addon.set_ik_fk_value_unkeyed(ctx, rig, rule, 1.)
        assert pose["IK-Bone.003"].constraints["IK"].use_rotation == rotation
        assert (pose["IK-Bone.003"].ik_stretch > 0) == stretch
        before = addon.evaluated_pose_matrices(ctx, rig, names)
        assert bpy.ops.shot_rig.snap_chain_system(
            rule_index=0, source_system="IK", target_system="FK") == {"FINISHED"}
        for step in (0, 1):
            if step:
                ctx.scene.frame_set(ctx.scene.frame_current + 1)
            after = addon.evaluated_pose_matrices(ctx, rig, names)
            for name in names:
                distance, angle = addon.pose_bone_visual_delta(before[name], after[name], pose[name].bone.length)
                assert distance < 1e-4 and angle < .002, (name, distance, angle, step)
        # Live simulation must resume on the very next pose edit.
        control = pose["FK-Bone.001"]
        control.rotation_mode = "XYZ"
        control.rotation_euler.x += .4
        ctx.view_layer.update()
        assert pose["MCH-DYN-Bone.003"].location.length > .01
    addon.unregister()
    print("LIVE_FK_SNAP_OK")


if __name__ == "__main__":
    main()
