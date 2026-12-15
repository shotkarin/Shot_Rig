"""Exercise real RNA hierarchy edits, mirror paste, rename and Undo/Redo."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


def main():
    path = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"
    spec = importlib.util.spec_from_file_location("shot_rig_bone_collection_native", path)
    addon = load_source_module(spec)
    addon.register()
    for timer in (addon.shot_rig_name_sync_timer, addon.shot_rig_context_sync_timer,
                  addon.shot_rig_visibility_timer, addon.shot_rig_rule_storage_timer,
                  addon.shot_rig_post_register_initialize):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)

    data = bpy.data.armatures.new("META-Hierarchy_Data")
    meta = bpy.data.objects.new("META-Hierarchy", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.ops.object.select_all(action="DESELECT")
    meta.select_set(True)
    bpy.context.view_layer.objects.active = meta
    bpy.ops.object.mode_set(mode="EDIT")
    for x, name in enumerate(("Arm.L", "Arm.R", "Chest")):
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = (x, 0, 0), (x, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig = bpy.data.objects.new("RIG-Hierarchy", data.copy())
    bpy.context.scene.collection.objects.link(rig)
    addon.ensure_rig_pair_identity(meta, rig)
    props = bpy.context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)

    # Return only indices/strings, not RNA wrappers retained across add/remove.
    def folder(title, parent=""):
        item = props.bone_rules.add()
        item.is_collection_block = True
        item.collection_uid = addon.uuid.uuid4().hex
        item.parent_collection_uid = parent
        addon.mark_rule_owner(item, meta)
        item.collection_title = title
        return item.collection_uid

    def folder_index(uid):
        return next(i for i, item in enumerate(props.bone_rules)
                    if item.is_collection_block and item.collection_uid == uid)

    def bone_rule(name):
        return next(item for item in props.bone_rules
                    if not item.is_collection_block and item.bone_name == name)

    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        root = folder("Arms")
        left = folder("Arm.L", root)
        right = folder("Arm.R", root)
        for name, parent in (("Arm.L", left), ("Arm.R", right), ("Chest", right)):
            item = props.bone_rules.add()
            addon.mark_rule_owner(item, meta)
            item.bone_name = name
            item.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
            item.block_label = name
            item.parent_collection_uid = parent
            item.collection_tree_migrated = True
            item.fk = True
        del item
    finally:
        addon.IS_UPDATING_RULE_DEPENDENCIES = False
    addon.sync_collection_block_groups(props.bone_rules)
    addon.save_bone_rules_to_meta(props, meta, force=True)
    initial_count = len(props.bone_rules)

    # Ordinary paste updates parameters, not the selected row's location.
    bone_rule("Arm.L").fk_shape_uniform_scale = .73
    source_index = next(i for i, item in enumerate(props.bone_rules) if item.bone_name == "Arm.L")
    target_index = next(i for i, item in enumerate(props.bone_rules) if item.bone_name == "Chest")
    assert bpy.ops.shot_rig.copy_bone_rule(index=source_index) == {"FINISHED"}
    props.active_rule_index = target_index
    for parent, destination in ((right, None), ("", "__ROOT__")):
        if destination:
            assert bpy.ops.shot_rig.collection_block(action="ASSIGN", destination_uid=destination) == {"FINISHED"}
        position = props.active_rule_index
        bone_rule("Chest").fk_shape_uniform_scale = .2
        assert bpy.ops.shot_rig.paste_copied_bone_rule() == {"FINISHED"}
        assert props.active_rule_index == position
        assert bone_rule("Chest").parent_collection_uid == parent
        assert bone_rule("Chest").block_label == "Chest"
        assert abs(bone_rule("Chest").fk_shape_uniform_scale - .73) < 1e-6
    assert bpy.ops.shot_rig.collection_block(action="ASSIGN", destination_uid=right) == {"FINISHED"}

    # Move a misplaced counterpart out of the copied side; the source
    # contains both bones at copy time, but only the left side is authoritative.
    props.bone_rules[folder_index(right)].parent_collection_uid = left
    bone_rule("Arm.R").parent_collection_uid = left
    for _ in range(3):
        props.active_rule_index = folder_index(left)
        assert bpy.ops.shot_rig.copy_bone_rule(index=props.active_rule_index) == {"FINISHED"}
        props.active_rule_index = folder_index(root)
        assert not bpy.ops.shot_rig.paste_copied_bone_rule.poll()
        props.active_rule_index = folder_index(left)
        assert bpy.ops.shot_rig.paste_copied_bone_rule() == {"FINISHED"}
        assert len(props.bone_rules) == initial_count
        assert bone_rule("Arm.R").parent_collection_uid == right
        assert props.bone_rules[folder_index(right)].parent_collection_uid == root
        assert bone_rule("Arm.L").parent_collection_uid == left
        assert bone_rule("Chest").parent_collection_uid == right

    # Automatic mirror moves an existing block into the mirrored path;
    # an explicitly selected destination at root stays there.
    def bone_index(name):
        return next(i for i, item in enumerate(props.bone_rules)
                    if not item.is_collection_block and item.bone_name == name)

    def row_order():
        return [(item.collection_uid, item.bone_name, item.parent_collection_uid)
                for item in props.bone_rules]

    props.active_rule_index = bone_index("Arm.L")
    assert bpy.ops.shot_rig.copy_bone_rule(index=props.active_rule_index) == {"FINISHED"}
    bone_rule("Arm.R").parent_collection_uid = left
    props.bone_rules[folder_index(right)].parent_collection_uid = left
    bone_rule("Arm.R").fk_shape_uniform_scale = .25
    assert bpy.ops.shot_rig.paste_copied_bone_rule() == {"FINISHED"}
    assert bone_rule("Arm.R").parent_collection_uid == right
    assert props.bone_rules[folder_index(right)].parent_collection_uid == root
    assert props.active_rule_index == bone_index("Arm.R")
    assert abs(bone_rule("Arm.R").fk_shape_uniform_scale - .73) < 1e-6
    assert right not in dict(addon.collection_block_move_destinations(props))
    assert bpy.ops.shot_rig.collection_block(action="ASSIGN", destination_uid="__ROOT__") == {"FINISHED"}
    assert bone_rule("Arm.R").parent_collection_uid == ""
    before = row_order()
    bone_rule("Arm.R").fk_shape_uniform_scale = .3
    assert bpy.ops.shot_rig.paste_copied_bone_rule() == {"FINISHED"}
    assert row_order() == before
    assert props.active_rule_index == bone_index("Arm.R")
    assert bone_rule("Arm.R").collection_group == ""
    assert abs(bone_rule("Arm.R").fk_shape_uniform_scale - .73) < 1e-6
    addon.load_bone_rules_from_meta(props, meta)
    assert row_order() == before
    props.active_rule_index = bone_index("Arm.R")
    assert bpy.ops.shot_rig.collection_block(action="ASSIGN", destination_uid=right) == {"FINISHED"}
    props.active_rule_index = folder_index(root)
    assert not addon.collection_block_move_destinations(props)
    # Pasting the neutral root with both sides already present is a no-op.
    assert bpy.ops.shot_rig.copy_bone_rule(index=props.active_rule_index) == {"FINISHED"}
    assert bpy.ops.shot_rig.paste_copied_bone_rule() == {"CANCELLED"}
    assert len(props.bone_rules) == initial_count
    assert bone_rule("Arm.L").parent_collection_uid == left
    assert bone_rule("Arm.R").parent_collection_uid == right

    # A real paste into the neutral root reuses it and its existing sided branch.
    props.active_rule_index = next(i for i, row in enumerate(props.bone_rules) if row.bone_name == "Arm.R")
    assert bpy.ops.shot_rig.collection_block(action="ASSIGN", destination_uid="__ROOT__") == {"FINISHED"}
    props.bone_rules[folder_index(right)].collection_expanded = False
    props.active_rule_index = folder_index(root)
    assert bpy.ops.shot_rig.copy_bone_rule(index=props.active_rule_index) == {"FINISHED"}
    assert bpy.ops.shot_rig.paste_copied_bone_rule() == {"FINISHED"}
    assert len(props.bone_rules) == initial_count
    assert props.active_rule_index == folder_index(root)
    assert bone_rule("Arm.R").parent_collection_uid == right
    assert not props.bone_rules[folder_index(right)].collection_expanded
    assert not any(row.collection_title == "Arms.001" for row in props.bone_rules if row.is_collection_block)
    for name in ("Bright", "Left hand controls", "Arm.L old"):
        assert addon.mirrored_collection_title(name) == name
    assert addon.mirrored_collection_title("Foot_Left") == "Foot_Right"
    assert addon.mirrored_collection_title("FootLeft") == "FootRight"
    addon.select_active(bpy.context, rig)
    assert not bpy.ops.shot_rig.paste_copied_bone_rule.poll()
    addon.select_active(bpy.context, meta)

    # Disabling a folder keeps the child's individual checkbox intact.
    props.bone_rules[folder_index(root)].local_enabled = False
    assert not bone_rule("Arm.L").enabled
    assert bone_rule("Arm.L").local_enabled
    props.bone_rules[folder_index(root)].local_enabled = True
    assert bone_rule("Arm.L").enabled

    # Inline renaming must carry skin groups and Blender driver/constraint paths.
    mesh_data = bpy.data.meshes.new("Skin_Data")
    mesh_data.from_pydata([(0, 0, 0)], [], [])
    mesh = bpy.data.objects.new("Skin", mesh_data)
    bpy.context.scene.collection.objects.link(mesh)
    mesh.modifiers.new("Armature", "ARMATURE").object = meta
    mesh.vertex_groups.new(name="Arm.L").add([0], 1.0, "REPLACE")
    mesh.shape_key_add(name="Basis")
    key = mesh.shape_key_add(name="Driven")
    variable = key.driver_add("value").driver.variables.new()
    variable.type = "TRANSFORMS"
    variable.targets[0].id = meta
    variable.targets[0].bone_target = "Arm.L"
    constraint = meta.pose.bones["Arm.R"].constraints.new("COPY_ROTATION")
    constraint.target, constraint.subtarget = meta, "Arm.L"
    assert bpy.ops.shot_rig.rename_block(owner_name=meta.name,
        uid=bone_rule("Arm.L").bone_uid, name="Forearm.L") == {"FINISHED"}
    assert meta.data.bones.get("Forearm.L") is not None
    assert meta.data.bones.get("Arm.L") is None
    assert mesh.vertex_groups.get("Forearm.L") is not None
    assert variable.targets[0].bone_target == "Forearm.L"
    assert constraint.subtarget == "Forearm.L"
    assert bpy.ops.shot_rig.rename_block(owner_name=meta.name,
        uid=left, folder=True, name="Forearm Controls.L") == {"FINISHED"}
    assert props.bone_rules[folder_index(left)].collection_title == "Forearm Controls.L"
    bone_rule("Forearm.L").list_block_name = "Arm.R"  # Reject collisions.
    assert meta.data.bones.get("Forearm.L") is not None

    # Delete contents, then restore through native Undo/Redo, resolving fresh RNA.
    bpy.context.preferences.edit.use_global_undo = True
    bpy.ops.ed.undo_push(message="Before deleting hierarchy")
    assert bpy.ops.shot_rig.collection_block(action="DELETE", index=folder_index(root)) == {"FINISHED"}
    assert len(props.bone_rules) == 0
    bpy.ops.ed.undo_push(message="After deleting hierarchy")
    del meta, rig, props, data, mesh, mesh_data, key, variable, constraint, bone
    for _ in range(3):
        assert bpy.ops.ed.undo() == {"FINISHED"}
        addon.shot_rig_resume_after_undo()
        assert len(bpy.context.scene.shot_rig_props.bone_rules) == initial_count
        assert bpy.ops.ed.redo() == {"FINISHED"}
        addon.shot_rig_resume_after_undo()
        assert len(bpy.context.scene.shot_rig_props.bone_rules) == 0
    addon.unregister()
    print("NATIVE_BONE_COLLECTIONS_MIRROR_RENAME_UNDO_OK")


if __name__ == "__main__":
    main()
