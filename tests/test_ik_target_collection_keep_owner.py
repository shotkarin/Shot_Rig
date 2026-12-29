"""An ordinary foot matches the FK widget without changing the IK target's Root space."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    context = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    foot = meta.data.edit_bones.new("Foot.R")
    foot.parent = meta.data.edit_bones["Bone.003"]
    foot.head = foot.parent.tail.copy()
    foot.tail = foot.head + (foot.parent.x_axis * .5)
    foot.use_connect = True
    parent = foot
    for bone_name in ("Toe.R", "ToeTip.R"):
        toe = meta.data.edit_bones.new(bone_name)
        toe.parent = parent
        toe.head = parent.tail + (parent.x_axis * .15)
        toe.tail = toe.head + (parent.tail - parent.head).normalized() * .25
        parent = toe
    roll = meta.data.edit_bones.new("Roll.R")
    roll.head, roll.tail = (0, 3, 0), (0, 3, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    addon.ensure_widget_collection(context.scene)
    chain = props.bone_rules.add()
    chain.bone_name = "Bone.001"
    chain.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[chain.bone_name])
    chain.fk = chain.ik = True
    chain.preserve_generated_shapes = True
    chain.shape_collection = addon.WGT_COLLECTION_NAME
    chain.ik_shape_object = "WGT-SimpleSphere"
    chain.ik_shape_color = "THEME03"
    foot_rule = props.bone_rules.add()
    foot_rule.bone_name = "Foot.R"
    foot_rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Foot.R"])
    foot_rule.preserve_generated_shapes = False
    foot_rule.preserve_generated_constraints = False
    foot_rule.shape_collection = addon.WGT_COLLECTION_NAME
    foot_rule.fk_shape_object = "WGT-Circle"
    foot_rule.ik_shape_object = "WGT-Circle"
    foot_rule.fk_shape_color = "THEME01"
    foot_rule.fk_shape_rotation = (0.1, 0.2, 0.3)
    foot_rule.fk_shape_translation_y = 0.2
    foot_rule.fk_shape_uniform_scale = 0.7
    roll_rule = props.bone_rules.add()
    roll_rule.bone_name = "Roll.R"
    roll_rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Roll.R"])
    roll_rule.target = True
    connectors = addon.connector_child_map(meta, props.bone_rules)
    assert connectors == {"Toe.R": "Foot.R", "ToeTip.R": "Toe.R"}, connectors

    def generate(fast=False):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
        return props.rig_object

    rig = generate()
    name = "IK-Bone.003_Target"
    widget_names = (name, "FK-Foot.R", "FK-Toe.R", "IK-Toe.R")
    parent_name = "Root"
    assert rig.data.bones[name].parent.name == parent_name
    solver = rig.pose.bones["IK-Bone.001_Parent"]
    assert any(c.type == "DAMPED_TRACK" and c.subtarget == name for c in solver.constraints)

    def assert_matching_widgets(rig):
        target = rig.pose.bones[name]
        fk = rig.pose.bones["FK-Foot.R"]
        assert target.custom_shape == fk.custom_shape == bpy.data.objects["WGT-Circle"]
        assert target.custom_shape_transform is None and target.use_custom_shape_bone_size
        for field in ("custom_shape_scale_xyz", "custom_shape_translation", "custom_shape_rotation_euler"):
            assert all(abs(a - b) < 1e-6 for a, b in zip(getattr(target, field), getattr(fk, field))), field
        assert target.color.palette == "THEME03" and fk.color.palette == "THEME01"
        for widget_name in widget_names:
            widget = rig.pose.bones[widget_name]
            recipe = json.loads(widget[addon.FAST_SHAPE_BINDING_KEY])
            assert widget.custom_shape is not None
            assert recipe["scale_factor"] == 1.0, widget_name
            assert all(abs(value - 0.7) < 1e-6 for value in widget.custom_shape_scale_xyz), widget_name

    assert_matching_widgets(rig)
    recipe = json.loads(rig.pose.bones[name][addon.FAST_SHAPE_BINDING_KEY])
    assert recipe["source"] == "Bone.001" and recipe["transform_source"] == "Foot.R"
    rig[addon.ik_fk_property_key(chain)] = 1.0
    addon.update_ik_fk_collection_visibility(rig)
    bone = rig.data.bones[name]
    home = next(c for c in bone.collections if c.name.startswith("IK"))
    home_name = home.name
    manual_scale = (1.25, 1.25, 1.25)

    # Simulate an existing rig that still stores the old generated scale.
    for widget_name in widget_names:
        addon.multiply_custom_shape_scale(rig.pose.bones[widget_name], 3.0)
    original_bones = {b.name: b.as_pointer() for b in rig.data.bones}
    assert generate(fast=True) == rig
    assert {b.name: b.as_pointer() for b in rig.data.bones} == original_bones
    assert_matching_widgets(rig)

    def edit_widget(rig):
        target = rig.pose.bones[name]
        target.custom_shape_scale_xyz = manual_scale
        target.custom_shape_transform = rig.pose.bones["Root"]
        target.use_custom_shape_bone_size = False

    def hide(rig):
        bone = rig.data.bones[name]
        hidden = rig.data.collections_all.get("Manual Foot Hidden")
        if hidden is None:
            hidden = rig.data.collections.new("Manual Foot Hidden")
        hidden.is_visible = False
        hidden.assign(bone)
        for collection in tuple(bone.collections):
            if collection != hidden:
                collection.unassign(bone)

    hide(rig)
    edit_widget(rig)
    generate(fast=True)
    assert tuple(bone.collections) == (home,)
    assert_matching_widgets(rig)
    assert rig.data.bones[name].parent.name == parent_name
    hide(rig)
    edit_widget(rig)
    rig = generate()
    assert [c.name for c in rig.data.bones[name].collections] == [f"Hidden ({home_name})"]
    rig[addon.ik_fk_property_key(props.bone_rules[0])] = 1.0
    addon.update_ik_fk_collection_visibility(rig)
    assert [c.name for c in rig.data.bones[name].collections] == [home_name]
    assert_matching_widgets(rig)

    props.bone_rules[0].preserve_generated_shapes = False
    props.bone_rules[1].preserve_generated_shapes = True
    hide(rig)
    edit_widget(rig)
    generate(fast=True)
    assert [c.name for c in rig.data.bones[name].collections] == ["Manual Foot Hidden"]
    rig = generate()
    assert [c.name for c in rig.data.bones[name].collections] == ["Manual Foot Hidden"]
    assert tuple(rig.pose.bones[name].custom_shape_scale_xyz) == manual_scale
    assert rig.pose.bones[name].custom_shape_transform == rig.pose.bones["Root"]
    target = rig.pose.bones[name]
    target.custom_shape_transform = None
    target.use_custom_shape_bone_size = True

    # Keep protects intentional size differences even for the same widget.
    for fast in (True, False):
        rig.pose.bones["FK-Foot.R"].custom_shape_scale_xyz = (0.8,) * 3
        rig.pose.bones["IK-Toe.R"].custom_shape_scale_xyz = (1.1,) * 3
        rig.pose.bones["FK-Toe.R"].custom_shape_scale_xyz = (0.6,) * 3
        rig.pose.bones[name].custom_shape_scale_xyz = (1.2,) * 3
        rig.pose.bones[name].custom_shape_translation = (0.01, 0.06, -0.03)
        rig = generate(fast)
        sizes = dict(zip(widget_names, (1.2, 0.8, 0.6, 1.1)))
        for widget_name, scale in sizes.items():
            assert all(abs(v - scale) < 1e-6 for v in rig.pose.bones[widget_name].custom_shape_scale_xyz), widget_name
        assert abs(rig.pose.bones[name].custom_shape_translation.x - 0.01) < 1e-6
        assert [c.name for c in rig.data.bones[name].collections] == ["Manual Foot Hidden"]

    # Deliberately different objects and equal custom paired sizes remain as-is.
    rig.pose.bones["IK-Toe.R"].custom_shape = bpy.data.objects["WGT-SimpleSphere"]
    rig.pose.bones["IK-Toe.R"].custom_shape_scale_xyz = (2.0,) * 3
    for widget_name in ("FK-Foot.R", name):
        rig.pose.bones[widget_name].custom_shape_scale_xyz = (0.5,) * 3
    generate(fast=True)
    assert tuple(rig.pose.bones["IK-Toe.R"].custom_shape_scale_xyz) == (2.0,) * 3
    assert tuple(rig.pose.bones[name].custom_shape_scale_xyz) == (0.5,) * 3

    def reparent_goal():
        addon.activate_object(context, rig)
        bpy.ops.object.mode_set(mode="EDIT")
        rig.data.edit_bones[name].parent = rig.data.edit_bones["CTRL-Roll.R"]
        bpy.ops.object.mode_set(mode="OBJECT")

    # Current rigs use explicit IK Target Setup: a manual reparent alone
    # must not survive Generate. Only a pre-migration owner uses Relations.
    assert props.bone_rules[1].snap_migrated
    reparent_goal()
    generate()
    assert rig.data.bones[name].parent.name == "Root"
    props.bone_rules[1].snap_migrated = False
    reparent_goal()
    generate()
    assert rig.data.bones[name].parent.name == "CTRL-Roll.R"
    props.bone_rules[0].preserve_generated_shapes = True
    props.bone_rules[1].preserve_generated_shapes = False
    generate()
    assert rig.data.bones[name].parent.name == "Root"
    addon.unregister()
    print("IK_TARGET_COLLECTIONS_HONOR_DIRECT_FOOT_KEEP_FLAG_ON_GENERATE_AND_REGENERATE")


if __name__ == "__main__":
    main()
