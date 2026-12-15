"""Snap a rolled foot with an unnamed sibling-driven branch in Blender."""

import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ik_fk_only_follow_constraints import add_rule, load_addon


def copy_local_rotation(bone, rig, source, influence=1.0):
    con = bone.constraints.new("COPY_ROTATION")
    con.target, con.subtarget = rig, source
    con.owner_space = con.target_space = "LOCAL"
    con.mix_mode = "AFTER"
    con.influence = influence
    return con


def make_meta(ctx):
    meta = bpy.data.objects.new("META-SnapFollowers", bpy.data.armatures.new("SnapFollowers"))
    ctx.scene.collection.objects.link(meta)
    ctx.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = meta.data.edit_bones
    for name, parent, head, tail in (
        ("A", None, (0, 0, 2), (0, .3, 1)),
        ("B", "A", (0, .3, 1), (0, 0, 0)),
        ("C", "B", (0, 0, 0), (0, 1, 0)),
        ("Branch", "C", (0, 1, 0), (.1, 1.4, 0)),
        ("Driver", "C", (0, 1, 0), (0, 1.5, 0)),
        ("Tip", "Branch", (.1, 1.4, 0), (.1, 1.6, 0)),
        ("Carrier", None, (0, 0, 0), (0, 1, 0)),
        ("Knob", None, (1, 0, 0), (1, 1, 0)),
    ):
        bone = bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = bones[parent]
            bone.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta(ctx)
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    add_rule(addon, props, meta, "A", ik=True).spline_ik = True
    add_rule(addon, props, meta, "C", ik=False)
    for name in ("Carrier", "Knob"):
        rule = add_rule(addon, props, meta, name, ik=False)
        rule.fk = rule.deform = False
        rule.target = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    rule_index, rule = next((i, rule) for i, rule in enumerate(props.bone_rules) if rule.bone_name == "A")
    followers = addon.ik_follow_chain_names(meta, rule, props.bone_rules)
    assert followers == ["C", "Branch", "Driver", "Tip"], followers

    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, rig)
    bpy.ops.object.mode_set(mode="EDIT")
    goal = rig.data.edit_bones["IK-B_Target"]
    goal.parent = rig.data.edit_bones["CTRL-Carrier"]
    goal.use_connect = False
    bpy.ops.object.mode_set(mode="POSE")
    bones = rig.pose.bones
    assert addon.ik_snap_control(rig, bones["IK-B_Target"]) == bones["CTRL-Carrier"]
    for prefix in ("FK-", "IK-", "SPL-"):
        copy_local_rotation(bones[prefix + "Driver"], rig, "CTRL-Knob")
        copy_local_rotation(bones[prefix + "Branch"], rig, "ORG-Driver", .6)
        # Connected, locked channels remain locked during the visual fit.
        bones[prefix + "Driver"].lock_rotation = (False, False, True)
    assert [name for name, _ in addon.ordered_snap_followers(rig, "IK-", followers[1:])] == [
        "Driver", "Branch", "Tip",
    ]

    def rotate(name, angle):
        bones[name].rotation_mode = "XYZ"
        bones[name].rotation_euler.x = angle

    rotate("CTRL-Knob", -.5)
    copy_local_rotation(bones["IK-B_Target"], rig, "CTRL-Knob", .5)
    rotate("FK-Driver", .25)
    rotate("FK-Branch", .18)
    rotate("FK-Tip", -.1)
    # Stale alternate pose: a one-pass copy or a tree-only order cannot fit it.
    rotate("IK-Driver", -.4)
    rotate("IK-Branch", -.3)
    names = ("ORG-A", "ORG-B", "ORG-C", "ORG-Driver", "ORG-Branch", "ORG-Tip")
    basis = {name: bones[name].matrix_basis.copy() for name in ("CTRL-Knob", "IK-B_Target", "CTRL-Carrier")}

    def snap(source, destination, checked=names):
        desired = addon.evaluated_pose_matrices(ctx, rig, checked)
        assert bpy.ops.shot_rig.snap_chain_system(
            rule_index=rule_index, source_system=source, target_system=destination,
        ) == {"FINISHED"}, props.status_message
        distance, rotation, _ = addon.snap_pose_error(ctx, rig, desired)
        assert distance < 5e-5 and rotation < math.radians(.01), (distance, rotation, props.status_message)

    ctx.scene.tool_settings.use_keyframe_insert_auto = True
    snap("FK", "IK")
    assert all(bones[name].matrix_basis == basis[name] for name in ("CTRL-Knob", "IK-B_Target"))
    assert bones["CTRL-Carrier"].matrix_basis != basis["CTRL-Carrier"]
    assert bones["IK-Driver"].rotation_euler.z == 0.0
    animation = rig.animation_data
    paths = {curve.data_path for curve in addon.iter_action_fcurves(animation.action, animation.action_slot)}
    assert all(bones[name].path_from_id("location") in paths for name in ("CTRL-Carrier", "IK-Driver", "IK-Branch", "IK-Tip"))
    assert all(bones[name].path_from_id("location") not in paths for name in ("CTRL-Knob", "IK-B_Target"))

    # Transfer from an actual alternate IK pose, not just a round-trip copy.
    rotate("IK-Driver", .35)
    rotate("IK-Branch", .4)
    snap("IK", "FK")
    targets = addon.target_system_pose_bones(ctx, rig, meta, rule, props.bone_rules, "FK")
    assert all(bones[name] in targets for name in ("FK-C", "FK-Driver", "FK-Branch", "FK-Tip"))

    # SPL fitting cannot always reproduce the limb curve, but it should
    # still transfer the independent constrained rotations of its followers.
    rig_name, system_key = rig.name, addon.ik_fk_property_key(rule)
    saved_fk = bones["SPL-Driver"].matrix_basis.copy()
    ctx.preferences.edit.use_global_undo = True
    assert bpy.ops.ed.undo_push(message="Before snapping the followers") == {"FINISHED"}
    snap("FK", "SPL", checked=names[2:])
    assert addon.current_chain_system(rig, rule) == "SPL"
    assert bones["SPL-Driver"].rotation_euler.z == 0.0
    saved_spl = bones["SPL-Driver"].matrix_basis.copy()
    assert saved_spl != saved_fk
    assert bpy.ops.ed.undo_push(message="After snapping the followers") == {"FINISHED"}
    assert bpy.ops.ed.undo() == {"FINISHED"}
    assert bpy.data.objects[rig_name][system_key] == 0.0
    assert bpy.data.objects[rig_name].pose.bones["SPL-Driver"].matrix_basis == saved_fk
    assert bpy.ops.ed.redo() == {"FINISHED"}
    assert bpy.data.objects[rig_name][system_key] == 1.0
    assert bpy.data.objects[rig_name].pose.bones["SPL-Driver"].matrix_basis == saved_spl
    addon.unregister()
    print("SNAP_FOLLOWER_DEPENDENCIES_OK")


if __name__ == "__main__":
    main()
