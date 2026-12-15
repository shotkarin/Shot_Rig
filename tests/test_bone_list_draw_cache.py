"""Folder folding reuses mirror results; functional edits invalidate safely."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta
import bpy

addon = load_addon()
meta = make_meta()
meta.data.bones['Bone.001'].name = 'Hand.L'
meta.data.bones['Bone.002'].name = 'Hand.R'
props = bpy.context.scene.shot_rig_props
addon.switch_stored_rig_context(props, meta_obj=meta)
addon.IS_UPDATING_RULE_DEPENDENCIES = True
for name in ('Hand.L', 'Hand.R'):
    rule = props.bone_rules.add()
    rule.bone_name = name
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
folder = props.bone_rules.add()
folder.is_collection_block = True
folder.collection_uid = addon.uuid.uuid4().hex
addon.IS_UPDATING_RULE_DEPENDENCIES = False
first = addon.bone_list_draw_cache(meta, props.bone_rules)
assert len(first['settings']) == 2
folder.collection_expanded = False
assert addon.bone_list_draw_cache(meta, props.bone_rules) is first
props.bone_rules[0].fk_shape_color_normal[0] = .17
second = addon.bone_list_draw_cache(meta, props.bone_rules)
assert second is not first
assert addon.SHAPE_ENUM_BATCH_CACHE is None
addon.shot_rig_undo_pre(None)
assert not addon.BONE_LIST_DRAW_CACHE and not addon.META_COLLECTION_SYNC_CACHE
addon.shot_rig_resume_after_undo()
addon.unregister()
print('FOLD_REUSES_CACHE_ARRAY_EDIT_INVALIDATES_AND_UNDO_CLEARS_OK')
