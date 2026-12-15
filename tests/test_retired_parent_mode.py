"""Migrate the removed 0.54.53 Relations mode without repurposing it."""

import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon
from test_three_system_visibility import make_chain


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_chain()
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)

    retired = {"relations": True, "change_parent": True,
               "change_parent_name": "Upper.R", "change_parent_uid": "old"}
    left = {"bone_name": "Upper.L", "deform": True, "fk": True, "ik": True,
            "include_children": True, "children_depth": 0, **retired}
    right = {"bone_name": "Upper.R", "remove_parent": True, **retired}
    payload = json.dumps({"rules": [left, right]})
    assert addon.load_bone_rules_from_payload(props, payload, owner_meta=meta) == 2
    assert not props.bone_rules[0].relations and not props.bone_rules[0].switch_parent
    assert props.bone_rules[1].relations and props.bone_rules[1].remove_parent
    assert "change_parent" not in props.bone_rules[0].bl_rna.properties

    rule = props.bone_rules[0]
    for key, value in retired.items():
        rule[key] = value
    assert not addon.serialize_bone_rule(rule)["relations"]
    assert not addon.serialize_bone_rule_storage(rule)["relations"]
    assert addon.normalize_relations(rule)
    assert not rule.relations and not rule.switch_parent and not rule.get("change_parent")
    addon.apply_bone_rule_values(rule, left, "Upper.L", "Upper.L", meta)
    assert not rule.relations and not rule.switch_parent
    for old_field in ("change_parent", "change_parent_name", "change_parent_uid"):
        assert old_field not in addon.serialize_bone_rule_storage(rule)

    def generate(fast=False):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        return bpy.ops.shot_rig.generate(reuse_ik_angles=fast)

    assert generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    goal = "IK-End_Target.L"
    assert rig.data.bones[goal].parent.name == "Root"
    assert generate(fast=True) == {"FINISHED"}, props.status_message

    # Emulate an existing rig whose old cached settings included Change Parent.
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, rig)
    bpy.ops.object.mode_set(mode="EDIT")
    rig.data.edit_bones[goal].parent = rig.data.edit_bones["FK-Upper.R"]
    bpy.ops.object.mode_set(mode="OBJECT")
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    built_inputs = json.loads(cache["meta"])
    built_inputs.append([["Upper.L", "Upper.R", "old"]])
    cache["meta"] = json.dumps(built_inputs, separators=(",", ":"))
    cache["rig"] = addon.generated_rig_structure(rig)
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    assert generate(fast=True) == {"CANCELLED"} and "Generate RIG" in props.status_message
    assert rig.data.bones[goal].parent.name == "FK-Upper.R"
    assert generate() == {"FINISHED"}, props.status_message
    assert rig.data.bones[goal].parent.name == "Root"
    addon.unregister()
    print("RETIRED_PARENT_MODE_OK")


if __name__ == "__main__":
    main()
