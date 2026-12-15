"""A disabled META Bone Block is transparent to generation and inheritance."""

import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    context = bpy.context
    data = bpy.data.armatures.new("DisabledBlock")
    meta = bpy.data.objects.new("META-DisabledBlock", data)
    context.collection.objects.link(meta)
    addon.select_active(context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    geometry = {
        "RootBlock": ((0, 0, 0), (0, 0, 1), ""),
        "Middle": ((0, 0, 1), (0.25, 0, 2), "RootBlock"),
        "Leaf": ((0.25, 0, 2), (0.25, 0, 3), "Middle"),
        "Override": ((0.25, 0, 2), (1, 0, 2), "Middle"),
        "Orphan": ((2, 0, 0), (2, 0, 1), ""),
    }
    for name, (head, tail, parent) in geometry.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("RootBlock", "Middle", "Override", "Orphan"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
        rule.local_enabled = name not in {"Middle", "Orphan"}
        rule.target = name in {"Middle", "Override"}
        rule.deform = rule.fk = rule.tweak = name == "RootBlock"
        rule.ik = rule.spline_ik = False
        if name == "RootBlock":
            rule.bbone_segments = 3
            rule.bb_handles = False
    mesh_data = bpy.data.meshes.new("Skin")
    mesh_data.from_pydata([(0, 0, 1.5)], [], [])
    skin = bpy.data.objects.new("Skin", mesh_data)
    context.collection.objects.link(skin)
    skin.modifiers.new("Armature", "ARMATURE").object = meta
    skin.vertex_groups.new(name="Middle").add([0], 0.8, "REPLACE")
    skin.vertex_groups.new(name="Leaf").add([0], 0.2, "REPLACE")

    def generate(fast=False):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        return bpy.ops.shot_rig.generate(reuse_ik_angles=fast)

    def effective_rules():
        return {name: rule.bone_name for name, rule in addon.build_rule_map(meta, props.bone_rules).items()}

    assert effective_rules() == {
        "RootBlock": "RootBlock", "Middle": "RootBlock", "Leaf": "RootBlock", "Override": "Override",
    }
    parent_rule = props.bone_rules[0]
    assert addon.resolve_rule_ik_chain(meta, parent_rule, props.bone_rules)[0] == [
        "RootBlock", "Middle", "Leaf",
    ]
    assert addon.preview_generation_statistics(meta, props.bone_rules)["def"] == 3
    assert generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    structure = addon.generated_rig_structure(rig)
    assert not props.bone_rules[1].local_enabled and props.bone_rules[1].target
    assert "CTRL-Override" in rig.data.bones and "CTRL-Middle" not in rig.data.bones
    assert "ORG-Orphan" not in rig.data.bones
    for bone, weight in (("Middle", 0.8), ("Leaf", 0.2)):
        assert rig.data.bones[f"DEF-{bone}"].bbone_segments == 3
        assert f"FK-{bone}" in rig.data.bones
        assert abs(skin.vertex_groups[f"DEF-{bone}"].weight(0) - weight) < 1e-6

    cache_key = addon.FAST_RIG_CACHE_KEY
    cache = rig[cache_key]
    older = json.loads(cache)
    older["specs"] = [s for s in older["specs"] if s["source_name"] not in {"Middle", "Leaf"}]
    rig[cache_key] = json.dumps(older)
    assert generate(True) == {"CANCELLED"} and "Use Generate RIG" in props.status_message
    rig[cache_key] = cache
    assert generate(True) == {"FINISHED"}, props.status_message

    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    ignored_rule = props.bone_rules[1]
    ignored_rule.local_enabled = True
    assert effective_rules()["Middle"] == effective_rules()["Leaf"] == "Middle"
    ignored_rule.local_enabled = False
    folder = props.bone_rules.add()
    folder.is_collection_block, folder.collection_uid, folder.collection_title = True, "folder", "Folder"
    nested = props.bone_rules.add()
    nested.is_collection_block, nested.collection_uid, nested.collection_title = True, "nested", "Nested"
    nested.parent_collection_uid = folder.collection_uid
    ignored_rule.parent_collection_uid = nested.collection_uid
    folder.local_enabled = False
    assert "Middle" not in effective_rules() and "Leaf" not in effective_rules()
    assert "Override" in effective_rules()
    assert addon.resolve_rule_ik_chain(meta, props.bone_rules[0], props.bone_rules)[0] == ["RootBlock"]
    folder.local_enabled = True
    assert effective_rules()["Leaf"] == "RootBlock"
    props.bone_rules.remove(len(props.bone_rules) - 1)
    props.bone_rules.remove(len(props.bone_rules) - 1)
    props.bone_rules.remove(1)
    assert generate(True) == {"CANCELLED"}, props.status_message
    assert generate() == {"FINISHED"}, props.status_message
    assert structure == addon.generated_rig_structure(rig)
    addon.unregister()
    print("DISABLED_BONE_BLOCK_INHERITANCE_OK")


if __name__ == "__main__":
    main()
