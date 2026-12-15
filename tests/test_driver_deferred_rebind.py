import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_driver_deferred_test",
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
    armature = bpy.data.armatures.new("META-Deferred_Data")
    meta = bpy.data.objects.new("META-Deferred", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    body = armature.edit_bones.new("Body")
    body.head = (0.0, 0.0, 0.0)
    body.tail = (0.0, 0.0, 1.0)
    eye = armature.edit_bones.new("EyeTarget")
    eye.head = (0.0, 1.0, 1.0)
    eye.tail = (0.0, 1.5, 1.0)
    eye.parent = body
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def make_driven_mesh(meta):
    mesh = bpy.data.meshes.new("DeferredEyelid_Data")
    mesh.from_pydata(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
        [],
        [(0, 1, 2)],
    )
    obj = bpy.data.objects.new("DeferredEyelid", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.shape_key_add(name="Basis")
    driven = obj.shape_key_add(name="Driven")
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = meta
    fcurve = driven.driver_add("value")
    variable = fcurve.driver.variables.new()
    variable.name = "eye_x"
    variable.type = "TRANSFORMS"
    target = variable.targets[0]
    target.id = meta
    target.bone_target = "EyeTarget"
    target.transform_type = "LOC_X"
    target.transform_space = "TRANSFORM_SPACE"
    fcurve.driver.expression = "eye_x"
    return obj, fcurve, target


def add_rule(module, props, meta, bone_name, target=False):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule.enabled = True
    rule.deform = not target
    rule.fk = not target
    rule.ik = False
    rule.spline_ik = False
    rule.target = target
    rule.tweak = False
    return rule


def main():
    module = load_addon()
    meta = make_meta()
    mesh_obj, driver_fcurve, target = make_driven_mesh(meta)
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Deferred",
        props.bone_rules,
    )
    module.rebind_shape_key_drivers(meta, rig)
    assert target.id == meta
    assert target.bone_target == "EyeTarget"
    assert rig["shot_rig_deferred_driver_targets"] == 1

    target.id = rig
    target.bone_target = "EyeTarget"
    module.rebind_shape_key_drivers(meta, rig)
    assert target.id == meta
    assert target.bone_target == "EyeTarget"
    assert rig["shot_rig_deferred_driver_targets"] == 1

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    add_rule(module, props, meta, "Body")
    add_rule(module, props, meta, "EyeTarget", target=True)
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Deferred",
        props.bone_rules,
        existing_rig=rig,
    )
    module.rebind_shape_key_drivers(meta, rig)
    assert target.id == rig
    assert target.bone_target == "CTRL-EyeTarget"
    assert rig["shot_rig_deferred_driver_targets"] == 0

    rig.pose.bones["CTRL-EyeTarget"].location.x = 0.35
    bpy.context.view_layer.update()
    evaluated_mesh = mesh_obj.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    )
    evaluated_value = (
        evaluated_mesh.data.shape_keys.key_blocks["Driven"].value
    )
    assert abs(evaluated_value - 0.35) < 0.0001, evaluated_value

    target.id = None
    target.bone_target = "CTRL-EyeTarget"
    owner_count, driver_count, target_count = module.rebind_shape_key_drivers(
        meta,
        rig,
    )
    assert target.id is None
    assert owner_count == 0, (owner_count, driver_count, target_count)
    assert driver_count == 0, (owner_count, driver_count, target_count)
    assert target_count == 0, (owner_count, driver_count, target_count)
    assert rig[module.RIG_UNRESOLVED_DRIVER_TARGETS_KEY] == 1

    module.unregister()
    print("DRIVER_DEFERRED_REBIND_TEST_OK")


if __name__ == "__main__":
    main()
