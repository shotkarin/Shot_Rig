"""The Add Bone Block defaults load real bundled widgets and respect overrides."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bone_block_rename import load_addon, new_armature


def main():
    addon = load_addon()
    context = bpy.context
    props = context.scene.shot_rig_props
    meta = new_armature("META-DefaultWidgets")
    rig = new_armature("RIG-DefaultWidgets")
    addon.ensure_rig_pair_identity(meta, rig)
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    addon.select_active(context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = meta.data.edit_bones.new("Test")
    bone.head, bone.tail = (0, 0, 0), (0, 0, 1)
    bone.bbone_segments = 4
    bone.select = bone.select_head = bone.select_tail = True
    meta.data.edit_bones.active = bone
    assert bpy.ops.shot_rig.add_bone_rule() == {"FINISHED"}, props.status_message
    rule = props.bone_rules[0]
    assert rule.tweak and rule.bb_handles
    assert (rule.tweak_shape_object, rule.bb_shape_object) == ("WGT-SimpleSphere", "WGT-Pyramid")
    assert rule.tgt_shape_color == "THEME09"
    assert rule.spl_shape_color == "THEME07"
    addon.switch_to_object_mode(context)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object

    def check(tweak_shape, handle_shape):
        for name in ("TweakS-Test", "TweakE-Test"):
            assert rig.pose.bones[name].custom_shape.name == tweak_shape, name
        for name in ("BBSH-Test", "BBEH-Test"):
            assert rig.pose.bones[name].custom_shape.name == handle_shape, name

    check("WGT-SimpleSphere", "WGT-Pyramid")
    vertices = rig.pose.bones["BBSH-Test"].custom_shape.data.vertices
    assert len(vertices) == 5
    tip_y = max(v.co.y for v in vertices)
    assert min(v.co.y for v in vertices) > 0
    assert sum(abs(v.co.y - tip_y) < 1e-6 for v in vertices) == 1
    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    props.bone_rules[0].tweak_shape_object = "WGT-Cube"
    props.bone_rules[0].bb_shape_object = "WGT-Arrow"
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    check("WGT-Cube", "WGT-Arrow")
    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    check("WGT-Cube", "WGT-Arrow")
    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    props.bone_rules[0].target = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    assert rig.pose.bones["CTRL-Test"].color.palette == "THEME09"

    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    props.bone_rules[0].tgt_shape_color = "THEME07"
    addon.save_bone_rules_to_meta(props, meta, force=True)
    addon.load_bone_rules_from_meta(props, meta)
    assert props.bone_rules[0].tgt_shape_color == "THEME07"
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert rig.pose.bones["CTRL-Test"].color.palette == "THEME07"
    addon.unregister()
    print("DEFAULT_WIDGETS_AND_CTRL_PALETTE_OK")


if __name__ == "__main__":
    main()
