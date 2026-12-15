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
        "shot_rig_retarget_regeneration_test",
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


def new_armature(name, bone_name="Hips"):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = data.edit_bones.new(bone_name)
    bone.head = (0.0, 0.0, 0.0)
    bone.tail = (0.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.select_set(False)
    return obj


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props
    meta = new_armature("META-Retarget-Regen")
    module.select_active(bpy.context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    hips = meta.data.edit_bones["Hips"]
    spine = meta.data.edit_bones.new("Spine")
    spine.head, spine.tail, spine.parent = hips.tail, (0.0, 0.0, 2.0), hips
    bpy.ops.object.mode_set(mode="OBJECT")
    target = new_armature("Source-Retarget")
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    block = props.bone_rules.add()
    block.bone_name = "Hips"
    block.bone_uid = module.ensure_unique_bone_uid(meta, meta.data.bones["Hips"])
    block.enabled = True
    block.deform = True
    block.fk = True
    block.switch_direction = True
    block.target = False
    block.ik = False
    block.spline_ik = False
    block.tweak = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Retarget-Regen",
        props.bone_rules,
    )
    rig.shot_rig_retarget_target = target
    retarget = rig.shot_rig_retarget_rules.add()
    retarget.uid = "retarget-persistent"
    retarget.owner_bone = "CTRL-Hips_Parent"
    retarget.target_bone = "Hips"
    retarget.constraint_type = "COPY_ROTATION"
    retarget.influence = 0.42
    retarget.use_x = False
    retarget.use_y = True
    retarget.use_z = False
    retarget.target_space = "LOCAL"
    retarget.owner_space = "LOCAL"
    module.sync_retarget_constraint(retarget, bpy.context)

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        rig.name,
        props.bone_rules,
        existing_rig=rig,
    )
    assert len(rig.shot_rig_retarget_rules) == 1
    restored = rig.shot_rig_retarget_rules[0]
    assert restored.uid == "retarget-persistent"
    assert restored.owner_bone == "CTRL-Hips_Parent"
    assert restored.target_bone == "Hips"
    assert "CTRL-Hips_Parent" in rig.pose.bones, tuple(rig.pose.bones.keys())
    constraint = rig.pose.bones["CTRL-Hips_Parent"].constraints.get(
        module.retarget_constraint_name(restored.uid)
    )
    assert constraint is not None
    assert constraint.target == target
    assert constraint.subtarget == "Hips"
    assert abs(constraint.influence - 0.42) < 1e-6
    assert not constraint.use_x and constraint.use_y and not constraint.use_z
    assert constraint.target_space == "LOCAL"
    assert constraint.owner_space == "LOCAL"

    statistics = module.retargeting_statistics(rig)
    assert statistics["target_assigned"]
    assert statistics["target_bones"] == 1
    assert statistics["animation_bounds"] is None
    assert statistics["animation_length"] == 0
    target.location.x = 0.0
    target.keyframe_insert(data_path="location", frame=5)
    target.location.x = 1.0
    target.keyframe_insert(data_path="location", frame=14)
    statistics = module.retargeting_statistics(rig)
    assert statistics["animation_bounds"] == (5, 14)
    assert statistics["animation_length"] == 10

    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)

    assert module.sidebar_hotkey_action_from_event(SimpleNamespace(
        type="S", value="PRESS", ctrl=False, alt=False, shift=False,
    )) == "SWITCH"
    assert module.shot_rig_sidebar_scope_from_region(SimpleNamespace(
        type="UI", active_panel_category="Shot_Rig",
    )) == "MAIN"
    assert module.shot_rig_sidebar_scope_from_region(SimpleNamespace(
        type="UI", active_panel_category="Shot_Retarget",
    )) == "RETARGET"
    assert module.shot_rig_sidebar_scope_from_region(SimpleNamespace(
        type="UI", active_panel_category="Item",
    )) == ""
    assert module.sidebar_button_shortcut_scope(SimpleNamespace(
        button_operator=SimpleNamespace(
            bl_rna=SimpleNamespace(
                identifier="SHOTRIG_OT_switch_retarget_rig"
            )
        ),
        button_prop=None,
        button_pointer=None,
    )) == "RETARGET"
    assert module.sidebar_button_shortcut_scope(SimpleNamespace(
        button_operator=SimpleNamespace(
            bl_rna=SimpleNamespace(identifier="SHOTRIG_OT_switch_object")
        ),
        button_prop=None,
        button_pointer=None,
    )) == "MAIN"

    # Scroll, UI scale and translated labels do not affect list identification.
    for category, list_id, field, expected in (
        ("Shot_Rig", "SHOTRIG_UL_bone_rules", "list_block_name", "BONE"),
        ("Shot_Retarget", "SHOTRIG_UL_orientation_rules", "mapping_label", "ORIENTATION"),
        ("Shot_Retarget", "SHOTRIG_UL_retarget_rules", "mapping_label", "RETARGET"),
        ("Shot_Rig", "SHOTRIG_UL_retarget_rules", "mapping_label", ""),
        ("Shot_Rig", "OTHER_UL_list", "name", ""),
        ("Shot_Rig", "", "shot_rig_block_fk_shape_uniform_scale", ""),
        ("Shot_Retarget", "SHOTRIG_UL_retarget_rules", "filter_name", ""),
    ):
        assert module.sidebar_clipboard_list(SimpleNamespace(
            region=SimpleNamespace(type="UI", active_panel_category=category),
            ui_list=SimpleNamespace(bl_idname=list_id) if list_id else None,
            property=(object(), f"some_path.{field}", -1),
        )) == expected

    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.select_all(action="DESELECT")
    rig.pose.bones["FK-Hips"].select = True
    rig.data.bones.active = rig.data.bones["FK-Hips"]
    bpy.ops.object.mode_set(mode="OBJECT")
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="ADD",
        scope="RETARGET",
    )
    assert len(rig.shot_rig_retarget_rules) == 2
    copied = rig.shot_rig_retarget_rules[rig.shot_rig_retarget_active_index]
    assert copied.target_space == "LOCAL"
    assert copied.owner_space == "LOCAL"
    copied_constraint = rig.pose.bones[copied.owner_bone].constraints.get(
        module.retarget_constraint_name(copied.uid)
    )
    assert copied_constraint.target_space == "LOCAL"
    assert copied_constraint.owner_space == "LOCAL"
    copied.influence = 0.31
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="COPY",
        scope="RETARGET",
    )
    copied.influence = 0.91
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="PASTE_MIRROR",
        scope="RETARGET",
    )
    copied_constraint = rig.pose.bones[copied.owner_bone].constraints.get(
        module.retarget_constraint_name(copied.uid)
    )
    assert abs(copied_constraint.influence - 0.31) < 1e-6
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="REMOVE",
        scope="RETARGET",
    )
    assert len(rig.shot_rig_retarget_rules) == 1

    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.select_all(action="DESELECT")
    rig.pose.bones["CTRL-Hips_Parent"].select = True
    rig.data.bones.active = rig.data.bones["CTRL-Hips_Parent"]
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="SWITCH",
        scope="RETARGET",
    )
    assert bpy.context.view_layer.objects.active == target
    target.data.bones.active = target.data.bones["Hips"]
    target.pose.bones["Hips"].select = True
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="SWITCH",
        scope="RETARGET",
    )
    assert bpy.context.view_layer.objects.active == rig
    assert rig.shot_rig_retarget_rules[0].target_bone == "Hips"

    # The same active RIG switches to META when S belongs to the main panel.
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="SWITCH",
        scope="MAIN",
    )
    assert bpy.context.view_layer.objects.active == meta
    assert "FINISHED" in bpy.ops.shot_rig.sidebar_shortcut(
        action="SWITCH",
        scope="MAIN",
    )
    assert bpy.context.view_layer.objects.active == rig

    # A shared TARGET in Object Mode can show both lists in the same panel.
    # The explicit list route must override the older Orientation-first fallback.
    meta.shot_rig_orientation_target = target
    orientation = meta.shot_rig_orientation_rules.add()
    orientation.owner_bone = orientation.target_bone = "Hips"
    meta.shot_rig_orientation_active_index = 0
    rig.shot_rig_retarget_active_index = 0
    bpy.ops.object.mode_set(mode="OBJECT")
    module.select_active(bpy.context, target)
    module.ORIENTATION_RULE_CLIPBOARD.clear()
    module.RETARGET_RULE_CLIPBOARD.clear()
    assert bpy.ops.shot_rig.sidebar_shortcut(action="COPY", scope="RETARGET", clipboard_list="RETARGET") == {"FINISHED"}
    assert module.RETARGET_RULE_CLIPBOARD and not module.ORIENTATION_RULE_CLIPBOARD
    assert bpy.ops.shot_rig.sidebar_shortcut(action="COPY", scope="RETARGET", clipboard_list="ORIENTATION") == {"FINISHED"}
    assert module.ORIENTATION_RULE_CLIPBOARD
    copied_channel = module.RETARGET_RULE_CLIPBOARD["bake_channels"]["bake_scale"]
    rig.shot_rig_retarget_rules[0].bake_scale = not copied_channel
    orientation.enabled = False
    assert bpy.ops.shot_rig.sidebar_shortcut(action="PASTE_MIRROR", scope="RETARGET", clipboard_list="RETARGET") == {"FINISHED"}
    assert rig.shot_rig_retarget_rules[0].bake_scale == copied_channel and not orientation.enabled
    assert bpy.ops.shot_rig.sidebar_shortcut(action="PASTE_MIRROR", scope="RETARGET", clipboard_list="ORIENTATION") == {"FINISHED"}
    assert orientation.enabled

    module.unregister()
    print("RETARGET_REGENERATION_SHORTCUTS_OK")


if __name__ == "__main__":
    main()
