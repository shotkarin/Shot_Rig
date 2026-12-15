"""Viewport fallback and explicitly pinned folders in META Edit/Pose."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import bpy

def main():
    spec = importlib.util.spec_from_file_location('shot_rig_folder_selection_test',
        Path(__file__).resolve().parents[1] / 'shotrig' / '__init__.py')
    addon = load_source_module(spec)
    addon.register()
    for timer in (addon.shot_rig_name_sync_timer, addon.shot_rig_context_sync_timer,
                  addon.shot_rig_visibility_timer, addon.shot_rig_rule_storage_timer,
                  addon.shot_rig_post_register_initialize):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    data = bpy.data.armatures.new('Selection_Data')
    meta = bpy.data.objects.new('META-Selection', data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.ops.object.select_all(action='DESELECT')
    meta.select_set(True)
    bpy.context.view_layer.objects.active = meta
    bpy.ops.object.mode_set(mode='EDIT')
    for x, name in enumerate(('Arm.L', 'Arm.R', 'NewEdit', 'NewPose', 'Other')):
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = (x, 0, 0), (x, 0, 1)
    bpy.ops.object.mode_set(mode='OBJECT')
    rig = bpy.data.objects.new('RIG-Selection', data.copy())
    bpy.context.scene.collection.objects.link(rig)
    addon.ensure_rig_pair_identity(meta, rig)
    props = bpy.context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        folder = props.bone_rules.add()
        folder.is_collection_block = True
        folder.collection_uid = 'root'
        folder.collection_title = 'Arms'
        folder = props.bone_rules.add()
        folder.is_collection_block = True
        folder.collection_uid = 'nested'
        folder.parent_collection_uid = 'root'
        folder.collection_title = 'Controls'
        for name in ('Arm.L', 'Arm.R'):
            rule = props.bone_rules.add()
            addon.mark_rule_owner(rule, meta)
            rule.bone_name = name
            rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
            rule.collection_tree_migrated = True
            rule.parent_collection_uid = 'nested' if name == 'Arm.L' else ''
        del folder, rule
    finally:
        addon.IS_UPDATING_RULE_DEPENDENCIES = False
    addon.save_bone_rules_to_meta(props, meta, force=True)

    def select(name):
        if meta.mode == 'EDIT':
            for bone in data.edit_bones:
                bone.select = bone.select_head = bone.select_tail = bone.name == name
            data.edit_bones.active = data.edit_bones.get(name) if name else None
        else:
            for pose in meta.pose.bones:
                pose.select = pose.name == name
            data.bones.active = data.bones.get(name) if name else None

    def index(name):
        return next(i for i, row in enumerate(props.bone_rules)
                    if not row.is_collection_block and row.bone_name == name)

    for mode, new_name in (('EDIT', 'NewEdit'), ('POSE', 'NewPose')):
        bpy.ops.object.mode_set(mode=mode)
        props.active_rule_index = 1
        for name in ('Arm.L', 'Arm.R', new_name, ''):
            select(name)
            assert not addon.sync_active_rule_index(meta, props)
            assert props.active_rule_index == 1, (mode, name)

        # Selecting a real Bone Block re-enables the original two-way sync.
        props.active_rule_index = index('Arm.L')
        bones = data.edit_bones if mode == 'EDIT' else data.bones
        assert bones.active.name == 'Arm.L'
        select('Arm.R')
        assert addon.sync_active_rule_index(meta, props)
        assert props.active_rule_index == index('Arm.R')

        # A block outside collections has no fallback.
        select(new_name)
        assert addon.sync_active_rule_index(meta, props)
        assert props.active_rule_index == -1

        # The fallback selects the immediate parent, without touching the bone.
        props.active_rule_index = index('Arm.L')
        select(new_name)
        assert addon.sync_active_rule_index(meta, props)
        assert props.active_rule_index == 1
        assert props.bone_list_auto_collection
        assert bones.active.name == new_name
        select('Other')
        assert addon.sync_active_rule_index(meta, props)
        assert props.active_rule_index == 1 and bones.active.name == 'Other'
        assert not addon.sync_active_rule_index(meta, props)
        select('Arm.R')
        assert addon.sync_active_rule_index(meta, props)
        assert props.active_rule_index == index('Arm.R')
        assert not props.bone_list_auto_collection

        props.active_rule_index = index('Arm.L')
        select('Other')
        assert addon.sync_active_rule_index(meta, props)
        assert addon.clear_bone_block_list_selection(bpy.context, force=True)
        assert props.active_rule_index == -1 and not props.bone_list_auto_collection
        assert not addon.sync_active_rule_index(meta, props)

        # Clicking Add immediately, before a timer ticks, uses the same folder.
        props.active_rule_index = index('Arm.L')
        select(new_name)
        if mode == 'EDIT':
            assert bpy.ops.shot_rig.add_bone_rule(from_clipboard=True) == {'CANCELLED'}
            assert not any(row.bone_name == new_name for row in props.bone_rules)
            assert bpy.ops.shot_rig.copy_bone_rule(index=1) == {'FINISHED'}
            assert bpy.ops.shot_rig.add_bone_rule(from_clipboard=True) == {'CANCELLED'}
            assert not any(row.bone_name == new_name for row in props.bone_rules)
            assert bpy.ops.shot_rig.add_bone_rule() == {'FINISHED'}
        else:
            source_index = index('Arm.L')
            source = props.bone_rules[source_index]
            source.fk_shape_uniform_scale = .73
            source.block_label = 'Source.L'
            source.rig_chain_name = 'Source.L'
            assert bpy.ops.shot_rig.copy_bone_rule(index=source_index) == {'FINISHED'}
            source.fk_shape_uniform_scale = .19
            del source
            assert bpy.ops.shot_rig.sidebar_shortcut(action='ADD_COPIED', scope='RETARGET') != {'FINISHED'}
            assert not any(row.bone_name == new_name for row in props.bone_rules)
            assert bpy.ops.shot_rig.sidebar_shortcut(action='ADD_COPIED', scope='MAIN') == {'FINISHED'}
            assert bpy.ops.shot_rig.sidebar_shortcut(action='ADD_COPIED', scope='MAIN') == {'CANCELLED'}
            assert sum(row.bone_name == new_name for row in props.bone_rules) == 1
            assert abs(props.bone_rules[index('Arm.L')].fk_shape_uniform_scale - .19) < 1e-6
        row = props.bone_rules[index(new_name)]
        assert row.parent_collection_uid == 'nested'
        assert row.collection_tree_migrated
        assert (row.collection_group, row.subcollection_group) == ('Arms', 'Controls')
        if mode == 'POSE':
            assert abs(row.fk_shape_uniform_scale - .73) < 1e-6
            assert row.block_label == '' and row.rig_chain_name == new_name
            assert row.bone_uid == data.bones[new_name][addon.BONE_UID_KEY]
        del row
    bpy.ops.object.mode_set(mode='OBJECT')

    # Creation plus applying the settings is a single undoable operation.
    props.active_rule_index = 1
    select('Other')
    bpy.context.preferences.edit.use_global_undo = True
    bpy.ops.ed.undo_push(message='Before adding from clipboard')
    assert bpy.ops.shot_rig.sidebar_shortcut(action='ADD_COPIED', scope='MAIN') == {'FINISHED'}
    bpy.ops.ed.undo_push(message='After adding from clipboard')
    assert bpy.ops.ed.undo() == {'FINISHED'}
    addon.shot_rig_resume_after_undo()
    assert not any(row.bone_name == 'Other' for row in bpy.context.scene.shot_rig_props.bone_rules)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    addon.shot_rig_resume_after_undo()
    restored = next(row for row in bpy.context.scene.shot_rig_props.bone_rules if row.bone_name == 'Other')
    assert restored.parent_collection_uid == 'nested'
    assert abs(restored.fk_shape_uniform_scale - .73) < 1e-6

    addon.unregister()
    print('COLLECTION_SELECTION_AND_ADD_EDIT_POSE_OK')

if __name__ == '__main__':
    main()
