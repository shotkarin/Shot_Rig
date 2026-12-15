"""Only recompute changed rows; the full serializer must still agree."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta

addon = load_addon()
props = bpy.context.scene.shot_rig_props
meta = make_meta()
addon.switch_stored_rig_context(props, meta_obj=meta)
rules = props.bone_rules
for name in ("Bone.001", "Bone.002"):
    rule = rules.add()
    rule.bone_name = name
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
folder = rules.add()
folder.is_collection_block = True
folder.collection_uid = addon.uuid.uuid4().hex
folder.collection_title = "Test"
addon.save_bone_rules_to_meta(props, meta, force=True)
calls = []
original = addon.serialize_bone_rule_storage


def tracked(rule):
    calls.append(rule.bone_name)
    return original(rule)


def check(changes):
    calls.clear()
    addon.serialize_bone_rule_storage = tracked
    try:
        addon.save_bone_rules_to_meta(props, meta)
    finally:
        addon.serialize_bone_rule_storage = original
    assert len(calls) == changes, calls
    assert addon.bone_rule_storage_json(rules, meta) == meta[addon.RULE_STORAGE_KEY]


check(0)
folder.collection_expanded = not folder.collection_expanded
check(1)
check(0)
# Raw RNA updates bypass the usual panel dispatch.
rules[0]["fk_shape_uniform_scale"] = .57
check(1)
rules.move(0, 1)
check(2)
addon.shot_rig_undo_pre(None)
assert not addon.RULE_STORAGE_INPUTS
addon.shot_rig_resume_after_undo()
check(len(rules))
addon.bone_list_draw_cache(meta, rules)
assert addon.BONE_LIST_DRAW_CACHE
addon.unregister()
assert not addon.BONE_LIST_DRAW_CACHE and not addon.RULE_STORAGE_INPUTS
print("RULE_STORAGE_INCREMENTAL_EQUALS_FULL_AND_UNDO_OK")
