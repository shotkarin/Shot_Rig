"""Native Scale proxies write the canonical rule only for compatible shapes."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_multi_bone_block_selection import load_addon, make_armature
from test_generated_system_ui import RecordingLayout


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_armature("META-Shape-Scale")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    addon.ensure_widget_collection(ctx.scene)
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in enumerate(("C", "D"), 1):
        bone = meta.data.edit_bones.new(name)
        bone.head, bone.tail = (i, 1, 0), (i, 1, 1)
    bpy.ops.object.mode_set(mode="POSE")
    for name in ("A", "B", "C", "D"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.shape_collection = addon.WGT_COLLECTION_NAME
        rule.shapes_collapsed = False
        rule.fk = name != "D"
        rule.fk_shape_object = "__NONE__" if name == "C" else "WGT-Circle"
    props.active_rule_index = 0
    for bone in meta.pose.bones:
        bone.select = True
    a, b, c, d = props.bone_rules
    modifier_layout = RecordingLayout()
    addon.draw_active_bone_rule(modifier_layout, ctx, props, a)
    assert ("operator", "shot_rig.edit_bone_shape_scale") not in modifier_layout.calls
    assert modifier_layout.calls.count(("prop", "shot_rig_block_fk_shape_uniform_scale")) == 1
    bones = meta.data.bones
    bones["A"].shot_rig_block_fk_shape_uniform_scale = .75
    assert a.fk_shape_uniform_scale == .75
    assert b.fk_shape_uniform_scale == 1
    for bone in bones:
        bone.shot_rig_block_fk_shape_uniform_scale = .5
    assert [r.fk_shape_uniform_scale for r in (a, b, c, d)] == [.5, .5, 1, 1]
    a.keep_rig_overrides = True
    # Icon is shown only when the effective weight protection is on.
    for keep in (True, False):
        a.keep_rig_weights = keep
        icons = []

        class Capture(RecordingLayout):
            def _child(self):
                return self

            def context_pointer_set(self, *_args):
                pass

            def label(self, _text="", **kwargs):
                icons.append(kwargs.get("icon"))

        class ListProbe:
            layout_type = "DEFAULT"
            filter_name = ""

        addon.SHOTRIG_UL_bone_rules.draw_item(ListProbe(), ctx, Capture(), props, a, 0,
                                              props, "active_rule_index", 0)
        assert ("GROUP_VERTEX" in icons) == keep
    addon.unregister()
    print("BONE_SHAPE_BATCH_SCALE_LOOK_AND_WEIGHT_ICON_OK")


if __name__ == "__main__":
    main()
