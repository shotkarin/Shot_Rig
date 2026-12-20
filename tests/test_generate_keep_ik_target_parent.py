"""Full Generate preserves only safe, requested manual IK target parenting."""

import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in enumerate(("FootRoll", "FootPivot"), start=1):
        bone = meta.data.edit_bones.new(name)
        bone.head, bone.tail = (i, 0, 0), (i, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("Bone.001", "FootRoll", "FootPivot"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        if name == "Bone.001":
            rule.ik = rule.preserve_generated_shapes = True
        elif name == "FootRoll":
            rule.target = rule.preserve_generated_constraints = True
            rule.deform = rule.tweak = False
        else:
            rule.fk = rule.deform = rule.tweak = False

    def rule_for(name):
        return next(rule for rule in props.bone_rules if rule.bone_name == name)

    def generate(fast=False, status="FINISHED"):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {status}, props.status_message
        return props.rig_object

    rig = generate()
    goal = "IK-Bone.003_Target"
    ctrl = "CTRL-FootRoll"
    mch = "MCH-FootPivot"
    baseline = rig.data.bones[goal].matrix_local.copy()
    baseline_def = {bone.name: bone.parent.name if bone.parent else ""
                    for bone in rig.data.bones if bone.use_deform}

    def reparent(parent):
        addon.activate_object(ctx, rig)
        bpy.ops.object.mode_set(mode="EDIT")
        bones = rig.data.edit_bones
        bones[goal].parent = bones[parent]
        bpy.ops.object.mode_set(mode="OBJECT")

    def check(parent):
        assert rig.data.bones[goal].parent.name == parent
        assert max(abs(a - b) for r1, r2 in zip(baseline, rig.data.bones[goal].matrix_local)
                   for a, b in zip(r1, r2)) < 1e-5
        assert {bone.name: bone.parent.name if bone.parent else ""
                for bone in rig.data.bones if bone.use_deform} == baseline_def

    con = rig.pose.bones[ctrl].constraints.new("LIMIT_LOCATION")
    con.name = "User Foot Roll Limit"
    for parent in (ctrl, mch):
        # Simulate each pre-mapping file independently.
        owner = rule_for("Bone.001")
        owner.snap_migrated = owner.snap_mapping = False
        owner.snap_parent = ""
        reparent(parent)
        rig.pose.bones[goal].location.x = .18
        assert generate() == rig
        assert owner.snap_mapping and owner.snap_migrated
        assert owner.snap_parent == parent.split("-", 1)[1]
        check(parent)
        assert abs(rig.pose.bones[goal].location.x) < 1e-6  # Generate still resets pose
        assert rig.pose.bones[ctrl].constraints.get("User Foot Roll Limit")
        ctx.view_layer.update()
        before = rig.pose.bones[goal].head.copy()
        handle = rig.pose.bones[parent]
        handle.location.x = .27
        ctx.view_layer.update()
        assert abs((rig.pose.bones[goal].head - before).length - .27) < 1e-5
        handle.location.x = 0.0
        assert generate(fast=True) == rig
        check(parent)

    owner = rule_for("Bone.001")
    owner.keep_rig_shapes = False
    rig.pose.bones[goal].custom_shape_scale_xyz = (.789,) * 3
    generate()
    check(mch)  # The mapped goal no longer depends on any override switch.
    assert abs(rig.pose.bones[goal].custom_shape_scale_xyz.x - .789) > .001

    owner = rule_for("Bone.001")
    owner.keep_rig_shapes = True
    owner.keep_rig_relations = False
    generate()
    check(mch)
    owner.snap_mapping = False
    rig.pose.bones[goal].custom_shape_scale_xyz = (.789,) * 3
    assert generate(fast=True, status="CANCELLED") == rig
    check(mch)
    generate()
    check("Root")
    assert abs(rig.pose.bones[goal].custom_shape_scale_xyz.x - .789) < 1e-6
    assert rig.pose.bones[ctrl].constraints.get("User Foot Roll Limit")
    rule_for("FootRoll").preserve_generated_constraints = False
    generate()
    assert not rig.pose.bones[ctrl].constraints.get("User Foot Roll Limit")
    generate(fast=True)

    # A parent that depends on the IK goal cannot be restored, even if it is
    # a real CTRL and the owner has Keep enabled.
    con = rig.pose.bones[ctrl].constraints.new("COPY_LOCATION")
    con.target, con.subtarget = rig, goal
    assert addon.restore_manual_ik_goal_parents(ctx, rig, {goal: ctrl}, {goal}) == (0, 1)
    check("Root")
    rig.pose.bones[ctrl].constraints.remove(con)

    # A parent recorded by the old experimental mode isn't a manual edit.
    rule_for("Bone.001").snap_migrated = False
    rule_for("Bone.001").preserve_generated_shapes = True
    reparent(ctrl)
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    built_inputs = json.loads(cache["meta"])
    built_inputs.append([["Bone.001", "FootRoll", "old"]])
    cache["meta"] = json.dumps(built_inputs)
    cache["rig"] = addon.generated_rig_structure(rig)
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    generate()
    check("Root")

    reparent(mch)
    rule_for("Bone.001").snap_migrated = False
    rule_for("FootPivot").enabled = False
    generate()
    check("Root")
    assert "IK target parents not kept" in props.status_message
    addon.unregister()
    print("GENERATE_KEEP_IK_TARGET_PARENT_OK")


if __name__ == "__main__":
    main()
