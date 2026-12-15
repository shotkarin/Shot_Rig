import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_snap_subdivide_accuracy_test",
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
    armature = bpy.data.armatures.new("META-Snap_Data")
    meta = bpy.data.objects.new("META-Snap", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    points = (
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 0.0, 1.0), (0.18, 0.0, 2.0)),
        ((0.18, 0.0, 2.0), (0.32, 0.0, 3.0)),
    )
    parent = None
    for name, (head, tail) in zip(("Upper", "Lower", "End"), points):
        bone = armature.edit_bones.new(name)
        bone.head = head
        bone.tail = tail
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def main():
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rule = props.bone_rules.add()
    rule.bone_name = "Upper"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Upper"],
    )
    rule.block_label = "Arm"
    rule.enabled = True
    rule.deform = True
    rule.subdivide = 2
    rule.tweak = True
    rule.fk = True
    rule.ik = True
    rule.spline_ik = True
    rule.spline_control_count = 2

    module.prepare_runtime_rule_chains(meta, props.bone_rules)
    module.save_bone_rules_to_meta(props, meta, force=True)
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Snap",
        props.bone_rules,
    )
    props.meta_object = meta
    props.rig_object = rig
    module.load_bone_rules_from_meta(props, meta)
    rule = props.bone_rules[0]
    module.prepare_runtime_rule_chains(meta, props.bone_rules)
    module.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    module.switch_to_object_mode(bpy.context)
    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    chain = module.rule_ik_chain_names(meta, rule, props.bone_rules)
    assert chain == ["Upper", "Lower", "End"], chain
    del rig[module.RIG_ORG_SEGMENT_MAP_KEY]
    org_names = module.org_segment_names_for_sources(rig, chain)
    assert len(org_names) == 9, org_names
    desired = module.evaluated_pose_matrices(
        bpy.context,
        rig,
        org_names,
    )
    desired_tail = module.org_source_tail_position(
        rig,
        chain[-1],
        desired,
    )
    assert desired_tail is not None

    result = bpy.ops.shot_rig.snap_ik_fk(
        rule_index=0,
        direction="FK_TO_IK",
        source_system="FK",
        target_system="IK",
    )
    assert result == {"FINISHED"}, result
    actual_tail = module.org_source_tail_position(
        rig,
        chain[-1],
        module.evaluated_pose_matrices(
            bpy.context,
            rig,
            org_names,
        ),
    )
    assert actual_tail is not None
    assert (actual_tail - desired_tail).length < 0.001, (
        actual_tail,
        desired_tail,
    )
    location_error, rotation_error, reference_size = module.snap_pose_error(
        bpy.context,
        rig,
        desired,
    )
    assert location_error < 0.001, location_error
    assert rotation_error < 0.01, rotation_error
    assert module.snap_accuracy_percent(
        location_error,
        rotation_error,
        reference_size,
    ) > 99.9
    _cyclic_location, cyclic_rotation = module.pose_matrix_delta(
        module.Matrix.Identity(4),
        module.Matrix.Rotation(module.math.radians(365.0), 4, "Y"),
    )
    assert abs(module.math.degrees(cyclic_rotation) - 5.0) < 1e-3
    assert bpy.context.scene.shot_rig_props.status_severity == "INFO"
    error_message, error_severity = module.snap_result_message(
        "FK",
        "IK",
        "Arm",
        0.11,
        0.0,
        1.0,
    )
    assert error_severity == "ERROR"
    assert "large pose difference" in error_message
    assert "unlock the relevant transform channels" in error_message

    print("Subdivide FK to IK snap and accuracy regression passed")


if __name__ == "__main__":
    main()
