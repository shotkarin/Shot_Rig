"""Size Tweak and BB display shapes independently of their solver bones."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    context = bpy.context
    data = bpy.data.armatures.new("WidgetScale")
    meta = bpy.data.objects.new("META-WidgetScale", data)
    context.collection.objects.link(meta)
    addon.select_active(context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = {"Foot": (0.0, 0.1), "Toe": (0.1, 0.11), "Split": (0.2, 0.26)}
    for name, (start, end) in bones.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = ((0, 0, start), (0, 0, end))
        if name == "Toe":
            bone.parent = data.edit_bones["Foot"]
            bone.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    addon.ensure_widget_collection(context.scene)
    for name in bones:
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
        rule.deform = rule.tweak = True
        rule.target = name == "Split"
        rule.subdivide = 2 if name == "Split" else 0
        rule.bbone_segments = 4
        rule.bb_handles = True
        rule.shape_collection = addon.WGT_COLLECTION_NAME
        rule.tweak_shape_object = "WGT-SimpleSphere"
        rule.bb_shape_object = "WGT-Pyramid"
        rule.tweak_shape_uniform_scale = rule.bb_shape_uniform_scale = 0.5
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object

    def effective_size(bone):
        length = bone.bone.length if bone.use_custom_shape_bone_size else 1.0
        return bone.custom_shape_scale_xyz.x * length

    def check_scale(bone, length, scale=0.5):
        assert bone.custom_shape is not None, bone.name
        assert abs(effective_size(bone) - length * scale * 0.15) < 1e-7, bone.name

    foot_tweak = rig.pose.bones["TweakS-Foot"]
    toe_tweak = rig.pose.bones["TweakE-Toe"]
    shared = [b for b in rig.pose.bones if b.name.startswith("Tweak-") and abs(b.bone.head_local.z - 0.1) < 1e-6]
    assert len(shared) == 1
    expected = [(foot_tweak, 0.1), (toe_tweak, 0.01), (shared[0], 0.01)]
    expected.extend((b, 0.02) for b in rig.pose.bones
                    if b.name.startswith("Tweak") and b.name.split("-")[-1].startswith("Split"))
    assert sum(length == 0.02 for _, length in expected) == 4
    for source, length in (("Foot", 0.1), ("Toe", 0.01), ("Split", 0.02)):
        for segment in addon.rig_deform_segment_map(rig)[source]:
            deform = rig.data.bones[segment]
            for handle in (deform.bbone_custom_handle_start, deform.bbone_custom_handle_end):
                expected.append((rig.pose.bones[handle.name], length))
    for bone, length in expected:
        check_scale(bone, length)
    assert abs(effective_size(foot_tweak) / effective_size(toe_tweak) - 10.0) < 1e-4

    # A legacy rig's fast-refresh metadata already contains everything needed
    # to normalize the old raw widget scale without rebuilding its bones.
    for bone, _length in expected:
        bone.custom_shape_scale_xyz = (0.5,) * 3
    pointers = {bone.name: bone.as_pointer() for bone in rig.data.bones}
    rest_lengths = {bone.name: bone.length for bone in rig.data.bones}
    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    for bone, length in expected:
        check_scale(bone, length)
    assert pointers == {bone.name: bone.as_pointer() for bone in rig.data.bones}
    assert rest_lengths == {bone.name: bone.length for bone in rig.data.bones}

    toe_rule = next(rule for rule in props.bone_rules if rule.bone_name == "Toe")
    toe_rule.preserve_generated_shapes = True
    toe_rule.tweak_shape_uniform_scale = 1.0
    toe_tweak.custom_shape_scale_xyz = (0.33,) * 3
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert abs(toe_tweak.custom_shape_scale_xyz.x - 0.33) < 1e-6
    toe_rule.preserve_generated_shapes = False
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    check_scale(toe_tweak, 0.01, 1.0)
    addon.unregister()
    print("POINT_WIDGET_META_SEGMENT_SCALE_OK")


if __name__ == "__main__":
    main()
