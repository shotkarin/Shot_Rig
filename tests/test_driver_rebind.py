import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_driver_rebind_test",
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
    armature = bpy.data.armatures.new("META-Driver_Data")
    meta = bpy.data.objects.new("META-Driver", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    root = armature.edit_bones.new("Head")
    root.head = (0.0, 0.0, 0.0)
    root.tail = (0.0, 0.0, 1.0)
    master = armature.edit_bones.new("EyeMaster")
    master.head = (0.0, 1.0, 1.0)
    master.tail = (0.0, 1.5, 1.0)
    master.parent = root
    target = armature.edit_bones.new("EyeTarget")
    target.head = (0.25, 1.5, 1.0)
    target.tail = (0.25, 2.0, 1.0)
    target.parent = master
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_shape_key_driver(meta):
    mesh = bpy.data.meshes.new("EyelidMesh_Data")
    mesh.from_pydata(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
        [],
        [(0, 1, 2)],
    )
    obj = bpy.data.objects.new("EyelidMesh", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.shape_key_add(name="Basis")
    driven = obj.shape_key_add(name="Driven")
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = meta
    fcurve = driven.driver_add("value")
    driver = fcurve.driver
    driver.type = "SCRIPTED"
    variable = driver.variables.new()
    variable.name = "eye_x"
    variable.type = "TRANSFORMS"
    target = variable.targets[0]
    target.id = meta
    target.bone_target = "EyeTarget"
    target.transform_type = "LOC_X"
    target.transform_space = "TRANSFORM_SPACE"
    driver.expression = "eye_x"
    return obj, fcurve


def main():
    module = load_addon()
    meta = make_meta()
    mesh_obj, driver_fcurve = add_shape_key_driver(meta)
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    props.loaded_meta_name = meta.name
    module.LOADED_META_OBJECTS[props.id_data.as_pointer()] = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    master_rule = props.bone_rules.add()
    master_rule.bone_name = "EyeMaster"
    master_rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["EyeMaster"],
    )
    master_rule.enabled = True
    master_rule.deform = False
    master_rule.fk = False
    master_rule.ik = False
    master_rule.spline_ik = False
    master_rule.target = True
    master_rule.switch_parent = True
    master_rule.block_label = "Eyes"
    rule = props.bone_rules.add()
    rule.bone_name = "EyeTarget"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["EyeTarget"],
    )
    rule.enabled = True
    rule.deform = False
    rule.fk = False
    rule.ik = False
    rule.spline_ik = False
    rule.target = True
    rule.switch_parent = True
    rule.block_label = "Eyes"
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    module.mark_rule_owner(master_rule, meta)
    module.mark_rule_owner(rule, meta)
    module.sync_inherited_rig_chain_names(props.bone_rules)

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Driver",
        props.bone_rules,
    )
    assert "Switch Parent" in rig.pose.bones["CTRL-EyeMaster"].constraints
    assert "Switch Parent" in rig.pose.bones["CTRL-EyeTarget"].constraints
    generated_entries = module.generated_ui_block_entries(
        props.bone_rules,
    )
    assert [
        (kind, item.bone_name)
        for kind, _index, item in generated_entries
        if kind == "PARENT"
    ] == [("PARENT", "EyeMaster"), ("PARENT", "EyeTarget")]

    rig["eyelid_driver"] = 0.0
    rig_driver = rig.driver_add('["eyelid_driver"]')
    rig_variable = rig_driver.driver.variables.new()
    rig_variable.name = "eye_x"
    rig_variable.type = "TRANSFORMS"
    rig_target = rig_variable.targets[0]
    rig_target.id = meta
    rig_target.bone_target = "EyeTarget"
    rig_target.transform_type = "LOC_X"
    rig_target.transform_space = "TRANSFORM_SPACE"
    rig_driver.driver.expression = "1.0 + eye_x"
    owner_count, driver_count, target_count = (
        module.rebind_shape_key_drivers(meta, rig)
    )
    assert owner_count == 2
    assert driver_count == 2
    assert target_count == 2
    target = driver_fcurve.driver.variables[0].targets[0]
    assert target.id == rig
    assert target.bone_target == "CTRL-EyeTarget"
    assert target.transform_space == "TRANSFORM_SPACE"
    assert rig_target.id == rig
    assert rig_target.bone_target == "CTRL-EyeTarget"
    assert rig_target.transform_space == "TRANSFORM_SPACE"
    bone_map = module.build_driver_bone_map(rig)
    assert bone_map["EyeTarget"] == "CTRL-EyeTarget"
    assert (
        module.remap_pose_bone_path(
            'pose.bones["EyeTarget"]["blink"]',
            bone_map,
        )
        == 'pose.bones["CTRL-EyeTarget"]["blink"]'
    )

    rig.pose.bones["CTRL-EyeTarget"].location.x = 0.2
    bpy.context.view_layer.update()
    evaluated_mesh = mesh_obj.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    )
    evaluated_value = (
        evaluated_mesh.data.shape_keys.key_blocks["Driven"].value
    )
    assert abs(evaluated_value - 0.2) < 0.0001, evaluated_value

    rig.data["driver_probe"] = 0.0
    data_driver = rig.data.driver_add('["driver_probe"]')
    data_variable = data_driver.driver.variables.new()
    data_variable.name = "eye_x"
    data_variable.type = "TRANSFORMS"
    data_target = data_variable.targets[0]
    data_target.id = meta
    data_target.bone_target = "EyeTarget"
    data_target.transform_type = "LOC_X"
    data_target.transform_space = "TRANSFORM_SPACE"
    data_driver.driver.expression = "1.0 + eye_x"

    rig.pose.bones["CTRL-EyeTarget"].location.x = 0.0
    original_rig_data = rig.data
    rule.relations = True
    rule.remove_parent = True
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Driver",
        props.bone_rules,
        existing_rig=rig,
    )
    assert rig.data == original_rig_data
    owner_count, driver_count, target_count = (
        module.rebind_shape_key_drivers(meta, rig)
    )
    target = driver_fcurve.driver.variables[0].targets[0]
    assert target.id == rig
    assert target.bone_target == "CTRL-EyeTarget"
    assert data_driver in rig.data.animation_data.drivers[:]
    assert data_target.id == rig
    assert data_target.bone_target == "CTRL-EyeTarget"
    rig.pose.bones["CTRL-EyeTarget"].location.x = 0.3
    bpy.context.view_layer.update()
    evaluated_mesh = mesh_obj.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    )
    evaluated_value = (
        evaluated_mesh.data.shape_keys.key_blocks["Driven"].value
    )
    assert abs(evaluated_value - 0.3) < 0.0001, (
        owner_count,
        driver_count,
        target_count,
        evaluated_value,
    )
    evaluated_rig = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert abs(evaluated_rig.data["driver_probe"] - 1.3) < 0.0001

    rule.target = False
    rule.fk = True
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Driver",
        props.bone_rules,
        existing_rig=rig,
    )
    owner_count, driver_count, target_count = (
        module.rebind_shape_key_drivers(meta, rig)
    )
    target = driver_fcurve.driver.variables[0].targets[0]
    assert target.id == rig
    assert target.bone_target == "FK-EyeTarget"
    assert rig_target.bone_target == "FK-EyeTarget"
    assert data_target.bone_target == "FK-EyeTarget"
    rig.pose.bones["FK-EyeTarget"].location.x = 0.4
    bpy.context.view_layer.update()
    evaluated_mesh = mesh_obj.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    )
    evaluated_value = (
        evaluated_mesh.data.shape_keys.key_blocks["Driven"].value
    )
    assert abs(evaluated_value - 0.4) < 0.0001, (
        owner_count,
        driver_count,
        target_count,
        evaluated_value,
    )
    evaluated_rig = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert abs(evaluated_rig.data["driver_probe"] - 1.4) < 0.0001

    assert (
        module.recover_meta_bone_name(meta, "Tweak-EyeTarget")
        == "EyeTarget"
    )
    rule.fk = False
    rule.tweak = False
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Driver",
        props.bone_rules,
        existing_rig=rig,
    )
    module.rebind_shape_key_drivers(meta, rig)
    target = driver_fcurve.driver.variables[0].targets[0]
    assert target.id == rig
    assert target.bone_target == "MCH-EyeTarget", (
        target.bone_target,
        dict(module.build_driver_bone_map(rig)),
        rig.get(module.RIG_DRIVER_BONE_MAP_KEY, ""),
        rig.get(module.RIG_DRIVER_BONE_ALIAS_MAP_KEY, ""),
    )
    assert rig_target.bone_target == "MCH-EyeTarget"
    assert data_target.bone_target == "MCH-EyeTarget"
    rig.pose.bones["MCH-EyeTarget"].location.x = 0.5
    bpy.context.view_layer.update()
    evaluated_mesh = mesh_obj.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    )
    evaluated_value = (
        evaluated_mesh.data.shape_keys.key_blocks["Driven"].value
    )
    assert abs(evaluated_value - 0.5) < 0.0001, evaluated_value

    module.unregister()
    print("DRIVER_REBIND_TEST_OK")


if __name__ == "__main__":
    main()
