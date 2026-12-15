"""Correctives read the evaluated chain, not its inactive FK controls."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    context = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    corrective = meta.data.edit_bones.new("Corrective")
    corrective.head, corrective.tail = (0.4, 0, 0), (0.4, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("Bone.001", "Corrective"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.fk = True
        rule.ik = name == "Bone.001"
    for owner, name in (("Corrective", "Corrective Transform"), ("Bone.002", "Same Block")):
        con = meta.pose.bones[owner].constraints.new("TRANSFORM")
        con.name = name
        con.target = meta
        con.subtarget = "Bone.001"
        con.owner_space = con.target_space = "LOCAL"
        con.map_from, con.map_to = "ROTATION", "LOCATION"
        con.from_min_x_rot, con.from_max_x_rot = -1.0, 1.0
        con.to_min_x, con.to_max_x = -0.25, 0.25

    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    owner = rig.pose.bones["FK-Corrective"]
    con = owner.constraints["Corrective Transform"]
    assert con.subtarget == "ORG-Bone.001"
    assert con.owner_space == con.target_space == "LOCAL"
    assert rig.pose.bones["FK-Bone.002"].constraints["Same Block"].subtarget == "FK-Bone.001"

    # Simulate the old binding with a still-valid fast refresh signature.
    con.subtarget = "FK-Bone.001"
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    managed = json.loads(rig[addon.RIG_META_CONSTRAINT_MAP_KEY])
    cache["constraints"][owner.name] = addon.fast_constraint_signature(meta, rig, "Corrective", owner.name, managed)
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    signature = addon.generated_rig_structure(rig)
    pointer = con.as_pointer()
    for _ in range(2):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
        assert props.rig_object == rig and addon.generated_rig_structure(rig) == signature
        assert owner.constraints[con.name].as_pointer() == pointer
        assert con.subtarget == "ORG-Bone.001"

    def position():
        return addon.evaluated_pose_matrices(context, rig, (owner.name,))[owner.name].translation

    rule = props.bone_rules[0]
    addon.set_ik_fk_value_unkeyed(context, rig, rule, 0.0)
    before = position()
    rig.pose.bones["FK-Bone.001"].matrix_basis = Matrix.Rotation(0.4, 4, "X")
    assert (position() - before).length > 0.02

    addon.set_ik_fk_value_unkeyed(context, rig, rule, 1.0)
    before = position()
    target = rig.pose.bones["IK-Bone.003_Target"]
    moved = target.matrix.copy()
    moved.translation += Vector((0.0, -0.4, -0.35))
    target.matrix = moved
    assert (position() - before).length > 0.02

    # Do not route an input back through an ORG that already reads its owner.
    con.subtarget = "FK-Bone.001"
    reverse = rig.pose.bones["ORG-Bone.001"].constraints.new("COPY_LOCATION")
    reverse.target, reverse.subtarget = rig, owner.name
    assert not addon.adapt_cross_block_transform_constraints(meta, rig, addon.build_rule_map(meta, props.bone_rules))
    assert con.subtarget == "FK-Bone.001"
    addon.unregister()
    print("CROSS_BLOCK_CORRECTIVE_FK_IK_FAST_REFRESH_AND_CYCLE_GUARD_OK")


if __name__ == "__main__":
    main()
