"""Folding targets identity, not active/moving rows, and cannot paint bools."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import source_tree
import ast
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta
import bpy

addon = load_addon()
meta = make_meta()
props = bpy.context.scene.shot_rig_props
addon.switch_stored_rig_context(props, meta_obj=meta)
for title in ('Top', 'Middle', 'Bottom'):
    rule = props.bone_rules.add()
    rule.is_collection_block = True
    rule.collection_uid = addon.uuid.uuid4().hex
    rule.collection_title = title
props.active_rule_index = 0
uid = props.bone_rules[1].collection_uid
assert bpy.ops.shot_rig.set_collection_expanded(owner_name=meta.name, uid=uid, value=False) == {'FINISHED'}
assert [r.collection_expanded for r in props.bone_rules] == [True, False, True]
assert props.active_rule_index == 0
assert bpy.ops.shot_rig.set_collection_expanded(owner_name=meta.name, uid=uid, value=False) == {'CANCELLED'}
assert [r.collection_expanded for r in props.bone_rules] == [True, False, True]
assert bpy.ops.shot_rig.set_collection_expanded(owner_name='Wrong META', uid=uid, value=True) == {'CANCELLED'}
assert bpy.ops.shot_rig.set_collection_expanded(owner_name=meta.name, uid=uid, value=True) == {'FINISHED'}
tree = source_tree()
ui = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SHOTRIG_UL_bone_rules')
assert not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'prop'
               and any(isinstance(a, ast.Constant) and a.value == 'collection_expanded' for a in n.args)
               for n in ast.walk(ui))
assert 'shot_rig.set_collection_expanded' in ast.unparse(ui)
addon.unregister()
print('FOLD_SINGLE_TARGET_IDEMPOTENT_NO_NATIVE_BOOL_DRAG_PAINT_OK')
