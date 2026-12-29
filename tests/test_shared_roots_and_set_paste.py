"""Native META-to-META set transfer and a shared control for independent roots."""
from pathlib import Path
import sys
import bpy
from mathutils import Quaternion

sys.path.insert(0, str(Path(__file__).parent))
from test_conditional_base_parent import add_rule, load_addon, new_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    props = ctx.scene.shot_rig_props
    rules = props.bone_rules

    def paired(name):
        addon.switch_to_object_mode(ctx)
        obj = new_meta(name, roots=3)
        addon.select_active(ctx, obj)
        bpy.ops.object.mode_set(mode="EDIT")
        b = obj.data.edit_bones["Body2"]
        b.head, b.tail = (0, 0, 0), (0, .3, -1)
        bpy.ops.object.mode_set(mode="OBJECT")
        assert bpy.ops.shot_rig.new_rig() == {"FINISHED"}
        return obj

    def folder(name, uid, parent=""):
        item = rules.add()
        addon.mark_rule_owner(item, props.meta_object)
        item.is_collection_block = True
        item.collection_uid = uid
        item.collection_title = name
        item.parent_collection_uid = parent
        return item

    source = paired("Source")
    # Descendant before parent, same name as a bone, and an empty collection.
    f = folder("Body", "inner", "outer")
    f.collection_expanded = False
    f.block_color = "THEME01"
    f.generated_ui_group_name = "Torso"
    folder("Parts", "outer")
    folder("Empty", "empty")
    folder("Off", "off").local_enabled = False
    for name, uid in (("Body2", "inner"), ("Body", "outer"), ("Body3", "off")):
        row = add_rule(addon, props, source, name)
        addon.mark_rule_owner(row, source)
        row.parent_collection_uid = uid
        row.collection_tree_migrated = True
        row.generated_ui_parent_uid = "inner"
    addon.sync_collection_block_groups(rules)
    assert bpy.ops.shot_rig.copy_bone_rule_set() == {"FINISHED"}
    target = paired("Destination")
    folder("Parts", "reused")
    folder("Unrelated", "untouched")
    ids = None
    for _ in range(2):
        assert bpy.ops.shot_rig.paste_bone_rule_set() == {"FINISHED"}
        addon.load_bone_rules_from_meta(props, target)
        folders = {r.collection_title: r for r in rules if r.is_collection_block}
        rows = {r.bone_name: r for r in rules if not r.is_collection_block}
        assert set(folders) == {"Body", "Parts", "Empty", "Unrelated"}
        assert list(rows) == ["Body2", "Body"] and len(rules) == 6
        current = {name: r.collection_uid for name, r in folders.items()}
        assert current["Parts"] == "reused" and current["Body"] != "inner"
        assert not ids or ids == current
        ids = current
        inner = folders["Body"]
        assert inner.parent_collection_uid == "reused" and not inner.collection_expanded
        assert inner.block_color == "THEME01" and inner.generated_ui_group_name == "Torso"
        assert rows["Body2"].parent_collection_uid == ids["Body"]
        assert rows["Body"].generated_ui_parent_uid == ids["Body"]
        assert rows["Body"].parent_collection_uid == "reused"
    stats = addon.preview_generation_statistics(target, rules)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    bones = rig.data.bones
    group = next(r for r in rules if r.is_collection_block and r.collection_title == "Body")
    assert group.generated_ui_collection_color == "THEME01" and group.generated_ui_group_name == "Torso"
    assert stats["tgt"] == sum(b.name.startswith("CTRL-") for b in bones)
    joint = rig.pose.bones["CTRL-Body_Parent"]
    assert joint.parent.name == "Root" and "CTRL-Body2_Parent" not in bones
    for name in ("Body", "Body2"):
        assert not target.data.bones[name].parent
        assert bones["FK-" + name].parent.name == joint.name
        assert bones["DEF-" + name].parent.name == "Root"
    joint.location = (.2, .4, .3)
    joint.rotation_quaternion = Quaternion((1, 0, 0), .25)
    ctx.view_layer.update()
    delta = joint.matrix @ joint.bone.matrix_local.inverted()
    for name in ("Body", "Body2"):
        b = rig.pose.bones["DEF-" + name]
        assert (b.head - joint.head).length < 1e-5
        assert (b.tail - delta @ b.bone.tail_local).length < 1e-5
    before = rig.pose.bones["DEF-Body2"].tail.copy()
    rig.pose.bones["FK-Body"].rotation_quaternion = Quaternion((1, 0, 0), .5)
    ctx.view_layer.update()
    assert (rig.pose.bones["DEF-Body2"].tail - before).length < 1e-5
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, target)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    addon.unregister()
    print("SHARED_ROOTS_AND_SET_PASTE_OK")


if __name__ == "__main__":
    main()
