"""Compatible copied constraints preserve their RIG values and retain one copy."""

import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).parent))
from test_constraint_preservation import load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    addon.activate_object(ctx, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in enumerate(("Helper.001", "Pivot"), start=1):
        bone = meta.data.edit_bones.new(name)
        bone.head, bone.tail = (0, i, 0), (0, i, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("RootControl", "Helper.001", "Pivot"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.keep_rig_overrides = True
        if name == "RootControl":
            rule.ik = True
        elif name == "Helper.001":
            rule.fk = rule.deform = rule.tweak = False
        else:
            rule.target = True

    def rule_for(name):
        return next(rule for rule in props.bone_rules if rule.bone_name == name)

    def generate(fast=False):
        addon.activate_object(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
        return props.rig_object

    source = meta.pose.bones["Helper.001"].constraints.new("COPY_ROTATION")
    source.name = "META reference"
    source.target, source.subtarget = meta, "Pivot"
    source.influence = .25
    source.owner_space = "LOCAL"
    rig = generate()
    owner = "MCH-Helper.001"
    rig_con = rig.pose.bones[owner].constraints[source.name]
    rig_con.influence = .66
    rig_con.target_space = "LOCAL_OWNER_ORIENT"
    solver = next(b for b in rig.pose.bones if b.name.startswith("IK-") and b.constraints.get("IK"))
    solver_name = solver.name
    baseline_iterations = solver.constraints["IK"].iterations
    solver.constraints["IK"].iterations = baseline_iterations + 10
    source.influence = .15
    for fast in (True, False, False):
        assert generate(fast) == rig
        constraints = rig.pose.bones[owner].constraints
        assert len(constraints) == 1 and constraints[0].name == source.name
        con = constraints[0]
        assert abs(con.influence - .66) < 1e-6
        assert con.owner_space == "LOCAL" and con.target_space == "LOCAL_OWNER_ORIENT"
        assert con.target == rig and con.subtarget == "CTRL-Pivot"
    assert rig.pose.bones[solver_name].constraints["IK"].iterations == baseline_iterations

    rule_for("Helper.001").keep_rig_constraints = False
    generate(fast=True)
    assert abs(rig.pose.bones[owner].constraints[source.name].influence - .15) < 1e-6
    rule_for("Helper.001").keep_rig_constraints = True
    rig.pose.bones[owner].constraints[source.name].influence = .79
    meta.pose.bones["Helper.001"].constraints.remove(source)
    replacement = meta.pose.bones["Helper.001"].constraints.new("LIMIT_ROTATION")
    replacement.name = "META reference"
    generate()
    assert [con.type for con in rig.pose.bones[owner].constraints] == ["LIMIT_ROTATION"]
    assert "RIG Constraints unavailable after structural changes: 1." in props.status_message
    signature = json.loads(rig[addon.RIG_META_CONSTRAINT_MAP_KEY])
    assert signature[owner] == [["META reference", "LIMIT_ROTATION"]]

    child_of = meta.pose.bones["Helper.001"].constraints.new("CHILD_OF")
    child_of.target, child_of.subtarget = meta, "Pivot"
    generate()
    saved_matrix = Matrix.Translation((.3, .2, .1))
    rig_child_of = rig.pose.bones[owner].constraints[child_of.name]
    rig_child_of.inverse_matrix = saved_matrix
    ctx.view_layer.update()
    assert rig_child_of.inverse_matrix == saved_matrix, (rig_child_of.inverse_matrix, saved_matrix)
    assert "inverse_matrix" in addon.snapshot_pose_constraint(rig_child_of, rig)["properties"]
    generate()
    rig_child_of = rig.pose.bones[owner].constraints[child_of.name]
    assert rig_child_of.inverse_matrix == saved_matrix, (rig_child_of.inverse_matrix, saved_matrix,
                                                         props.status_message)

    addon.activate_object(ctx, rig)
    bpy.ops.object.mode_set(mode="EDIT")
    missing = rig.data.edit_bones.new("Manual target")
    missing.head, missing.tail = (0, 0, 0), (0, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.pose.bones[owner].constraints[child_of.name].subtarget = "Manual target"
    generate()
    assert "Manual target" not in rig.pose.bones
    assert rig.pose.bones[owner].constraints[child_of.name].subtarget == "CTRL-Pivot"
    assert "RIG Constraints unavailable after structural changes: 1." in props.status_message
    addon.unregister()
    print("KEEP_TRANSFERRED_CONSTRAINTS_OK")


if __name__ == "__main__":
    main()
