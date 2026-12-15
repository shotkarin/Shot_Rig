"""Native coverage of row-specific actions, persisted color, and generated UI."""
from pathlib import Path
import json
import sys
from types import FunctionType
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_generated_system_ui import load_addon, make_meta, RecordingLayout


def main():
    addon = load_addon()
    menus = (
        (bpy.types.UI_MT_list_item_context_menu, addon.draw_native_block_context),
        (bpy.types.UI_MT_button_context_menu, addon.draw_generated_block_context),
    )
    for menu, callback in menus:
        stale = FunctionType(callback.__code__, {"bl_info": {"name": "Shot_Rig"}}, callback.__name__)
        foreign = FunctionType(callback.__code__, {"bl_info": {"name": "Another add-on"}}, callback.__name__)
        menu.prepend(stale)
        menu.prepend(foreign)
        addon.register_block_context_menus()
        addon.register_block_context_menus()
        assert menu.draw._draw_funcs.count(callback) == 1
        assert stale not in menu.draw._draw_funcs
        assert foreign in menu.draw._draw_funcs
        menu.remove(foreign)
    ctx = bpy.context
    meta = make_meta()
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    folder = props.bone_rules.add()
    folder.is_collection_block = True
    folder.collection_uid = "folder"
    folder.collection_title = "Test"
    addon.mark_rule_owner(folder, meta)
    for name in ("Bone.001", "Bone.002", "Bone.003"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.collection_tree_migrated = True
        rule.parent_collection_uid = "folder"
        rule.fk = True
        addon.mark_rule_owner(rule, meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    names = ("Bone.001", "Bone.002", "Bone.003")
    row = next(item for item in props.bone_rules if item.bone_name == names[1])
    uid = row.bone_uid
    props.active_rule_index = 1
    with ctx.temp_override(shot_rig_bone_block_row=row):
        entry = addon.block_context_entry(ctx)
        assert entry[2:] == (2, row)
        layout = RecordingLayout()
        addon.draw_block_menu(layout, ctx, entry)
        assert len(layout.operator_options) == 2

    def act(command, row_uid=uid):
        return bpy.ops.shot_rig.block_menu_action(
            action=command, kind="META", owner_name=meta.name, uid=row_uid)

    assert act("FIRST") == {"FINISHED"}
    assert props.bone_rules[1].bone_name == names[1]
    assert act("LAST") == {"FINISHED"}
    assert props.bone_rules[3].bone_name == names[1]
    assert props.bone_rules[3].parent_collection_uid == "folder"
    assert bpy.ops.shot_rig.move_block_up(index=3) == {"FINISHED"}
    assert props.bone_rules[2].bone_name == names[1]
    assert bpy.ops.shot_rig.move_block_down(index=2) == {"FINISHED"}
    assert act("THEME04") == {"CANCELLED"}
    assert act("THEME01", "folder") == {"FINISHED"}
    assert addon.block_icon(props.bone_rules[3], "BONE_DATA") == {"icon": "BONE_DATA"}
    assert addon.block_icon(props.bone_rules[0], "OUTLINER_COLLECTION")["icon"] == "COLLECTION_COLOR_01"
    legacy = json.loads(meta[addon.RULE_STORAGE_KEY])
    legacy["rules"][3]["block_color"] = "THEME04"
    legacy["rules"][2]["block_color"] = "THEME09"
    bone = meta.data.bones[names[1]]
    bone.color.palette = "THEME04"
    unrelated_palette = meta.data.bones[names[2]].color.palette
    meta[addon.RULE_STORAGE_KEY] = json.dumps(legacy)
    addon.load_bone_rules_from_meta(props, meta)
    assert meta.data.bones[names[1]].color.palette == ("THEME03" if props.bone_rules[3].deform else "THEME07")
    assert meta.data.bones[names[2]].color.palette == unrelated_palette
    assert props.bone_rules[0].block_color == "THEME01"
    assert props.bone_rules[3].block_color == "DEFAULT"

    def check_flat(owner, kind):
        rules = addon.mapping_rules(owner, kind)
        for name in names:
            rule = rules.add()
            rule.uid, rule.owner_bone = name, name
        field = addon.mapping_index_property(kind)
        setattr(owner, field, 0)
        with ctx.temp_override(**{f"shot_rig_{kind.lower()}_block_row": rules[1]}):
            entry = addon.block_context_entry(ctx)
            assert entry[:3] == (kind, owner, 1)
            layout = RecordingLayout()
            addon.draw_block_menu(layout, ctx, entry)
            assert len(layout.operator_options) == 2
        assert bpy.ops.shot_rig.block_menu_action(action="LAST", kind=kind, owner_name=owner.name, uid=names[1]) == {"FINISHED"}
        assert tuple(item.uid for item in rules) == (names[0], names[2], names[1])
        assert getattr(owner, field) == 2
        assert bpy.ops.shot_rig.move_block_up(kind=kind) == {"FINISHED"}
        assert tuple(item.uid for item in rules) == names

    check_flat(meta, "ORIENTATION")
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    runtime = rig[addon.RIG_RUNTIME_RULE_STORAGE_KEY]
    values = json.loads(runtime)["rules"]
    assert [v["block_color"] for v in values if v["is_collection_block"]] == ["THEME01"]
    assert all("block_color" not in v for v in values if not v["is_collection_block"])
    assert act("THEME03") == {"CANCELLED"}  # Active object is RIG; only META can edit color.
    check_flat(rig, "RETARGET")
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert act("THEME14", "folder") == {"FINISHED"}
    assert addon.block_icon(props.bone_rules[0], "OUTLINER_COLLECTION", generated=True)["icon"] == "COLLECTION_COLOR_01"
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert props.rig_object == rig and "Regenerate RIG time:" in props.status_message
    assert addon.block_icon(props.bone_rules[0], "OUTLINER_COLLECTION", generated=True)["icon"] == "COLLECTION_COLOR_08"
    addon.load_bone_rules_from_rig(props, rig, meta)
    assert addon.block_icon(props.bone_rules[0], "OUTLINER_COLLECTION", generated=True)["icon"] == "COLLECTION_COLOR_08"
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert act("DEFAULT", "folder") == {"FINISHED"}
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert addon.block_icon(props.bone_rules[0], "OUTLINER_COLLECTION", generated=True)["icon"] == "OUTLINER_COLLECTION"
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    rules = props.bone_rules
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    inner = rules.add()
    inner.is_collection_block, inner.collection_uid, inner.collection_title = True, "inner", "Inner"
    inner.parent_collection_uid = "folder"
    addon.mark_rule_owner(inner, meta)
    rules[2].parent_collection_uid = "inner"
    outsider = rules.add()
    outsider.is_collection_block, outsider.collection_uid, outsider.collection_title = True, "other", "Other"
    addon.mark_rule_owner(outsider, meta)
    rules.move(len(rules) - 1, 1)
    addon.IS_UPDATING_RULE_DEPENDENCIES = False
    rules[0].local_enabled = False
    parents_before = [(bone.name, bone.parent.name if bone.parent else "") for bone in meta.data.bones]
    assert bpy.ops.shot_rig.collection_block(action="DISSOLVE", index=2) == {"CANCELLED"}
    props.active_rule_index = 0
    assert bpy.ops.shot_rig.sidebar_shortcut(action="DISSOLVE_COLLECTION", scope="MAIN") == {"FINISHED"}
    assert tuple(item.collection_uid or item.bone_name for item in rules) == (names[0], names[1], "inner", "other", names[2])
    assert next(item for item in rules if item.bone_name == names[2]).parent_collection_uid == "inner"
    assert all(not item.enabled for item in rules if item.collection_uid != "other")
    assert parents_before == [(bone.name, bone.parent.name if bone.parent else "") for bone in meta.data.bones]
    addon.load_bone_rules_from_meta(props, meta)
    assert not any(item.collection_uid == "folder" for item in rules)
    for cls in addon.classes:
        assert "REGISTER" not in getattr(cls, "bl_options", ()), cls.__name__
    addon.unregister()
    print("BLOCK_CONTEXT_ACTIONS_AND_COLORS_OK")


if __name__ == "__main__":
    main()
