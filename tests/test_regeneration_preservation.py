import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy
from mathutils import Euler, Matrix, Vector


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_regeneration_preservation_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    return module


def create_meta():
    armature = bpy.data.armatures.new("META-Preserve_Data")
    meta = bpy.data.objects.new("META-Preserve", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    root = armature.edit_bones.new("Body")
    root.head = (0.0, 0.0, 0.0)
    root.tail = (0.0, 0.0, 1.0)
    root.use_connect = True  # Blender can retain this flag without a parent.
    child = armature.edit_bones.new("Chest")
    child.head = root.tail
    child.tail = (0.0, 0.0, 2.0)
    child.parent = root
    child.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def generate(module, props):
    result = bpy.ops.shot_rig.generate()
    assert result == {"FINISHED"}, props.status_message
    rig = props.rig_object
    for transient_key in (
        "shot_rig_copied_animation_curves",
        "shot_rig_copied_meta_pose_drivers",
        "shot_rig_baked_animation_bones",
        "shot_rig_deferred_driver_targets",
        module.RIG_UNRESOLVED_DRIVER_TARGETS_KEY,
        "shot_rig_animation_warning",
    ):
        assert transient_key not in rig
    return rig


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props
    meta = create_meta()
    module.switch_stored_rig_context(props, meta_obj=meta)

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Body"
    rule.bone_uid = module.ensure_unique_bone_uid(meta, meta.data.bones["Body"])
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    rule.ik = False
    rule.spline_ik = False
    rule.target = False
    rule.tweak = False
    rule.preserve_generated_shapes = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    # Generate RIG is available while the source META is in Pose Mode.
    bpy.ops.object.mode_set(mode="OBJECT")
    module.select_active(bpy.context, meta)
    bpy.ops.object.mode_set(mode="POSE")
    assert module.SHOTRIG_OT_generate.poll(bpy.context)
    rig = generate(module, props)
    assert rig.matrix_world == Matrix.Identity(4)
    assert meta.data.bones["Body"].parent is None
    assert meta.data.bones["Body"].use_connect
    deform = rig.data.bones["DEF-Body"]
    assert deform.parent.name == "Root" and not deform.use_connect
    assert deform.head_local == meta.data.bones["Body"].head_local
    assert deform.tail_local == meta.data.bones["Body"].tail_local
    assert not rig.data.bones["DEF-Chest"].use_connect
    assert rig.data.bones["DEF-Chest"].head_local == deform.tail_local
    control = rig.pose.bones["FK-Body"]
    assert not any(control.lock_location)
    control.rotation_mode = "XYZ"
    control.location = (0.25, -0.5, 0.75)
    control.rotation_euler = (0.1, -0.2, 0.3)
    control.scale = (1.1, 0.9, 1.2)
    rig.pose.bones["Root"].location = (.4, .5, .6)
    bpy.context.view_layer.update()
    expected_bases = {bone.name: bone.matrix_basis.copy() for bone in rig.pose.bones}
    assert expected_bases["FK-Body"] != Matrix.Identity(4)
    assert expected_bases["Root"] != Matrix.Identity(4)

    manual_shape = bpy.data.objects.get("WGT-Cube")
    assert manual_shape is not None
    control.custom_shape = manual_shape
    control.custom_shape_translation = (0.1, 0.2, 0.3)
    control.custom_shape_rotation_euler = (0.4, 0.5, 0.6)
    control.custom_shape_scale_xyz = (1.5, 1.25, 0.75)
    control.custom_shape_wire_width = 3.5
    control.custom_shape_transform = rig.pose.bones["FK-Chest"]
    control.use_custom_shape_bone_size = False
    control.use_transform_at_custom_shape = True
    control.use_transform_around_custom_shape = True
    control.color.palette = "THEME05"
    control.bone.display_type = "WIRE"
    control.bone.show_wire = True
    control.bone.hide_select = True
    control.bone.hide = True
    control.bone.color.palette = "THEME03"

    # Both paths must retain the full RIG object transform. In particular,
    # modifier-driven clothes with an unrelated parent must not be left behind
    # by an implicit move of the RIG to the world origin.
    rig.location = (4.0, -2.0, 1.5)
    rig.rotation_euler = Euler((0.1, -0.2, 0.3), "XYZ")
    rig.scale = (1.1, 0.9, 1.2)
    bpy.context.view_layer.update()
    expected_rig_world = rig.matrix_world.copy()

    clothes_parent = bpy.data.objects.new("ClothesParent", None)
    bpy.context.scene.collection.objects.link(clothes_parent)
    clothes_data = bpy.data.meshes.new("Clothes_Data")
    clothes_data.from_pydata(
        [(0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)],
        [],
        [(0, 1, 2)],
    )
    clothes = bpy.data.objects.new("Clothes", clothes_data)
    bpy.context.scene.collection.objects.link(clothes)
    clothes.parent = clothes_parent
    clothes.matrix_world = Matrix.Translation((5.0, -1.0, 2.0))
    clothes_modifier = clothes.modifiers.new("Armature", "ARMATURE")
    clothes_modifier.object = rig
    expected_clothes_world = clothes.matrix_world.copy()

    module.switch_to_object_mode(bpy.context)
    module.select_active(bpy.context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert {bone.name: bone.matrix_basis.copy() for bone in rig.pose.bones} == expected_bases
    rig = generate(module, props)
    assert all(
        abs(a - b) < 0.000001
        for row_a, row_b in zip(rig.matrix_world, expected_rig_world)
        for a, b in zip(row_a, row_b)
    )
    assert all(
        abs(a - b) < 0.000001
        for row_a, row_b in zip(clothes.matrix_world, expected_clothes_world)
        for a, b in zip(row_a, row_b)
    )
    assert clothes.parent == clothes_parent
    assert clothes.modifiers["Armature"].object == rig
    control = rig.pose.bones["FK-Body"]
    assert all(bone.matrix_basis == Matrix.Identity(4) for bone in rig.pose.bones)
    assert control.custom_shape == manual_shape
    assert Vector(control.custom_shape_translation) == Vector((0.1, 0.2, 0.3))
    assert Vector(control.custom_shape_rotation_euler) == Vector((0.4, 0.5, 0.6))
    assert Vector(control.custom_shape_scale_xyz) == Vector((1.5, 1.25, 0.75))
    assert abs(control.custom_shape_wire_width - 3.5) < 0.000001
    assert control.custom_shape_transform == rig.pose.bones["FK-Chest"]
    assert control.use_custom_shape_bone_size is False
    assert control.use_transform_at_custom_shape is True
    assert control.use_transform_around_custom_shape is True
    assert control.color.palette == "THEME05"
    assert control.bone.display_type == "WIRE"
    assert control.bone.show_wire is True
    assert control.bone.hide_select is True
    assert control.bone.hide is True
    assert control.bone.color.palette == "THEME03"
    assert "RIG Shapes kept" in props.status_message

    # A system replacement is a structural change, so the previous pose must
    # not be forced onto a differently constructed set of controls.
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.fk = False
    rule.target = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"CANCELLED"}, props.status_message
    rig = generate(module, props)
    assert all(bone.matrix_basis == Matrix.Identity(4) for bone in rig.pose.bones)

    # Clearing the manual pose must not discard an active Action or its keys.
    root = rig.pose.bones["Root"]
    for frame, x in ((1, 0.15), (9, 0.65)):
        root.location.x = x
        root.keyframe_insert(data_path="location", index=0, frame=frame)
    action = rig.animation_data.action
    rig = generate(module, props)
    assert rig.animation_data.action == action
    for frame, x in ((1, 0.15), (9, 0.65)):
        bpy.context.scene.frame_set(frame)
        assert abs(rig.pose.bones["Root"].location.x - x) < 1e-6

    module.unregister()
    print("REGENERATION_PRESERVATION_TEST_OK")


if __name__ == "__main__":
    main()
