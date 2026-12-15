import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import math

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_meta_pose_driver_test",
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


def make_meta():
    armature = bpy.data.armatures.new("META-Vehicle_Data")
    meta = bpy.data.objects.new("META-Vehicle", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    body = armature.edit_bones.new("Body")
    body.head = (0.0, 0.0, 0.0)
    body.tail = (0.0, 0.0, 1.0)
    wheel = armature.edit_bones.new("Wheel.L")
    wheel.head = (0.5, 0.0, 0.25)
    wheel.tail = (0.75, 0.0, 0.25)
    wheel.parent = body
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_wheel_driver(meta):
    fcurve = meta.driver_add('pose.bones["Wheel.L"].rotation_euler', 1)
    fcurve.driver.type = "SCRIPTED"
    variable = fcurve.driver.variables.new()
    variable.name = "y"
    variable.type = "SINGLE_PROP"
    target = variable.targets[0]
    target.id = meta
    target.data_path = 'pose.bones["Body"].location[1]'
    fcurve.driver.expression = "-y*pi"
    return fcurve


def find_driver(owner, data_path, array_index):
    return next(
        (
            fcurve
            for fcurve in owner.animation_data.drivers
            if fcurve.data_path == data_path
            and fcurve.array_index == array_index
        ),
        None,
    )


def main():
    module = load_addon()
    meta = make_meta()
    meta.pose.bones["Body"]["Hair Visibility"] = True
    source_fcurve = add_wheel_driver(meta)
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Body"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Body"],
    )
    rule.enabled = True
    rule.deform = True
    rule.fk = False
    rule.ik = False
    rule.spline_ik = False
    rule.target = False
    rule.tweak = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Vehicle",
        props.bone_rules,
    )
    keyed_custom = module.keyframe_generated_custom_properties(
        rig,
        meta,
        props.bone_rules,
    )
    assert keyed_custom == 1, keyed_custom
    custom_property_path = 'pose.bones["ORG-Body"]["Hair Visibility"]'
    keyed_paths = {
        fcurve.data_path
        for channelbag in module.iter_action_channelbags(
            rig.animation_data.action,
            rig.animation_data.action_slot,
        )
        for fcurve in channelbag.fcurves
    }
    assert custom_property_path in keyed_paths, keyed_paths
    destination_path = 'pose.bones["ORG-Wheel.L"].rotation_euler'
    copied = find_driver(rig, destination_path, 1)
    assert copied is not None
    assert copied.driver.expression == source_fcurve.driver.expression
    target = copied.driver.variables[0].targets[0]
    assert target.id == rig
    assert target.data_path == 'pose.bones["ORG-Body"].location[1]'
    assert rig["shot_rig_copied_meta_pose_drivers"] == 1

    rig.pose.bones["ORG-Body"].location.y = 0.25
    bpy.context.view_layer.update()
    evaluated_rig = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    driven_value = evaluated_rig.pose.bones["ORG-Wheel.L"].rotation_euler.y
    assert abs(driven_value + math.pi * 0.25) < 0.0001, driven_value

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Vehicle",
        props.bone_rules,
        existing_rig=rig,
    )
    copied = find_driver(rig, destination_path, 1)
    matching = [
        fcurve
        for fcurve in rig.animation_data.drivers
        if fcurve.data_path == destination_path and fcurve.array_index == 1
    ]
    assert copied is not None
    assert len(matching) == 1
    target = copied.driver.variables[0].targets[0]
    assert target.id == rig
    assert target.data_path == 'pose.bones["ORG-Body"].location[1]'
    source_matrix = meta.data.bones["Wheel.L"].matrix_local
    destination_matrix = rig.data.bones["ORG-Wheel.L"].matrix_local
    assert all(
        abs(source_matrix[row][column] - destination_matrix[row][column])
        < 0.000001
        for row in range(4)
        for column in range(4)
    )

    assert meta.driver_remove(
        'pose.bones["Wheel.L"].rotation_euler',
        1,
    )
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Vehicle",
        props.bone_rules,
        existing_rig=rig,
    )
    assert find_driver(rig, destination_path, 1) is None
    assert rig["shot_rig_copied_meta_pose_drivers"] == 0

    module.unregister()
    print("META_POSE_DRIVER_COPY_TEST_OK")


if __name__ == "__main__":
    main()
