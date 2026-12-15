"""Deep generated UI, UI-only reparenting, shortcut routing and persistence."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta, RecordingLayout
from types import SimpleNamespace
import bpy

addon = load_addon()
meta = make_meta()
props = bpy.context.scene.shot_rig_props
addon.switch_stored_rig_context(props, meta_obj=meta)
rig = bpy.data.objects.new('RIG-UIHierarchy', meta.data.copy())
bpy.context.scene.collection.objects.link(rig)
addon.ensure_rig_pair_identity(meta, rig)
addon.IS_SWITCHING_RIG_CONTEXT = True
props.rig_object = rig
addon.IS_SWITCHING_RIG_CONTEXT = False
addon.IS_UPDATING_RULE_DEPENDENCIES = True
folders = []
parent = ''
for title in ('Arms', 'Arm.L', 'Palm.L', 'Fingers.L'):
    folder = props.bone_rules.add()
    folder.is_collection_block = True
    folder.collection_uid = addon.uuid.uuid4().hex
    folder.collection_title = title
    folder.parent_collection_uid = parent
    folder.collection_tree_migrated = True
    addon.mark_rule_owner(folder, meta)
    folders.append(folder)
    parent = folder.collection_uid
rule = props.bone_rules.add()
rule.bone_name = 'Bone.001'
rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
rule.fk, rule.ik, rule.target = True, True, False
rule.parent_collection_uid = parent
rule.collection_tree_migrated = True
addon.mark_rule_owner(rule, meta)
# Keep Side meaningful after moving Palm out, so Right has a visible destination.
other = props.bone_rules.add()
other.bone_name = 'Bone.002'
other.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[other.bone_name])
other.fk, other.ik, other.target = True, True, False
other.parent_collection_uid = folders[1].collection_uid
other.collection_tree_migrated = True
addon.mark_rule_owner(other, meta)
empty = props.bone_rules.add()
empty.is_collection_block = True
empty.collection_uid = addon.uuid.uuid4().hex
empty.collection_title = 'Empty Body'
empty.collection_tree_migrated = True
addon.mark_rule_owner(empty, meta)
empty_child = props.bone_rules.add()
empty_child.is_collection_block = True
empty_child.collection_uid = addon.uuid.uuid4().hex
empty_child.parent_collection_uid = empty.collection_uid
empty_child.collection_tree_migrated = True
addon.mark_rule_owner(empty_child, meta)
fk_only = props.bone_rules.add()
fk_only.bone_name = 'Bone.003'
fk_only.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[fk_only.bone_name])
fk_only.fk, fk_only.ik, fk_only.target = True, False, False
fk_only.parent_collection_uid = empty_child.collection_uid
fk_only.collection_tree_migrated = True
addon.mark_rule_owner(fk_only, meta)
addon.IS_UPDATING_RULE_DEPENDENCIES = False
addon.sync_collection_block_groups(props.bone_rules)
addon.save_bone_rules_to_meta(props, meta, force=True)
addon.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
addon.select_active(bpy.context, rig)
bpy.ops.object.mode_set(mode='POSE')
nodes = addon.generated_ui_tree(props.bone_rules)
assert ('GROUP', 6) not in nodes and ('GROUP', 7) not in nodes
assert ('SYSTEM', 8) not in nodes
assert nodes['SYSTEM', 4]['parent'] == ('GROUP', 3)
for i in range(1, 4):
    assert nodes['GROUP', i]['parent'] == ('GROUP', i-1)
assert addon.generated_ui_move_plan(nodes, ('GROUP', 0), 'LEFT') is None
assert addon.generated_ui_move_plan(nodes, ('SYSTEM', 4), 'UP') is None
with bpy.context.temp_override(shot_rig_generated_group_row=props.bone_rules[2]):
    entry = addon.block_context_entry(bpy.context)
    assert entry[:3] == ('GROUP', rig, 2)
    layout = RecordingLayout()
    addon.draw_generated_block_context(SimpleNamespace(layout=layout), bpy.context)
    assert [opts['text'] for op, opts in layout.operator_options] == ['Move to First', 'Move to Last']
assert bpy.ops.shot_rig.block_menu_action(action='LAST', kind='GROUP', owner_name=rig.name,
                                        uid=props.bone_rules[2].collection_uid) == {'FINISHED'}
assert addon.generated_ui_move_plan(addon.generated_ui_tree(props.bone_rules), ('GROUP', 2), 'LAST') is None
assert bpy.ops.shot_rig.block_menu_action(action='FIRST', kind='GROUP', owner_name=rig.name,
                                        uid=props.bone_rules[2].collection_uid) == {'FINISHED'}
assert bpy.ops.shot_rig.select_generated_ui_block(rule_index=2, block_kind='GROUP') == {'FINISHED'}
meta_parent = props.bone_rules[2].parent_collection_uid
rig_parents = [(b.name, b.parent.name if b.parent else '') for b in rig.data.bones]
assert bpy.ops.shot_rig.move_block_left(kind='GENERATED', block_kind='GROUP', index=2) == {'FINISHED'}
assert addon.generated_ui_tree(props.bone_rules)['GROUP', 2]['parent'] == ('GROUP', 0)
assert props.bone_rules[2].parent_collection_uid == meta_parent
assert bpy.ops.shot_rig.sidebar_shortcut(action='MOVE_RIGHT', scope='MAIN') == {'FINISHED'}
assert addon.generated_ui_tree(props.bone_rules)['GROUP', 2]['parent'] == ('GROUP', 1)
assert bpy.ops.shot_rig.sidebar_shortcut(action='COLLECTION_TOGGLE', scope='MAIN') == {'FINISHED'}
assert props.bone_rules[2].generated_ui_group_hidden
assert bpy.ops.shot_rig.sidebar_shortcut(action='COLLECTION_TOGGLE_ALL', scope='MAIN') == {'FINISHED'}
assert all(props.bone_rules[i].generated_ui_group_hidden for i in range(4))
assert bpy.ops.shot_rig.sidebar_shortcut(action='COLLECTION_TOGGLE_ALL', scope='MAIN') == {'FINISHED'}
assert not any(props.bone_rules[i].generated_ui_group_hidden for i in range(4))
layout = RecordingLayout()
addon.draw_generated_ui_tree(layout, bpy.context, props, rig)
assert sum(call == ('prop', 'generated_ui_group_name') for call in layout.calls) == 4
assert ('operator', 'shot_rig.dissolve') not in layout.calls
assert {name for item_type, name in layout.calls if item_type == 'operator' and name.startswith('shot_rig.move_block_')} == {
    'shot_rig.move_block_left', 'shot_rig.move_block_right', 'shot_rig.move_block_up', 'shot_rig.move_block_down'
}
props.bone_rules[8].custom_properties_ui_available = True
assert ('PROPERTIES', 8) in addon.generated_ui_tree(props.bone_rules)
assert ('GROUP', 6) in addon.generated_ui_tree(props.bone_rules)
assert ('GROUP', 7) in addon.generated_ui_tree(props.bone_rules)
addon.load_bone_rules_from_rig(props, rig, meta)
assert addon.generated_ui_tree(props.bone_rules)['GROUP', 2]['parent'] == ('GROUP', 1)
assert rig_parents == [(b.name, b.parent.name if b.parent else '') for b in rig.data.bones]
assert bpy.ops.shot_rig.select_generated_ui_block(rule_index=2, block_kind='GROUP') == {'FINISHED'}
assert addon.run_dissolve_collection_shortcut(bpy.context, 'MAIN') == {'PASS_THROUGH'}
assert bpy.ops.shot_rig.dissolve(kind='GENERATED', index=2) == {'CANCELLED'}
assert bpy.ops.shot_rig.block_menu_action(action='DISSOLVE', kind='GROUP', owner_name=rig.name,
                                         index=2) == {'CANCELLED'}
assert ('GROUP', 2) in addon.generated_ui_tree(props.bone_rules)
# Simulate the old Dissolve flag and the promoted child's persisted override.
props.bone_rules[2].generated_ui_group_dissolved = True
props.bone_rules[3].generated_ui_group_parent_uid = props.bone_rules[1].collection_uid
props.bone_rules[3].generated_ui_group_order = 2
props.bone_rules[5].generated_ui_parent_uid = props.bone_rules[0].collection_uid
addon.save_generated_ui_layout(bpy.context, props, rig)
addon.load_bone_rules_from_rig(props, rig, meta)
nodes = addon.generated_ui_tree(props.bone_rules)
assert nodes['GROUP', 2]['parent'] == ('GROUP', 1)
assert nodes['GROUP', 3]['parent'] == ('GROUP', 2)
assert not props.bone_rules[2].generated_ui_group_dissolved
assert props.bone_rules[3].generated_ui_group_order == -1
assert nodes['SYSTEM', 5]['parent'] == ('GROUP', 0)
assert props.bone_rules[2].parent_collection_uid == meta_parent
assert rig_parents == [(b.name, b.parent.name if b.parent else '') for b in rig.data.bones]
addon.load_bone_rules_from_meta(props, meta)
assert addon.generated_ui_tree(props.bone_rules)['GROUP', 3]['parent'] == ('GROUP', 2)
addon.unregister()
print('DEEP_GENERATED_UI_FOUR_DIRECTIONS_HOTKEYS_PERSISTENCE_AND_NO_BONE_REPARENT_OK')
