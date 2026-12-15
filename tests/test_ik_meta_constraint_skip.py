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
        "shot_rig_ik_meta_constraint_skip_test",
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
    data = bpy.data.armatures.new("META-IKConstraintSkip_Data")
    meta = bpy.data.objects.new("META-IKConstraintSkip", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")

    root = data.edit_bones.new("Upper")
    root.head = (0.0, 0.0, 0.0)
    root.tail = (0.0, 0.0, 1.0)
    child = data.edit_bones.new("Lower")
    child.head = root.tail
    child.tail = (0.25, 0.0, 2.0)
    child.parent = root
    child.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def main():
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    module.switch_stored_rig_context(props, meta_obj=meta)

    for name in ("Upper", "Lower"):
        constraint = meta.pose.bones[name].constraints.new("LIMIT_ROTATION")
        constraint.name = f"META Limit {name}"
        constraint.use_limit_x = True
        constraint.owner_space = "LOCAL"

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Upper"
    rule.bone_uid = module.ensure_unique_bone_uid(meta, meta.data.bones["Upper"])
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    rule.ik = True
    rule.spline_ik = False
    rule.tweak = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-IKConstraintSkip",
        props.bone_rules,
    )
    for source_name in ("Upper", "Lower"):
        fk_bone = rig.pose.bones[f"FK-{source_name}"]
        assert fk_bone.constraints.get(f"META Limit {source_name}") is not None

    for generated_name in ("IK-Upper", "IK-Lower"):
        pose_bone = rig.pose.bones.get(generated_name)
        assert pose_bone is not None, generated_name
        assert not any(
            constraint.name.startswith("META Limit")
            for constraint in pose_bone.constraints
        ), generated_name

    constraint_map = json.loads(
        rig.get(module.RIG_META_CONSTRAINT_MAP_KEY, "{}")
    )
    assert constraint_map["FK-Upper"] == [["META Limit Upper", "LIMIT_ROTATION"]]
    assert constraint_map["FK-Lower"] == [["META Limit Lower", "LIMIT_ROTATION"]]
    assert "IK-Upper" not in constraint_map
    assert "IK-Lower" not in constraint_map

    # Without FK, an IK block has no valid destination for META constraints:
    # neither its generated IK controls nor its solver-driven ORG chain may
    # receive them.
    rule.fk = False
    rig_ik_only = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-IKConstraintSkip-IKOnly",
        props.bone_rules,
    )
    for source_name in ("Upper", "Lower"):
        org_bone = rig_ik_only.pose.bones[f"ORG-{source_name}"]
        assert org_bone.constraints.get(f"META Limit {source_name}") is None
        ik_bone = rig_ik_only.pose.bones[f"IK-{source_name}"]
        assert not any(
            constraint.name.startswith("META Limit")
            for constraint in ik_bone.constraints
        )
    module.unregister()
    print("IK_META_CONSTRAINT_SKIP_OK")


if __name__ == "__main__":
    main()
