"""Use a dedicated parent control for a reparented IK solver target."""
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    context = bpy.context
    meta = make_meta()
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk = rule.ik = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    target_name = "IK-Bone.003_Target"
    assert addon.ik_snap_control(rig, rig.pose.bones[target_name]).name == target_name

    def edit_parent(mode, pivot_parent="ORG-Bridge"):
        addon.switch_to_object_mode(context)
        addon.select_active(context, rig)
        bpy.ops.object.mode_set(mode="EDIT")
        bones = rig.data.edit_bones
        if "CTRL-Driver" not in bones:
            for name, parent in (
                ("CTRL-Driver", "Root"),
                ("ORG-Bridge", "Root"),
                ("MCH-Pivot", "ORG-Bridge"),
                ("CTRL-Knob", "ORG-Bridge"),
                ("IK-Aux", "Root"),
                ("IK-Aux_Target", "CTRL-Driver"),
            ):
                bone = bones.new(name)
                bone.head = (0.25, 0.0, 2.85)
                bone.tail = bone.head + Vector((0.0, 0.3, 0.0))
                bone.parent = bones[parent]
                bone.use_deform = False
        bones[target_name].parent = bones[mode]
        bones[target_name].use_connect = False
        bones["MCH-Pivot"].parent = bones[pivot_parent]
        bpy.ops.object.mode_set(mode="POSE")

    edit_parent("CTRL-Driver")
    target = rig.pose.bones[target_name]
    control = rig.pose.bones["CTRL-Driver"]
    assert addon.ik_snap_control(rig, target) == control
    solver_ik = next(c for c in rig.pose.bones["IK-Bone.003"].constraints if c.type == "IK")
    original_pole = solver_ik.pole_subtarget
    solver_ik.pole_subtarget = control.name
    assert addon.ik_snap_control(rig, target) == target
    solver_ik.pole_subtarget = original_pole

    other_solver = rig.pose.bones["IK-Aux"]
    other_ik = other_solver.constraints.new("IK")
    other_ik.target = rig
    other_ik.subtarget = "IK-Aux_Target"
    other_ik.chain_count = 1
    assert addon.ik_snap_control(rig, target) == target
    other_solver.constraints.remove(other_ik)

    edit_parent("MCH-Pivot", pivot_parent="CTRL-Driver")
    rig.pose.bones["MCH-Pivot"].lock_location = (True, True, True)
    assert addon.ik_snap_control(rig, rig.pose.bones[target_name]) == rig.pose.bones["CTRL-Driver"]

    edit_parent("MCH-Pivot")
    target = rig.pose.bones[target_name]
    control = rig.pose.bones["CTRL-Driver"]
    bridge = rig.pose.bones["ORG-Bridge"]
    pivot = rig.pose.bones["MCH-Pivot"]
    roll = rig.pose.bones["CTRL-Knob"]
    pivot.lock_location = pivot.lock_rotation = (True, True, True)
    drive = bridge.constraints.new("COPY_TRANSFORMS")
    drive.target = rig
    drive.subtarget = control.name
    bank = pivot.constraints.new("COPY_ROTATION")
    bank.target = rig
    bank.subtarget = roll.name
    bank.owner_space = bank.target_space = "LOCAL"
    assert addon.ik_snap_control(rig, target) == control
    drive.influence = 0.5
    assert addon.ik_snap_control(rig, target) == target
    drive.influence = 1.0

    rule = props.bone_rules[0]
    addon.set_ik_fk_value_unkeyed(context, rig, rule, 0.0)
    target.location = (0.09, 0.03, -0.07)
    roll.matrix_basis = Matrix.Rotation(0.35, 4, "X")
    control.scale = (1.1, 1.1, 1.1)
    target_basis = target.matrix_basis.copy()
    roll_basis = roll.matrix_basis.copy()
    root_basis = rig.pose.bones["Root"].matrix_basis.copy()
    control_scale = tuple(control.scale)
    desired = addon.evaluated_pose_matrices(context, rig, ("ORG-Bone.003",))["ORG-Bone.003"]
    desired_tail = desired @ Vector((0, rig.data.bones["ORG-Bone.003"].length, 0))

    context.scene.tool_settings.use_keyframe_insert_auto = True
    try:
        assert bpy.ops.shot_rig.snap_chain_system(
            rule_index=0, source_system="FK", target_system="IK",
        ) == {"FINISHED"}, props.status_message
    finally:
        context.scene.tool_settings.use_keyframe_insert_auto = False
    actual = addon.evaluated_pose_matrices(context, rig, (target.name,))[target.name]
    assert (actual.translation - desired_tail).length < 2e-5
    assert target.matrix_basis == target_basis
    assert roll.matrix_basis == roll_basis
    assert rig.pose.bones["Root"].matrix_basis == root_basis
    assert tuple(control.scale) == control_scale

    def action_paths():
        animation = rig.animation_data
        return {curve.data_path for curve in addon.iter_action_fcurves(animation.action, animation.action_slot)}

    assert control.path_from_id("location") in action_paths()
    assert target.path_from_id("location") not in action_paths()
    assert roll.path_from_id("location") not in action_paths()
    assert control in addon.target_system_pose_bones(context, rig, meta, rule, props.bone_rules, "IK")
    assert target not in addon.target_system_pose_bones(context, rig, meta, rule, props.bone_rules, "IK")

    rig.shot_rig_retarget_frame_start = 1
    rig.shot_rig_retarget_frame_end = 2
    rig.shot_rig_retarget_only_selected = True
    rig.shot_rig_retarget_bake_location = True
    for bone in rig.pose.bones:
        bone.select = False
    control.select = True
    assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="IK") == {"FINISHED"}, props.status_message
    assert control.path_from_id("location") in action_paths()
    assert target.path_from_id("location") not in action_paths()
    animation = rig.animation_data
    assert any(
        curve.data_path == control.path_from_id("location")
        and any(key.co.x == 2 for key in curve.keyframe_points)
        for curve in addon.iter_action_fcurves(animation.action, animation.action_slot)
    )

    # If a constraint stops the parent from moving the goal, undo the attempted fit.
    fixed = target.constraints.new("COPY_LOCATION")
    fixed.target = rig
    fixed.subtarget = "Root"
    before = control.matrix_basis.copy()
    assert not addon.align_ik_snap_control(context, rig, target, control, desired)
    assert max(abs(a - b) for row_a, row_b in zip(before, control.matrix_basis)
               for a, b in zip(row_a, row_b)) < 1e-6
    print("IK_PARENT_SNAP_DIRECT_PROXY_ROOT_SHARED_AND_BAKE_OK")
    addon.unregister()


if __name__ == "__main__":
    main()
