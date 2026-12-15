"""Native Blender checks for the 0.52 hierarchy, properties and Undo/Redo."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module, source_tree
import ast
import importlib.util
from types import SimpleNamespace

import bpy


ROOT = Path(__file__).resolve().parents[1]


def main():
    spec = importlib.util.spec_from_file_location("shot_rig_native_052_test", ROOT / "shotrig" / "__init__.py")
    addon = load_source_module(spec)
    assert not addon.MAPPING_COLLECTIONS_ENABLED
    # The folder schema is retained for compatibility; exercise that opt-in
    # branch as well as the default flat behavior below.
    addon.MAPPING_COLLECTIONS_ENABLED = True
    addon.register()
    for timer in (addon.shot_rig_name_sync_timer, addon.shot_rig_context_sync_timer,
                  addon.shot_rig_visibility_timer, addon.shot_rig_rule_storage_timer,
                  addon.shot_rig_post_register_initialize):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)

    def armature(name):
        data = bpy.data.armatures.new(name + "_Data")
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        for index, bone_name in enumerate(("Arm.L", "Arm.R")):
            bone = data.edit_bones.new(bone_name)
            bone.head = (index, 0, 0)
            bone.tail = (index, 0, 1)
        bpy.ops.object.mode_set(mode="OBJECT")
        return obj

    meta = armature("META-Native052")
    rig = armature("RIG-Native052")
    target = armature("TARGET-Native052")
    addon.ensure_rig_pair_identity(meta, rig)
    props = bpy.context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    bpy.context.view_layer.objects.active = meta

    # Both kinds share the organizer implementation but never share folders.
    for kind, owner in (("ORIENTATION", meta), ("RETARGET", rig)):
        result = bpy.ops.shot_rig.mapping_collection(owner_name=owner.name, kind=kind, action="ADD")
        assert result == {"FINISHED"}
        folder_uid = owner.shot_rig_mapping_collections[-1].uid
        rules = addon.mapping_rules(owner, kind)
        rule = rules.add()
        rule.uid = addon.uuid.uuid4().hex
        rule.owner_bone = "Arm.L"
        rule.mapping_collection_uid = folder_uid
        rule.mapping_label = "Display label only"
        assert owner.data.bones.get("Arm.L") is not None
        assert bpy.ops.shot_rig.rename_block(owner_name=owner.name, kind=kind,
            uid=rule.uid, name="Renamed label") == {"FINISHED"}
        assert rules[0].mapping_label == "Renamed label"
        assert owner.data.bones.get("Arm.L") is not None
        assert bpy.ops.shot_rig.rename_block(owner_name=owner.name, kind=kind,
            uid=folder_uid, folder=True, name="Renamed collection") == {"FINISHED"}
        assert owner.shot_rig_mapping_collections[-1].title == "Renamed collection"
        owner.shot_rig_mapping_collections[-1].enabled = False
        assert not rules[0].enabled
        assert rules[0].mapping_local_enabled
        owner.shot_rig_mapping_collections[-1].enabled = True
        assert rules[0].enabled

    rig.shot_rig_retarget_target = target
    rig.shot_rig_retarget_rules[0].target_bone = "Arm.L"
    constraint_name = addon.retarget_constraint_name(rig.shot_rig_retarget_rules[0].uid)
    assert rig.pose.bones["Arm.L"].constraints.get(constraint_name) is not None
    before_count = len(rig.pose.bones["Arm.L"].constraints)
    rig.shot_rig_mapping_collections[0].enabled = False
    assert rig.pose.bones["Arm.L"].constraints[constraint_name].mute
    assert len(rig.pose.bones["Arm.L"].constraints) == before_count
    rig.shot_rig_mapping_collections[0].enabled = True
    assert not rig.pose.bones["Arm.L"].constraints[constraint_name].mute

    rig.shot_rig_mapping_collections[0].enabled = False
    assert rig.pose.bones["Arm.L"].constraints[constraint_name].mute
    addon.MAPPING_COLLECTIONS_ENABLED = False
    assert rig.shot_rig_retarget_rules[0].enabled
    ui = SimpleNamespace(filter_name="", use_filter_sort_alpha=False, use_filter_invert=False, bitflag_filter_item=1)
    assert addon.filter_mapping_rules(ui, rig, "RETARGET") == ([], [])
    ui.filter_name = "arm.l"
    assert addon.filter_mapping_rules(ui, rig, "RETARGET") == ([1], [])
    rig.shot_rig_retarget_active_index = 0
    rig["shot_rig_mapping_folder_selected_RETARGET"] = True
    selected, is_folder = addon.mapping_selection(rig, "RETARGET")
    assert selected == rig.shot_rig_retarget_rules[0] and not is_folder
    assert bpy.ops.shot_rig.mapping_collection(owner_name=rig.name, kind="RETARGET", action="ADD") == {"CANCELLED"}
    assert addon.shot_rig_post_register_initialize() is None
    assert not rig.pose.bones["Arm.L"].constraints[constraint_name].mute
    assert len(rig.pose.bones["Arm.L"].constraints) == before_count
    del selected
    addon.MAPPING_COLLECTIONS_ENABLED = True

    # Test native Undo/Redo. Keep no RNA item/object references across a step.
    meta_name = meta.name
    before_folders = len(meta.shot_rig_mapping_collections)
    bpy.context.view_layer.objects.active = meta
    bpy.context.preferences.edit.use_global_undo = True
    bpy.ops.ed.undo_push(message="Before mapping folder")
    bpy.ops.shot_rig.mapping_collection(owner_name=meta_name, kind="ORIENTATION", action="ADD")
    bpy.ops.ed.undo_push(message="After mapping folder")
    del meta, rig, target, owner, rule, rules
    for _ in range(3):
        assert bpy.ops.ed.undo() == {"FINISHED"}
        assert addon.IS_UNDOING_SHOT_RIG
        assert len(bpy.data.objects[meta_name].shot_rig_mapping_collections) == before_folders
        addon.shot_rig_resume_after_undo()
        assert bpy.ops.ed.redo() == {"FINISHED"}
        assert addon.IS_UNDOING_SHOT_RIG
        assert len(bpy.data.objects[meta_name].shot_rig_mapping_collections) == before_folders + 1
        addon.shot_rig_resume_after_undo()

    # Check every literal icon used by the add-on against Blender's real RNA.
    icons = bpy.types.UILayout.bl_rna.functions["operator"].parameters["icon"].enum_items.keys()
    tree = source_tree()
    unknown = {keyword.value.value for node in ast.walk(tree) if isinstance(node, ast.Call)
               for keyword in node.keywords if keyword.arg == "icon"
               and isinstance(keyword.value, ast.Constant) and isinstance(keyword.value.value, str)
               and keyword.value.value not in icons}
    assert not unknown, unknown
    addon.unregister()
    print("NATIVE_052_COLLECTIONS_UNDO_REDO_OK")


if __name__ == "__main__":
    main()
