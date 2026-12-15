import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_constraint_preservation_test",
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
    armature = bpy.data.armatures.new("META-Constraints_Data")
    meta = bpy.data.objects.new("META-Constraints", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    root = armature.edit_bones.new("RootControl")
    root.head = (0.0, 0.0, 0.0)
    root.tail = (0.0, 0.0, 1.0)
    child = armature.edit_bones.new("ChildControl")
    child.head = root.tail
    child.tail = (0.2, 0.0, 2.0)
    child.parent = root
    child.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def generate(props):
    result = bpy.ops.shot_rig.generate()
    assert result == {"FINISHED"}, props.status_message
    return props.rig_object


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props
    meta = make_meta()
    module.switch_stored_rig_context(props, meta_obj=meta)
    meta_root = meta.pose.bones["RootControl"]
    meta_root["Rig Option"] = 0.75
    meta_root.id_properties_ui("Rig Option").update(
        description="Animator-facing rig option",
        default=0.75,
        min=0.0,
        max=1.0,
    )
    meta_limit = meta_root.constraints.new("LIMIT_ROTATION")
    meta_limit.name = "META Rotation Limit"
    meta_limit.use_limit_x = True
    meta_limit.min_x = -0.25
    meta_limit.max_x = 0.5
    meta_limit.owner_space = "LOCAL"

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "RootControl"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["RootControl"],
    )
    rule.enabled = True
    rule.deform = True
    rule.tweak = False
    rule.target = False
    rule.fk = True
    rule.ik = False
    rule.spline_ik = False
    rule.preserve_generated_constraints = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = generate(props)
    generated_root = rig.pose.bones["FK-RootControl"]
    assert abs(generated_root["Rig Option"] - 0.75) < 1e-6
    generated_limit = generated_root.constraints.get("META Rotation Limit")
    assert generated_limit is not None
    assert generated_limit.type == "LIMIT_ROTATION"
    assert generated_limit.use_limit_x
    assert abs(generated_limit.min_x + 0.25) < 1e-6
    assert abs(generated_limit.max_x - 0.5) < 1e-6
    assert generated_limit.owner_space == "LOCAL"
    generated_limit.max_x = 0.83
    generated_limit.influence = 0.4
    meta_limit.max_x = 0.23
    child = rig.pose.bones["FK-ChildControl"]
    limit = child.constraints.new("LIMIT_LOCATION")
    limit.name = "Animator Child Limit"
    limit.use_min_x = True
    limit.use_max_x = True
    limit.min_x = -0.375
    limit.max_x = 0.625
    limit.owner_space = "LOCAL"
    copy_rotation = child.constraints.new("COPY_ROTATION")
    copy_rotation.name = "Animator Rotation Reference"
    copy_rotation.target = rig
    copy_rotation.subtarget = "FK-RootControl"
    copy_rotation.influence = 0.35
    copy_rotation.target_space = "LOCAL_OWNER_ORIENT"
    copy_rotation.owner_space = "LOCAL"
    armature = child.constraints.new("ARMATURE")
    armature.name = "Animator Parent Blend"
    armature_target = armature.targets.new()
    armature_target.target = rig
    armature_target.subtarget = "FK-RootControl"
    armature_target.weight = 0.75
    original_count = len(child.constraints)

    rig = generate(props)
    generated_root = rig.pose.bones["FK-RootControl"]
    assert abs(generated_root["Rig Option"] - 0.75) < 1e-6
    generated_limit = generated_root.constraints["META Rotation Limit"]
    assert abs(generated_limit.max_x - 0.83) < 1e-6
    assert abs(generated_limit.influence - 0.4) < 1e-6
    assert len(generated_root.constraints) == 1
    child = rig.pose.bones["FK-ChildControl"]
    restored = child.constraints.get("Animator Child Limit")
    assert restored is not None
    assert restored.type == "LIMIT_LOCATION"
    assert restored.use_min_x and restored.use_max_x
    assert abs(restored.min_x + 0.375) < 1e-6
    assert abs(restored.max_x - 0.625) < 1e-6
    assert restored.owner_space == "LOCAL"
    restored_rotation = child.constraints.get("Animator Rotation Reference")
    assert restored_rotation is not None
    assert restored_rotation.target == rig
    assert restored_rotation.subtarget == "FK-RootControl"
    assert abs(restored_rotation.influence - 0.35) < 1e-6
    assert restored_rotation.target_space == "LOCAL_OWNER_ORIENT"
    assert restored_rotation.owner_space == "LOCAL"
    restored_armature = child.constraints.get("Animator Parent Blend")
    assert restored_armature is not None
    assert len(restored_armature.targets) == 1
    assert restored_armature.targets[0].target == rig
    assert restored_armature.targets[0].subtarget == "FK-RootControl"
    assert abs(restored_armature.targets[0].weight - 0.75) < 1e-6
    assert len(child.constraints) == original_count
    assert "RIG Constraints kept: 4" in props.status_message, props.status_message
    assert props.status_severity == "INFO"

    # Replacing the generated control system makes the old FK control
    # unavailable. Generation must finish and report the skipped constraint.
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.fk = False
    rule.target = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rig = generate(props)
    assert "FK-ChildControl" not in rig.pose.bones
    assert "RIG Constraints unavailable after structural changes: 4" in props.status_message
    assert props.status_severity == "WARNING"

    assert module.status_paragraph_severity("Normal operation", "INFO") == "INFO"
    assert module.status_paragraph_severity("WARNING: review this", "INFO") == "WARNING"
    assert module.status_paragraph_severity("ERROR: failed", "INFO") == "ERROR"

    module.unregister()
    print("CONSTRAINT_PRESERVATION_OK")


if __name__ == "__main__":
    main()
