# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a META-owned goal and driven common bend, then remove the mapping."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import RecordingLayout
from test_snap_follower_dependencies import add_rule, copy_local_rotation, load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta(ctx)
    bpy.ops.object.mode_set(mode="EDIT")
    pivot = meta.data.edit_bones.new("Pivot")
    pivot.head, pivot.tail = (0, 0, 0), (0, 0, 1)
    extra = meta.data.edit_bones.new("Extra")
    extra.head, extra.tail = (2, 0, 0), (2, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    add_rule(addon, props, meta, "A", ik=True)
    add_rule(addon, props, meta, "C", ik=False)
    for name in ("Carrier", "Knob", "Pivot", "Extra"):
        rule = add_rule(addon, props, meta, name, ik=False)
        rule.fk = rule.deform = False
        rule.target = name != "Pivot"
    copy_local_rotation(meta.pose.bones["Knob"], meta, "Carrier", .8)
    copy_local_rotation(meta.pose.bones["Branch"], meta, "Knob")
    copy_local_rotation(meta.pose.bones["Driver"], meta, "Extra")
    copy_local_rotation(meta.pose.bones["Extra"], meta, "Carrier", .4)

    def block(name):
        return next(r for r in props.bone_rules if r.bone_name == name)

    def generate(fast=False, status="FINISHED"):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {status}, props.status_message
        return props.rig_object

    leg = block("A")
    assert not leg.snap_mapping
    props.active_rule_index = 0
    bpy.ops.object.mode_set(mode="EDIT")
    editor = meta.data.edit_bones["A"]
    editor.shot_rig_block_snap_mapping = True
    editor.shot_rig_block_snap_compensate = True
    editor.shot_rig_block_snap_parent = "Pivot"
    editor.shot_rig_block_snap_controller = "Knob"
    editor.shot_rig_block_snap_source = "Carrier"
    layout = RecordingLayout()
    addon.draw_active_bone_rule(layout, ctx, props, leg)
    for field in ("snap_parent", "snap_controller", "snap_source"):
        assert ("prop_search", "shot_rig_block_" + field) in layout.calls
    bpy.ops.object.mode_set(mode="OBJECT")
    assert bpy.ops.shot_rig.snap_link(rule_index=0) == {"FINISHED"}
    leg.snap_links[0].snap_controller = "Extra"
    assert bpy.ops.shot_rig.snap_link(rule_index=0) == {"FINISHED"}
    assert bpy.ops.shot_rig.snap_link(rule_index=0, remove_index=1) == {"FINISHED"}
    addon.save_bone_rules_to_meta(props, meta, force=True)
    addon.load_bone_rules_from_meta(props, meta)
    leg = block("A")
    assert leg.snap_mapping and leg.snap_compensate
    assert len(leg.snap_links) == 1 and leg.snap_links[0].snap_controller == "Extra"
    assert not leg.snap_links[0].snap_source
    assert (leg.snap_parent, leg.snap_controller, leg.snap_source) == ("Pivot", "Knob", "Carrier")
    assert leg.snap_parent_uid and leg.snap_controller_uid and leg.snap_source_uid
    bpy.ops.object.mode_set(mode="EDIT")
    meta.data.edit_bones["Pivot"].name = "Heel"
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    assert block("A").snap_parent == "Heel"
    goal = "IK-B_Target"
    ctrl = "CTRL-Knob"

    def check_parent():
        assert rig.data.bones[goal].parent.name == "MCH-Heel", props.status_message
        assert rig.data.bones["DEF-C"].parent.name == "DEF-B"

    check_parent()
    path = rig.pose.bones[ctrl].constraints[0].path_from_id("influence")
    assert rig.animation_data.drivers.find(path)
    extra_path = rig.pose.bones["CTRL-Extra"].constraints[0].path_from_id("influence")
    assert not rig.animation_data.drivers.find(extra_path)
    assert abs(rig.path_resolve(extra_path) - .4) < 1e-5
    for value in (0., .5, 1.):
        addon.set_ik_fk_value_unkeyed(ctx, rig, block("A"), value)
        memberships = list(rig.data.bones[goal].collections)
        assert memberships and all(c.parent and c.name == f"Hidden ({c.parent.name})"
                                   and not c.is_visible for c in memberships), [c.name for c in memberships]
        assert abs(rig.path_resolve(path) - value * .8) < 1e-5
    generate(fast=True)
    check_parent()
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, rig)
    bpy.ops.object.mode_set(mode="POSE")
    bones = rig.pose.bones
    shared = addon.shared_snap_controls(rig, props.bone_rules, ["C", "Branch", "Driver"], block("A"))
    assert {b.name for b in shared} == {ctrl, "CTRL-Extra"}
    for name in (ctrl, "CTRL-Carrier", "FK-Branch", "IK-Branch", "FK-Driver", "IK-Driver"):
        bones[name].rotation_mode = "XYZ"
    addon.set_ik_fk_value_unkeyed(ctx, rig, block("A"), 1.)
    bones["CTRL-Carrier"].rotation_euler.x = .5
    bones[ctrl].rotation_euler.x = .1
    bones["IK-Branch"].rotation_euler.x = .2
    bones["IK-Driver"].rotation_euler.x = -.3
    for source, dest, angle in (("IK", "FK", .5), ("FK", "IK", .1)):
        before = addon.evaluated_pose_matrices(ctx, rig, ["ORG-C", "ORG-Branch", "ORG-Driver"])
        assert bpy.ops.shot_rig.snap_chain_system(
            rule_index=0, source_system=source, target_system=dest,
        ) == {"FINISHED"}, props.status_message
        assert abs(bones[ctrl].rotation_euler.x - angle) < 1e-5, bones[ctrl].rotation_euler[:]
        assert abs(bones[dest + "-Branch"].rotation_euler.x - .2) < 1e-5
        assert abs(bones[dest + "-Driver"].rotation_euler.x + .3) < 1e-5
        distance, rotation, _ = addon.snap_pose_error(ctx, rig, before)
        assert distance < 1e-5 and rotation < .001, (distance, rotation)

    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    con = meta.pose.bones["Heel"].constraints.new("COPY_LOCATION")
    con.target, con.subtarget = meta, "A"
    generate(status="CANCELLED")
    assert "cycle" in props.status_message, props.status_message
    check_parent()
    meta.pose.bones["Heel"].constraints.remove(con)
    block("A").snap_links[0].snap_source = "Carrier"
    block("A").snap_parent = "Carrier"
    generate(fast=True, status="CANCELLED")
    assert "Generate RIG" in props.status_message
    check_parent()
    generate()
    assert rig.data.bones[goal].parent.name == "CTRL-Carrier"
    for blend in (0., .5, 1., 0.):
        addon.set_ik_fk_value_unkeyed(ctx, rig, block("A"), blend)
        assert addon.generated_control_bone_is_visible(rig.data.bones["CTRL-Carrier"]) == (blend > 0.)
        assert not addon.generated_control_bone_is_visible(rig.data.bones[goal])
    assert rig.animation_data.drivers.find(extra_path)
    block("A").preserve_generated_shapes = True
    block("A").keep_rig_relations = True
    block("Knob").preserve_generated_constraints = True
    addon.set_ik_fk_value_unkeyed(ctx, rig, block("A"), 0.)
    block("A").snap_mapping = False
    generate()
    addon.set_ik_fk_value_unkeyed(ctx, rig, block("A"), 1.)
    assert addon.generated_control_bone_is_visible(rig.data.bones[goal])
    assert rig.data.bones[goal].parent.name != "CTRL-Carrier"
    assert not rig.animation_data.drivers.find(path)
    assert abs(rig.path_resolve(path) - .8) < 1e-5

    # Simulate the saved pre-mapping META with two separate legacy opt-ins.
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    leg = block("A")
    leg.snap_migrated = leg.snap_compensate = False
    leg.snap_controller = leg.snap_source = ""
    leg.snap_mapping = True
    leg.snap_parent = "Heel"  # Earlier parent-only mapping must not suppress the legacy bend.
    leg.snap_links.clear()
    block("Knob").snap_shared_rotation = block("Extra").snap_shared_rotation = True
    for _ in range(2):
        addon.save_bone_rules_to_meta(props, meta, force=True)
        addon.load_bone_rules_from_meta(props, meta)
        leg = block("A")
        assert leg.snap_migrated and leg.snap_mapping and leg.snap_compensate
        assert leg.snap_parent == "Heel"
        assert len(leg.snap_links) == 1
        assert {leg.snap_controller, leg.snap_links[0].snap_controller} == {"Knob", "Extra"}
        assert not leg.snap_source and not leg.snap_links[0].snap_source
    generate()
    assert not rig.animation_data.drivers.find(path)
    assert not rig.animation_data.drivers.find(extra_path)
    addon.unregister()
    print("META_SNAP_MAPPING_OK")


if __name__ == "__main__":
    main()
