"""Native checkbox proxies honor each META block's dependencies and ownership."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import RecordingLayout
from test_multi_bone_block_selection import make_armature
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_armature("META-Batch-Flags")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    bpy.ops.object.mode_set(mode="EDIT")
    for name in ("C", "WithoutBlock"):
        bone = meta.data.edit_bones.new(name)
        bone.head, bone.tail = (0, 0, 2), (0, 0, 3)
    bpy.ops.object.mode_set(mode="OBJECT")
    for name in ("A", "B", "C"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        addon.mark_rule_owner(rule, meta)
        rule.deform = True
    folder = props.bone_rules.add()
    folder.is_collection_block = True
    folder.collection_title = "Folder"
    props.active_rule_index = 0
    first, second, unrelated = list(props.bone_rules)[:3]
    for mode in ("EDIT", "POSE"):
        bpy.ops.object.mode_set(mode=mode)
        bones = meta.data.edit_bones if mode == "EDIT" else meta.pose.bones
        for bone in bones:
            bone.select = bone.name != "C"
            if mode == "EDIT":
                bone.select_head = bone.select_tail = bone.select
        data_bones = meta.data.edit_bones if mode == "EDIT" else meta.data.bones

        def set_selected(flag, value):
            for bone in bones:
                if bone.select:
                    setattr(data_bones[bone.name], "shot_rig_block_" + flag, value)

        layout = RecordingLayout()
        addon.draw_active_bone_rule(layout, ctx, props, first)
        assert ("prop", "shot_rig_block_deform") in layout.calls
        assert ("prop", "deform") not in layout.calls
        second_bone = bones["B"]
        second_bone.select = False
        if mode == "EDIT":
            second_bone.select_head = second_bone.select_tail = False
        single_layout = RecordingLayout()
        addon.draw_active_bone_rule(single_layout, ctx, props, first)
        assert single_layout.calls == layout.calls
        assert single_layout.operator_options == layout.operator_options
        second_bone.select = True
        if mode == "EDIT":
            second_bone.select_head = second_bone.select_tail = True
        data_bones["A"].shot_rig_block_deform = False
        assert not first.deform and second.deform and unrelated.deform
        set_selected("deform", True)
        assert first.deform and second.deform and unrelated.deform
        set_selected("deform", False)
        assert not first.deform and not second.deform and unrelated.deform
        set_selected("deform", True)
        set_selected("keep_rig_overrides", True)
        assert first.keep_rig_overrides and second.keep_rig_overrides
        assert not unrelated.keep_rig_overrides and not folder.keep_rig_overrides
        set_selected("keep_rig_shapes", False)
        assert not first.keep_rig_shapes and not second.keep_rig_shapes
        assert first.keep_rig_constraints and second.keep_rig_relations
        assert first.keep_rig_weights and second.keep_rig_weights
        assert unrelated.keep_rig_weights and folder.keep_rig_weights
        set_selected("keep_rig_weights", False)
        assert not first.keep_rig_weights and not second.keep_rig_weights
        assert unrelated.keep_rig_weights and folder.keep_rig_weights
        set_selected("keep_rig_weights", True)
        assert first.keep_rig_weights and second.keep_rig_weights
        # Keeping constraints no longer locks Deform or the rest of META.
        set_selected("deform", False)
        assert not first.deform and not second.deform
        set_selected("bbone_segments", 5)
        assert first.bbone_segments == second.bbone_segments == 1
        set_selected("deform", True)
        set_selected("keep_rig_shapes", True)
        set_selected("keep_rig_overrides", False)
        assert {bone.name for bone in bones if bone.select} == {"A", "B", "WithoutBlock"}
        assert props.active_rule_index == 0
        set_selected("bbone_segments", 5)
        assert first.bbone_segments == second.bbone_segments == 5
        assert unrelated.bbone_segments == 1
        set_selected("bbone_segments", 1)
        set_selected("fk", True)
        set_selected("damped_track", True)
        set_selected("dynamics_fields", .5)
        set_selected("deform", False)
        set_selected("tweak", True)
        set_selected("tweak_dynamics", True)
        assert first.tweak_dynamics and second.tweak_dynamics
        set_selected("tweak_fields", .25)
        set_selected("tweak_field_collection", "Breeze")
        set_selected("dynamics_field_collection", "Gust")
        assert first.tweak_field_collection == second.tweak_field_collection == "Breeze"
        assert first.dynamics_field_collection == second.dynamics_field_collection == "Gust"
        assert not unrelated.tweak_field_collection and not unrelated.dynamics_field_collection
        assert first.dynamics_fields == second.dynamics_fields == .5
        assert first.tweak_fields == second.tweak_fields == .25
        assert unrelated.dynamics_fields == unrelated.tweak_fields == 0.
        set_selected("tweak_dynamics", False)
        set_selected("deform", True)
        set_selected("dynamics_collision", True)
        set_selected("dynamics_collection", "Body " + mode)
        set_selected("dynamics_radius", .035)
        for rule in (first, second):
            assert rule.dynamics_collection == "Body " + mode
            assert abs(rule.dynamics_radius - .035) < 1e-6
        assert not unrelated.dynamics_collision
        set_selected("dynamics_collision", False)
        set_selected("damped_track", False)
        bpy.ops.object.mode_set(mode="OBJECT")
    addon.unregister()
    print("BONE_BLOCK_BATCH_FLAGS_OK")


if __name__ == "__main__":
    main()
