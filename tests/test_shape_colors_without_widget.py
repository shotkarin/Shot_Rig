"""Generate and Regenerate must apply both palette types without a widget."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_multi_bone_block_selection import make_armature
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_armature("META-Color-Without-Widget")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    addon.ensure_widget_collection(ctx.scene)
    bpy.ops.object.mode_set(mode="EDIT")
    meta.data.edit_bones["B"].parent = meta.data.edit_bones["A"]
    bpy.ops.object.mode_set(mode="OBJECT")

    for name in ("A", "B"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.target = True
        rule.deform = rule.tweak = False
        rule.shape_collection = addon.WGT_COLLECTION_NAME
        rule.tgt_shape_object = "__NONE__"
        rule.tgt_shape_color = "THEME09"

    def generate(fast=False):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
        return [props.rig_object.pose.bones[name] for name in ("CTRL-A", "CTRL-B")]

    bones = generate()
    assert all(bone.custom_shape is None and bone.color.palette == "THEME09" for bone in bones)
    for rule in props.bone_rules:
        rule.tgt_shape_color = "THEME04"
    bones = generate(fast=True)
    assert all(bone.custom_shape is None and bone.color.palette == "THEME04" for bone in bones)

    channels = {
        "normal": (.2, .5, .8),
        "select": (.6, .3, .7),
        "active": (.8, .4, .2),
    }
    for rule in props.bone_rules:
        rule.tgt_shape_color = "CUSTOM"
        for channel, color in channels.items():
            setattr(rule, "tgt_shape_color_" + channel, color)

    def verify_custom(bones, desired):
        for bone in bones:
            assert bone.custom_shape is None and bone.color.palette == "CUSTOM"
            for channel, color in desired.items():
                actual = tuple(getattr(bone.color.custom, channel))
                assert max(abs(a - b) for a, b in zip(actual, color)) <= 1 / 255, (actual, color)

    verify_custom(generate(), channels)
    channels["normal"] = (.3, .7, .9)
    for rule in props.bone_rules:
        rule.tgt_shape_color_normal = channels["normal"]
    verify_custom(generate(fast=True), channels)

    for rule in props.bone_rules:
        rule.preserve_generated_shapes = True
        rule.tgt_shape_color = "THEME01"
    verify_custom(generate(fast=True), channels)
    verify_custom(generate(), channels)
    addon.unregister()
    print("SHAPE_COLORS_WITHOUT_WIDGET_OK")


if __name__ == "__main__":
    main()
