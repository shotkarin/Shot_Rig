"""Native snap writes preserve locked channels and stop on an unreachable axis."""
from pathlib import Path
import sys

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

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
    bone = rig.pose.bones["FK-Bone.001"]
    bone.rotation_mode = "ZYX"
    bone.rotation_euler = (0.0, 0.0, -0.12)
    bone.location = (0.0, 0.18, 0.0)
    bone.scale = (1.0, 1.3, 1.0)
    bone.lock_rotation = (False, True, True)
    bone.lock_location = (False, True, False)
    bone.lock_scale = (False, True, False)
    context.view_layer.update()
    target_basis = Matrix.LocRotScale(
        Vector((0.15, -0.3, 0.1)), Euler((0.4, 0.65, 0.3), "ZYX"), Vector((1, 1, 1)),
    )
    desired = rig.convert_space(pose_bone=bone, matrix=target_basis, from_space="LOCAL", to_space="POSE")
    original_evaluate = addon.evaluated_pose_matrices
    evaluations = 0

    def counting_evaluate(*args):
        nonlocal evaluations
        evaluations += 1
        return original_evaluate(*args)

    addon.evaluated_pose_matrices = counting_evaluate
    rotation_before = tuple(bone.rotation_euler)
    location_before = tuple(bone.location)
    scale_before = tuple(bone.scale)
    addon.snap_fk_chain_to_matrices(context, rig, ["Bone.001"], {"ORG-Bone.001": desired})
    assert bone.rotation_euler.y == 0.0 and bone.rotation_euler.z == rotation_before[2]
    assert bone.location.y == location_before[1] and bone.scale.y == scale_before[1]
    assert abs(bone.rotation_euler.x) > 0.1 and abs(bone.location.x) > 0.1
    assert evaluations < 16, evaluations
    assert tuple(bone.lock_rotation) == (False, True, True)
    addon.evaluated_pose_matrices = original_evaluate

    # The direct IK/SPL transform path honours locks too.
    target = rig.pose.bones["IK-Bone.003_Target"]
    target.rotation_mode = "QUATERNION"
    target.rotation_quaternion = Quaternion((1, 0, 0, 0))
    target.lock_rotations_4d = True
    target.lock_rotation = (False, True, True)
    target.lock_rotation_w = True
    desired = target.matrix @ Euler((0.4, 0.2, 0.3)).to_matrix().to_4x4()
    addon.set_pose_location_rotation(target, desired)
    assert target.rotation_quaternion.w == 1.0
    assert target.rotation_quaternion.y == target.rotation_quaternion.z == 0.0
    assert abs(target.rotation_quaternion.x) > 0.01

    for mode in ("QUATERNION", "AXIS_ANGLE"):
        target.rotation_mode = mode
        target.lock_rotations_4d = False
        target.matrix_basis = Matrix.Identity(4)
        context.view_layer.update()
        wanted = target.matrix @ Euler((0.4, 0.2, 0.3)).to_matrix().to_4x4()
        addon.set_pose_location_rotation(target, wanted)
        context.view_layer.update()
        angles = target.matrix_basis.to_euler("XYZ")
        assert abs(angles.x) > 0.1 and abs(angles.y) < 1e-5 and abs(angles.z) < 1e-5, (mode, angles)

    print("SNAP_TRANSFORM_LOCKS_OK", "evaluations", evaluations)
    addon.unregister()


if __name__ == "__main__":
    main()
