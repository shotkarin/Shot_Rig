"""Regression test for FK-only descendants that follow an IK chain.

An FK-only block may begin directly after an FK/IK block.  In IK mode the
first FK-only bone is represented by the previous chain's IK target and the
remaining bones receive IK-* follower controls.  META constraints must be
copied to those follower controls, while actual IK solver bones stay clean.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module

import importlib.util
import json

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_ik_fk_only_follow_constraints_test",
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
    data = bpy.data.armatures.new("META-IKFollowConstraints_Data")
    meta = bpy.data.objects.new("META-IKFollowConstraints", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")

    parent = None
    for index, name in enumerate(("Upper", "Lower", "Toe.001", "Toe.002")):
        bone = data.edit_bones.new(name)
        bone.head = (0.0, 0.0, float(index))
        bone.tail = (0.1, 0.0, float(index + 1))
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_rule(module, props, meta, bone_name, *, ik):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    rule.ik = ik
    rule.spline_ik = False
    rule.tweak = False
    return rule


def assert_constraint(pose_bone, name):
    assert pose_bone is not None
    constraint = pose_bone.constraints.get(name)
    assert constraint is not None, pose_bone.name
    assert constraint.type == "LIMIT_ROTATION"


def main():
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    module.switch_stored_rig_context(props, meta_obj=meta)

    for source_name in ("Toe.001", "Toe.002"):
        constraint = meta.pose.bones[source_name].constraints.new("LIMIT_ROTATION")
        constraint.name = f"META Limit {source_name}"
        constraint.use_limit_x = True
        constraint.owner_space = "LOCAL"

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    add_rule(module, props, meta, "Upper", ik=True)
    add_rule(module, props, meta, "Toe.001", ik=False)
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-IKFollowConstraints",
        props.bone_rules,
    )
    normal_specs = [
        spec
        for spec in module.collect_meta_bones(bpy.context, meta, props.bone_rules)
        if not spec["is_target"] and not spec.get("use_mch_only")
    ]
    ends = module.ik_chain_end_specs(normal_specs)
    follows = module.ik_follow_specs(
        normal_specs,
        ends,
        module.ik_successor_specs(normal_specs, ends),
    )
    lower_end = ends["Upper"]
    first_source = follows["Toe.001"][2]
    assert first_source == "Toe.001"

    # The first follower is the previous chain's target; subsequent followers
    # get their own IK-* control.  Both receive their corresponding META limit.
    assert_constraint(
        rig.pose.bones[module.ik_target_bone_name(lower_end["name"])],
        "META Limit Toe.001",
    )
    assert_constraint(
        rig.pose.bones["IK-Toe.002"],
        "META Limit Toe.002",
    )
    assert_constraint(rig.pose.bones["FK-Toe.001"], "META Limit Toe.001")
    assert_constraint(rig.pose.bones["FK-Toe.002"], "META Limit Toe.002")

    # The actual inverse chain is still exclusively driven by its solver.
    for generated_name in ("IK-Upper", "IK-Lower"):
        pose_bone = rig.pose.bones[generated_name]
        assert not any(
            constraint.name.startswith("META Limit")
            for constraint in pose_bone.constraints
        ), generated_name

    constraint_map = json.loads(
        rig.get(module.RIG_META_CONSTRAINT_MAP_KEY, "{}")
    )
    assert "META Limit Toe.001" in {
        item[0]
        for item in constraint_map[
            module.ik_target_bone_name(lower_end["name"])
        ]
    }
    assert "META Limit Toe.002" in {
        item[0] for item in constraint_map["IK-Toe.002"]
    }
    assert "IK-Lower" not in constraint_map

    module.unregister()
    print("IK_FK_ONLY_FOLLOW_CONSTRAINTS_OK")


if __name__ == "__main__":
    main()
