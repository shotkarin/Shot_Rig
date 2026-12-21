"""Blender: both EXPORT Preview operators share a non-destructive Action picker."""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_subdivide_weights import make_meta
from test_retarget_bake_ui import generate


def main():
    addon = load_addon()
    context = bpy.context
    scene = context.scene
    props = scene.shot_rig_props
    meta = make_meta()
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Bone"])
    rule.deform = rule.fk = True
    rig = generate(addon, meta, props)
    addon.switch_to_object_mode(context)
    addon.select_active(context, rig)
    anim = rig.animation_data_create()
    bone = rig.pose.bones["FK-Bone"]
    rig["test.value"] = 0.25

    def keyed(action, name, end, amount):
        slot = action.slots.new('OBJECT', name)
        anim.action, anim.action_slot = action, slot
        for frame, x in [(1, 0), (end, amount)]:
            bone.location.x = x
            bone.keyframe_insert("location", frame=frame)
            rig["test.value"] = float(x)
            rig.keyframe_insert('["test.value"]', frame=frame)
        return slot

    multi = bpy.data.actions.new("Multiple")
    first = keyed(multi, "First", 7, 3)
    second = keyed(multi, "Second", 10, 5)
    multi.slots.new('OBJECT', "Empty")
    single = bpy.data.actions.new("Single")
    keyed(single, "Object", 4, 2)
    single.slots.new('KEY', "Shapes")
    active = bpy.data.actions.new("Working")
    current = keyed(active, "Current", 3, 1)
    scene.frame_set(2, subframe=0.25)
    old = (bone.location.x, rig["test.value"], anim.last_slot_identifier)
    rig.shot_rig_sync_length = True
    make = bpy.ops.shot_rig.prepare_export_rig
    add = bpy.ops.shot_rig.add_export_action

    def run(op, ok=True):
        assert op() == ({"FINISHED"} if ok else {"CANCELLED"}), props.status_message
        assert anim.action == active and anim.action_slot == current and anim.use_nla
        assert (scene.frame_current, scene.frame_subframe) == (2, 0.25)
        assert (bone.location.x, rig["test.value"], anim.last_slot_identifier) == old

    rig.shot_rig_export_action = multi
    run(make, False)
    assert not rig.shot_rig_export_target
    rig.shot_rig_export_slot = "First"
    run(make)
    output = rig.shot_rig_export_target
    assert addon.slot_range(*addon.active_clip(output)) == (1, 7)
    assert output.animation_data.action_slot.name_display == "First"
    rig.shot_rig_export_slot = "Second"
    run(add)
    assert addon.slot_range(*addon.active_clip(output)) == (1, 10)
    scene.frame_set(10)
    assert abs(output.pose.bones["DEF-Bone"].location.x - 5) < 1e-5
    scene.frame_set(2, subframe=0.25)
    for bad in ("", "Removed", "Empty"):
        rig.shot_rig_export_slot = bad
        run(add, False)
    assert len(addon.export_clips(output)) == 2
    rig.shot_rig_export_action = single
    assert not rig.shot_rig_export_slot
    run(add)
    assert addon.slot_range(*addon.active_clip(output)) == (1, 4)
    rig.shot_rig_export_slot = "Shapes"
    run(make, False)
    rig.shot_rig_export_action = None
    assert not rig.shot_rig_export_slot
    rig.shot_rig_export_slot = "Orphan"
    run(add, False)
    rig.shot_rig_export_slot = ""
    run(add)
    assert addon.slot_range(*addon.active_clip(output)) == (1, 3)
    rig.shot_rig_export_action = output.animation_data.action
    run(make, False)
    rig.shot_rig_export_action = multi
    anim.action, anim.action_slot = multi, first
    assert add() == {"FINISHED"}, props.status_message
    assert output.animation_data.action_slot.name_display == "First"
    assert anim.action_slot == first
    anim.action = None
    strip = anim.nla_tracks.new().strips.new("Base", 20, active)
    strip.action_slot = current
    rig.shot_rig_export_action = None
    assert make() == {"FINISHED"}, props.status_message
    nla_output = rig.shot_rig_export_target
    assert addon.slot_range(*addon.active_clip(nla_output)) == (20, 22)
    rig.shot_rig_export_action = single
    assert add() == {"FINISHED"}, props.status_message
    assert addon.slot_range(*addon.active_clip(nla_output)) == (1, 4)
    assert not anim.action and anim.use_nla
    scene.frame_set(4)
    assert abs(nla_output.pose.bones["DEF-Bone"].location.x - 2) < 1e-5
    rig.shot_rig_sync_length = False
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 5, 3
    rig["test.value"] = 0.25
    assert add() == {"CANCELLED"}
    assert not anim.action and anim.use_nla and rig["test.value"] == 0.25, (anim.action, anim.use_nla, rig["test.value"])
    rig.shot_rig_retarget_frame_start = 2
    rig.shot_rig_export_action = multi
    rig.shot_rig_export_slot = "Second"
    anim.action = active
    anim.action_slot = None
    anim.action_influence = 0.375
    anim.action_blend_type = "ADD"
    anim.use_nla = False
    name = rig.name
    assert bpy.ops.ed.undo_push(message="Before chosen Slot") == {"FINISHED"}
    assert add() == {"FINISHED"}, props.status_message
    assert bpy.ops.ed.undo_push(message="After chosen Slot") == {"FINISHED"}
    for op, count in [(bpy.ops.ed.undo, 2), (bpy.ops.ed.redo, 3)]:
        assert op() == {"FINISHED"}
        rig = bpy.data.objects[name]
        assert rig.shot_rig_export_action.name == "Multiple" and rig.shot_rig_export_slot == "Second"
        anim = rig.animation_data
        assert anim.action.name == "Working" and anim.action_slot is None
        assert anim.action_influence == 0.375 and anim.action_blend_type == "ADD" and not anim.use_nla
        output = rig.shot_rig_export_target
        assert len(addon.export_clips(output)) == count
    assert addon.slot_range(*addon.active_clip(output)) == (2, 3)
    rig.animation_data_clear()
    assert make() == {"FINISHED"}
    assert rig.animation_data is None
    print("PREVIEW_ACTION_SLOT_AND_NLA_OK")


if __name__ == "__main__":
    main()
