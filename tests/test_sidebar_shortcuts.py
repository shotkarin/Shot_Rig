import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
from types import SimpleNamespace

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_sidebar_shortcuts_test",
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
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def sidebar_override():
    area = next(area for area in bpy.context.screen.areas if area.type == "VIEW_3D")
    region = next(region for region in area.regions if region.type == "UI")
    return bpy.context.temp_override(area=area, region=region)


def main():
    module = load_addon()
    assert module.flip_side_name("thumb.01.L") == "thumb.01.R"
    assert module.flip_side_name("Thumb_Finger.L") == "Thumb_Finger.R"
    shortcut_tooltips = {
        module.SHOTRIG_OT_add_bone_rule: "Shortcut: B",
        module.SHOTRIG_OT_copy_bone_rule: "Shortcut: Ctrl+C",
        module.SHOTRIG_OT_paste_copied_bone_rule: "Shortcut: Ctrl+V",
        module.SHOTRIG_OT_remove_bone_rule: "Shortcut: X",
        module.SHOTRIG_OT_switch_object: "Shortcut: S",
        module.SHOTRIG_OT_add_orientation_rule: "Shortcut: B",
        module.SHOTRIG_OT_copy_orientation_rule: "Shortcut: Ctrl+C",
        module.SHOTRIG_OT_paste_orientation_rule: "Shortcut: Ctrl+V",
        module.SHOTRIG_OT_remove_orientation_rule: "Shortcut: X",
        module.SHOTRIG_OT_add_retarget_rule: "Shortcut: B",
        module.SHOTRIG_OT_copy_retarget_rule: "Shortcut: Ctrl+C",
        module.SHOTRIG_OT_paste_retarget_rule: "Shortcut: Ctrl+V",
        module.SHOTRIG_OT_remove_retarget_rule: "Shortcut: X",
        module.SHOTRIG_OT_switch_retarget_rig: "Shortcut: S",
    }
    for operator, shortcut in shortcut_tooltips.items():
        assert shortcut in operator.bl_description, (
            operator.__name__,
            operator.bl_description,
        )
    assert "Shortcut: Ctrl+B" in module.SHOTRIG_OT_add_bone_rule.bl_description
    buttons = {button.bl_idname: button for button in module.NAMED_BLOCK_BUTTONS}
    for verb, label, shortcut in (
        ("add_collection_block", "Add Collection Block", "C"),
        ("remove_block", "Remove", "X"),
        ("dissolve", "Dissolve", "Ctrl+X"),
        ("move_block_up", "Move Up", "Ctrl+Up Arrow"),
        ("move_block_down", "Move Down", "Ctrl+Down Arrow"),
        ("move_block_left", "Move Out of Collection", "Ctrl+Left Arrow"),
        ("move_block_right", "Move Into Collection", "Ctrl+Right Arrow"),
    ):
        button = buttons[f"shot_rig.{verb}"]
        assert button.bl_label == label
        tip = button.description(bpy.context, SimpleNamespace(kind="META"))
        assert tip.endswith(f"\nShortcut: {shortcut}"), tip
    assert module.COLLECTION_DISSOLVE_ICON in bpy.types.UILayout.bl_rna.functions["operator"].parameters["icon"].enum_items
    assert "Shortcut:" not in module.SHOTRIG_OT_copy_bone_rule_set.bl_description
    assert "Shortcut:" not in module.SHOTRIG_OT_paste_bone_rule_set.bl_description
    assert module.sidebar_hotkey_action_from_event(
        SimpleNamespace(
            type="V",
            value="PRESS",
            ctrl=True,
            alt=False,
            shift=False,
        )
    ) == "PASTE_MIRROR"
    area = next(area for area in bpy.context.screen.areas if area.type == "VIEW_3D")
    ui_region = next(region for region in area.regions if region.type == "UI")
    window_region = next(
        region for region in area.regions if region.type == "WINDOW"
    )
    sidebar_event = SimpleNamespace(
        mouse_x=ui_region.x + max(1, ui_region.width // 2),
        mouse_y=ui_region.y + max(1, ui_region.height // 2),
    )
    if ui_region.width > 1:
        with bpy.context.temp_override(area=area, region=window_region):
            assert module.shortcut_is_in_shot_rig_sidebar(
                bpy.context,
                sidebar_event,
            )
    props = bpy.context.scene.shot_rig_props

    def live_rule(name):
        return next(item for item in props.bone_rules if not item.is_collection_block and item.bone_name == name)

    def set_groups(rule, group, subgroup=None):
        """Use the 0.52 hierarchy rather than deprecated editable group fields."""
        bone_name = rule.bone_name
        if subgroup is None:
            subgroup = rule.subcollection_group
        parent = ""
        for title in dict.fromkeys(name for name in (group, subgroup) if name):
            folder = next((item for item in props.bone_rules
                           if item.is_collection_block and item.collection_title == title), None)
            if folder is None:
                folder = props.bone_rules.add()
                folder.is_collection_block = True
                folder.collection_uid = module.uuid.uuid4().hex
                folder.parent_collection_uid = parent
                module.mark_rule_owner(folder, props.meta_object)
                folder.collection_title = title
            else:
                folder.parent_collection_uid = parent
            parent = folder.collection_uid
        rule = live_rule(bone_name)
        rule.parent_collection_uid = parent
        rule.collection_tree_migrated = True
        module.sync_collection_block_groups(props.bone_rules)

    meta = new_armature("META-Shortcuts")
    rig = new_armature("RIG-Shortcuts")
    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)

    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for index, name in enumerate(("Arm.L", "Arm.R", "Spine", "Hand.R")):
        bone = meta.data.edit_bones.new(name)
        bone.head = (index, 0.0, 0.0)
        bone.tail = (index, 0.0, 1.0)
        bone.select = name == "Arm.L"
        bone.select_head = bone.select
        bone.select_tail = bone.select
        if bone.select:
            meta.data.edit_bones.active = bone

    # A new META defaults to Edit Mode when returning from RIG.
    assert "FINISHED" in bpy.ops.shot_rig.switch_object()
    assert bpy.context.object == rig
    assert bpy.context.mode == "POSE"
    assert "FINISHED" in bpy.ops.shot_rig.switch_object()
    assert bpy.context.object == meta
    assert bpy.context.mode == "EDIT_ARMATURE"

    # Once META is used in Pose Mode, both the button operator and the sidebar
    # shortcut must restore that mode. RIG always opens in Pose Mode.
    bpy.ops.object.mode_set(mode="POSE")
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
            action="SWITCH",
            scope="MAIN",
        )
    assert bpy.context.object == rig
    assert bpy.context.mode == "POSE"
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
            action="SWITCH",
            scope="MAIN",
        )
    assert bpy.context.object == meta
    assert bpy.context.mode == "POSE"

    bpy.ops.object.mode_set(mode="OBJECT")
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="ADD")
        source = props.bone_rules[props.active_rule_index]
        live_rule("Arm.L").block_label = "Arm.L"
        set_groups(live_rule("Arm.L"), "Controls.L")
        set_groups(live_rule("Arm.L"), live_rule("Arm.L").collection_group, "Arm_System.L")
        live_rule("Arm.L").fk = True
        live_rule("Arm.L").ik = True
        spacer = props.bone_rules.add()
        module.mark_rule_owner(spacer, meta)
        spacer.bone_name = "Spine"
        spacer.bone_uid = module.ensure_unique_bone_uid(
            meta,
            meta.data.bones["Spine"],
        )
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="COPY")
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="PASTE_MIRROR")

    assert sum(not rule.is_collection_block for rule in props.bone_rules) == 3
    assert [rule.bone_name for rule in props.bone_rules if not rule.is_collection_block] == [
        "Arm.L",
        "Arm.R",
        "Spine",
    ]
    source = next(rule for rule in props.bone_rules if rule.bone_name == "Arm.L")
    mirrored = props.bone_rules[props.active_rule_index]
    assert live_rule("Arm.R").bone_name == "Arm.R"
    assert live_rule("Arm.R").block_label == "Arm.R"
    assert live_rule("Arm.R").collection_group == "Controls.R"
    assert live_rule("Arm.R").subcollection_group == "Arm_System.R"
    assert live_rule("Arm.R").fk and live_rule("Arm.R").ik
    assert module.bone_rule_has_matching_mirror(
        live_rule("Arm.L"),
        meta,
        props.bone_rules,
    )
    assert module.bone_rule_has_matching_mirror(
        live_rule("Arm.R"),
        meta,
        props.bone_rules,
    )
    # Per-row UI layout state is not a rig-generation parameter and must not
    # remove the mirror indicator from otherwise matching Copy/Paste blocks.
    live_rule("Arm.R").generated_ui_order = live_rule("Arm.L").generated_ui_order + 7
    live_rule("Arm.R").custom_properties_ui_order = live_rule("Arm.L").custom_properties_ui_order + 9
    live_rule("Arm.R").shapes_collapsed = not live_rule("Arm.L").shapes_collapsed
    assert module.bone_rule_has_matching_mirror(
        live_rule("Arm.L"),
        meta,
        props.bone_rules,
    )
    assert module.bone_rule_has_matching_mirror(
        live_rule("Arm.R"),
        meta,
        props.bone_rules,
    )

    source_index = next(
        index
        for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Arm.L"
    )
    source = props.bone_rules[source_index]
    target_parent_uid = live_rule("Arm.R").parent_collection_uid
    set_groups(live_rule("Arm.L"), "Updated.L")
    live_rule("Arm.L").fk = False
    live_rule("Arm.L").ik = False
    live_rule("Arm.L").target = True
    props.active_rule_index = source_index
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="COPY")
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
            action="PASTE_MIRROR"
        )
    mirrored = props.bone_rules[props.active_rule_index]
    assert live_rule("Arm.R").bone_name == "Arm.R"
    assert live_rule("Arm.R").collection_group == "Updated.R"
    source = next(rule for rule in props.bone_rules if rule.bone_name == "Arm.L")
    assert live_rule("Arm.R").target
    assert not live_rule("Arm.R").fk and not live_rule("Arm.R").ik
    assert live_rule("Arm.R").target_state_valid == live_rule("Arm.L").target_state_valid
    assert live_rule("Arm.R").target_fk_state == live_rule("Arm.L").target_fk_state
    assert live_rule("Arm.R").target_ik_state == live_rule("Arm.L").target_ik_state
    assert live_rule("Arm.R").parent_collection_uid == target_parent_uid
    assert live_rule("Arm.L").parent_collection_uid != target_parent_uid

    # An explicitly selected destination overrides automatic mirroring. Copying
    # Arm.L and selecting Hand.R must paste into Hand.R rather than selecting or
    # replacing Arm.R.
    source_index = next(
        index
        for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Arm.L"
    )
    source = props.bone_rules[source_index]
    set_groups(live_rule("Arm.L"), "Explicit.L")
    props.active_rule_index = source_index
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="COPY")
    hand_rule = props.bone_rules.add()
    module.mark_rule_owner(hand_rule, meta)
    hand_rule.bone_name = "Hand.R"
    hand_rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Hand.R"],
    )
    hand_rule.block_label = "Hand.R"
    set_groups(hand_rule, "Original Hand")
    hand_index = next(index for index, rule in enumerate(props.bone_rules) if rule.bone_name == "Hand.R")
    props.active_rule_index = hand_index
    arm_right_before = next(
        rule.collection_group
        for rule in props.bone_rules
        if rule.bone_name == "Arm.R"
    )
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
            action="PASTE_MIRROR"
        )
    assert props.active_rule_index == hand_index
    assert props.bone_rules[hand_index].bone_name == "Hand.R"
    assert props.bone_rules[hand_index].block_label == "Hand.R"
    assert props.bone_rules[hand_index].collection_group == "Original Hand"
    assert next(
        rule.collection_group
        for rule in props.bone_rules
        if rule.bone_name == "Arm.R"
    ) == arm_right_before

    # The UI button works directly in Object Mode and refreshes the current
    # source instead of stale clipboard values.
    set_groups(live_rule("Arm.L"), "Button.L")
    props.active_rule_index = source_index
    bpy.ops.object.mode_set(mode="OBJECT")
    assert "FINISHED" in bpy.ops.shot_rig.paste_copied_bone_rule()
    mirrored = next(
        rule for rule in props.bone_rules if rule.bone_name == "Arm.R"
    )
    assert live_rule("Arm.R").collection_group == "Button.R"
    # Selecting the mirrored destination must copy the mirrored display name
    # too, including when its old label is empty (the reported regression).
    live_rule("Arm.L").block_label = "Нога.L"
    live_rule("Arm.R").block_label = ""
    props.active_rule_index = next(
        index for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Arm.R"
    )
    assert "FINISHED" in bpy.ops.shot_rig.paste_copied_bone_rule()
    mirrored = next(
        rule for rule in props.bone_rules if rule.bone_name == "Arm.R"
    )
    assert live_rule("Arm.R").block_label == "Нога.R"
    live_rule("Arm.R").block_label = "Old destination name"
    set_groups(live_rule("Arm.R"), "Destination Controls", "Destination Fingers")
    target_index = next(i for i, item in enumerate(props.bone_rules) if item.bone_name == "Arm.R")
    props.active_rule_index = target_index
    target_parent_uid = live_rule("Arm.R").parent_collection_uid
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="PASTE_MIRROR")
    mirrored = next(
        rule for rule in props.bone_rules if rule.bone_name == "Arm.R"
    )
    assert live_rule("Arm.R").block_label == "Нога.R"
    assert live_rule("Arm.R").parent_collection_uid == target_parent_uid
    assert live_rule("Arm.R").subcollection_group == "Destination Fingers"
    assert props.active_rule_index == target_index
    # Unsided sources copy settings into the selected target block while
    # preserving that target's user-facing Block Name and Collection Block.
    spine_index = next(
        index
        for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Spine"
    )
    spine = props.bone_rules[spine_index]
    live_rule("Spine").block_label = "Center Source"
    set_groups(live_rule("Spine"), "Center Controls")
    live_rule("Spine").target = False
    live_rule("Spine").fk = True
    live_rule("Spine").ik = False
    props.active_rule_index = spine_index
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="COPY")
        assert "CANCELLED" in bpy.ops.shot_rig.sidebar_shortcut(
            action="PASTE_MIRROR"
        )
    assert "both the copied source and target" in props.status_message
    arm_right_index = next(
        index
        for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Arm.R"
    )
    props.active_rule_index = arm_right_index
    destination_group = live_rule("Arm.R").collection_group
    destination_collection = live_rule("Arm.R").parent_collection_uid
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
            action="PASTE_MIRROR"
        )
    generic_target = props.bone_rules[props.active_rule_index]
    assert generic_target.bone_name == "Arm.R"
    assert generic_target.block_label == "Нога.R"
    assert generic_target.collection_group == destination_group
    assert generic_target.parent_collection_uid == destination_collection
    assert generic_target.fk and not generic_target.ik
    assert generic_target.rig_chain_name == "Нога.R"

    props.active_rule_index = next(
        index
        for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Arm.R"
    )

    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="REMOVE")
    assert sum(not rule.is_collection_block for rule in props.bone_rules) == 3
    assert props.bone_rules[0].bone_name == "Arm.L"

    # A shortcut must resolve a newly selected META synchronously instead of
    # waiting for the 0.5 second context timer. A single-block clipboard also
    # has to keep the copied snapshot when the destination belongs to another
    # pair; it must not look for or refresh the source inside that pair.
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    spine_index = next(
        index
        for index, rule in enumerate(props.bone_rules)
        if rule.bone_name == "Spine"
    )
    props.active_rule_index = spine_index
    props.bone_rules[spine_index].collection_group = "Cross Pair Source"
    with sidebar_override():
        assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(action="COPY")

    meta_b = new_armature("META-Shortcut-Target")
    rig_b = new_armature("RIG-Shortcut-Target")
    module.ensure_rig_pair_identity(meta_b, rig_b)
    bpy.context.view_layer.objects.active = meta_b
    bpy.ops.object.mode_set(mode="EDIT")
    target_bone = meta_b.data.edit_bones.new("Target")
    target_bone.head = (0.0, 0.0, 0.0)
    target_bone.tail = (0.0, 0.0, 1.0)
    mirror_bone = meta_b.data.edit_bones.new("Arm.R")
    mirror_bone.head = (1.0, 0.0, 0.0)
    mirror_bone.tail = (1.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    module.switch_stored_rig_context(props, meta_obj=meta_b, rig_obj=rig_b)
    target_rule = props.bone_rules.add()
    module.mark_rule_owner(target_rule, meta_b)
    target_rule.bone_name = "Target"
    target_rule.bone_uid = module.ensure_unique_bone_uid(
        meta_b,
        meta_b.data.bones["Target"],
    )
    target_rule.block_label = "Keep Target Name"
    props.active_rule_index = 0
    meta_b.data.bones.active = meta_b.data.bones["Target"]
    module.save_bone_rules_to_meta(props, meta_b, force=True)

    # Leave pair A loaded, then select pair B without running the context timer.
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    bpy.ops.object.select_all(action="DESELECT")
    meta_b.select_set(True)
    bpy.context.view_layer.objects.active = meta_b
    assert module.SHOTRIG_OT_sidebar_shortcut.poll(bpy.context)
    module.switch_stored_rig_context(props, meta_obj=meta_b, rig_obj=rig_b)
    props.active_rule_index = 0
    with sidebar_override():
        cross_pair_result = bpy.ops.shot_rig.sidebar_shortcut(
            action="PASTE_MIRROR"
        )
        assert "FINISHED" in cross_pair_result, (
            cross_pair_result,
            props.status_message,
            props.active_rule_index,
        )
    assert module.bone_rules_loaded_for_meta(props, meta_b)
    assert sum(not rule.is_collection_block for rule in props.bone_rules) == 1
    assert props.bone_rules[0].bone_name == "Target"
    assert props.bone_rules[0].block_label == "Keep Target Name"
    assert props.bone_rules[0].collection_group == ""

    # A mirrored target in another META must not lose its local collection.
    module.select_active(bpy.context, meta)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    arm_l_index = next(i for i, row in enumerate(props.bone_rules) if row.bone_name == "Arm.L")
    props.bone_rules[arm_l_index].fk_shape_uniform_scale = .76
    assert bpy.ops.shot_rig.copy_bone_rule(index=arm_l_index) == {"FINISHED"}
    module.select_active(bpy.context, meta_b)
    module.switch_stored_rig_context(props, meta_obj=meta_b, rig_obj=rig_b)
    arm_r_rule = props.bone_rules.add()
    module.mark_rule_owner(arm_r_rule, meta_b)
    arm_r_rule.bone_name = "Arm.R"
    arm_r_rule.bone_uid = module.ensure_unique_bone_uid(meta_b, meta_b.data.bones["Arm.R"])
    set_groups(arm_r_rule, "Cross Pair Destination")
    props.active_rule_index = next(i for i, row in enumerate(props.bone_rules) if row.bone_name == "Arm.R")
    parent_uid = props.bone_rules[props.active_rule_index].parent_collection_uid
    assert parent_uid
    assert bpy.ops.shot_rig.paste_copied_bone_rule() == {"FINISHED"}
    arm_r_rule = live_rule("Arm.R")
    assert arm_r_rule.parent_collection_uid == parent_uid
    assert arm_r_rule.collection_group == "Cross Pair Destination"
    assert abs(arm_r_rule.fk_shape_uniform_scale - .76) < 1e-6

    module.unregister()
    assert not module.SIDEBAR_HOTKEY_LISTENER_ENABLED
    print("SIDEBAR_SHORTCUTS_TEST_OK")


if __name__ == "__main__":
    main()
