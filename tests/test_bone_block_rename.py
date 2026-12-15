import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_bone_block_rename_test",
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


def new_armature(name):
    armature = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, armature)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props
    meta = new_armature("META-Rename")
    rig = new_armature("RIG-Rename")
    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)

    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    edit_bone = meta.data.edit_bones.new("Original")
    edit_bone.head = (0.0, 0.0, 0.0)
    edit_bone.tail = (0.0, 0.0, 1.0)
    child_bone = meta.data.edit_bones.new("Child")
    child_bone.head = edit_bone.tail
    child_bone.tail = (0.0, 0.0, 2.0)
    child_bone.parent = edit_bone
    edit_bone.select = True
    edit_bone.select_head = True
    edit_bone.select_tail = True
    meta.data.edit_bones.active = edit_bone
    assert "FINISHED" in bpy.ops.shot_rig.add_bone_rule()
    assert len(props.bone_rules) == 1
    rule = props.bone_rules[0]
    original_uid = rule.bone_uid
    assert original_uid

    edit_bone.select = False
    edit_bone.select_head = False
    edit_bone.select_tail = False
    child_bone.select = True
    child_bone.select_head = True
    child_bone.select_tail = True
    meta.data.edit_bones.active = child_bone
    module.shot_rig_name_sync_timer()
    assert rule.bone_name == "Original"
    assert rule.bone_uid == original_uid
    assert props.active_rule_index == -1

    child_bone.select = False
    child_bone.select_head = False
    child_bone.select_tail = False
    edit_bone.select = True
    edit_bone.select_head = True
    edit_bone.select_tail = True
    meta.data.edit_bones.active = edit_bone
    module.shot_rig_name_sync_timer()
    assert props.active_rule_index == 0

    # Older stored blocks may not yet contain a UID. The selected bone and its
    # previous active name must still let the block follow a rename safely.
    rule.bone_uid = ""
    edit_bone.name = "Renamed"
    bpy.context.view_layer.update()
    module.shot_rig_name_sync_timer()
    assert rule.bone_name == "Renamed"
    assert len(props.bone_rules) == 1
    assert rule.bone_name == "Renamed"
    assert rule.bone_uid == original_uid
    assert module.resolve_rule_bone(meta, rule) == edit_bone

    module.save_bone_rules_to_meta(props, meta, force=True)
    props.bone_rules.clear()
    module.load_bone_rules_from_meta(props, meta)
    assert len(props.bone_rules) == 1
    restored = props.bone_rules[0]
    assert restored.bone_name == "Renamed"
    assert restored.bone_uid == original_uid
    assert module.resolve_rule_bone(meta, restored).name == "Renamed"

    # Bulk inherited-name updates must not save/reapply the rig per field.
    restored.rig_chain_name = ''
    writes = []
    original_save = module.save_bone_rules_to_meta
    def record_save(*args, **kwargs):
        writes.append(True)
        return original_save(*args, **kwargs)
    module.save_bone_rules_to_meta = record_save
    module.sync_inherited_rig_chain_names(props.bone_rules)
    assert not writes, 'Intermediate UI callbacks saved the rules'
    assert not module.IS_UPDATING_RULE_DEPENDENCIES
    assert restored.rig_chain_name == (restored.block_label or restored.bone_name)
    # Ordinary user editing still invokes its normal persistence callback.
    restored.switch_parent_ui_name = 'User Parent Title'
    assert writes
    writes.clear()
    module.sync_inherited_rig_chain_names(props.bone_rules)
    assert restored.switch_parent_ui_name == 'User Parent Title'
    assert not writes
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    module.sync_inherited_rig_chain_names(props.bone_rules)
    assert module.IS_UPDATING_RULE_DEPENDENCIES
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    module.save_bone_rules_to_meta = original_save
    module.save_bone_rules_to_meta(props, meta, force=True)
    module.load_bone_rules_from_meta(props, meta)
    assert props.bone_rules[0].switch_parent_ui_name == 'User Parent Title'

    module.unregister()
    print("BONE_BLOCK_RENAME_TEST_OK")


if __name__ == "__main__":
    main()
