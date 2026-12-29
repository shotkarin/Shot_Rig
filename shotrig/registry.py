# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Blender RNA class and callback registration for the installed addon."""

import bpy
from bpy.app.handlers import persistent
from types import SimpleNamespace
from . import block_editing as _m_block_editing
from . import blocks as _m_blocks
from . import common as _m_common
from . import dynamics as _m_dynamics
from . import export_fbx as _m_export_fbx
from . import export_rig as _m_export_rig
from . import export_slots as _m_export_slots
from . import generated_ui as _m_generated_ui
from . import localization as _m_localization
from . import operators as _m_operators
from . import orientation as _m_orientation
from . import panels as _m_panels
from . import posing as _m_posing
from . import retarget as _m_retarget
from . import shortcuts as _m_shortcuts

def make_named_block_button(command, operator_name, title, tooltip):
    # Blender's icon-only operator tooltip uses bl_label, not the enum
    # item name or its dynamic description. Give each control its own label
    # while keeping execution in the same handlers as menus and shortcuts.
    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running():
            return {"CANCELLED"}
        props = _m_common.get_props(context)
        args = SimpleNamespace(index=self.index, rule_index=self.index,
                               block_kind=self.block_kind, kind=self.kind,
                               owner_name=self.owner_name, report=self.report)
        mapped = self.kind in {"ORIENTATION", "RETARGET"}
        if command in _m_common.MOVE_BLOCK_BUTTONS:
            args.direction = command
            if self.kind == "GENERATED":
                rig = _m_pairing.current_pose_rig(context, props)
                if context.mode != "POSE" or rig != _m_pairing.get_context_armature(context) or not _m_common.id_data_is_editable(rig):
                    return {"CANCELLED"}
                return _m_generated_ui.SHOTRIG_OT_move_generated_ui_block.execute(args, context)
            if mapped:
                if command not in {"UP", "DOWN"}:
                    return {"CANCELLED"}
                operator = _m_orientation.SHOTRIG_OT_move_orientation_rule if self.kind == "ORIENTATION" else _m_retarget.SHOTRIG_OT_move_retarget_rule
                return operator.execute(args, context) if operator.poll(context) else {"CANCELLED"}
            return _m_blocks.SHOTRIG_OT_move_bone_rule.execute(args, context)
        args.action = command
        if mapped:
            return _m_retarget.SHOTRIG_OT_mapping_collection.execute(args, context)
        if command == "DISSOLVE":
            if self.kind != "META":
                return {"CANCELLED"}
            args.kind = "META"
            owner = props.meta_object
            args.owner_name = self.owner_name or (owner.name if owner else "")
            args.uid = self.uid
            return _m_blocks.SHOTRIG_OT_block_menu_action.execute(args, context)
        if command == "DELETE" and 0 <= self.index < len(props.bone_rules) and not props.bone_rules[self.index].is_collection_block:
            return _m_blocks.SHOTRIG_OT_remove_bone_rule.execute(args, context)
        return _m_blocks.SHOTRIG_OT_collection_block.execute(args, context)

    def description(cls, _context, properties):
        mapped = properties.kind in {"ORIENTATION", "RETARGET"}
        if command in _m_common.MOVE_BLOCK_BUTTONS:
            return _m_localization.tooltip(_m_common.move_block_tooltip(command, mapped))
        if command == "DELETE" and mapped:
            return _m_localization.tooltip("Remove the selected empty collection.")
        return _m_localization.tooltip(tooltip)

    return type(f"SHOTRIG_OT_{operator_name}", (bpy.types.Operator,), {
        "__module__": __name__,
        "bl_idname": f"shot_rig.{operator_name}",
        "bl_label": title,
        "bl_translation_context": _m_localization.CONTEXT,
        "bl_description": tooltip,
        "bl_options": {"INTERNAL", "UNDO"},
        "execute": execute,
        "description": classmethod(description),
        "__annotations__": {
            "index": bpy.props.IntProperty(default=-1, options={"HIDDEN", "SKIP_SAVE"}),
            "kind": bpy.props.StringProperty(default="META", options={"HIDDEN", "SKIP_SAVE"}),
            "block_kind": bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"}),
            "owner_name": bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"}),
            "uid": bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"}),
        },
    })

NAMED_BLOCK_BUTTONS = (
    make_named_block_button("ADD", "add_collection_block", "Add Collection Block", _m_common.ADD_COLLECTION_TIP),
    make_named_block_button("DELETE", "remove_block", "Remove", _m_common.REMOVE_BLOCK_TIP),
    make_named_block_button("DISSOLVE", "dissolve", "Dissolve", _m_common.DISSOLVE_BLOCK_TIP),
    *(make_named_block_button(direction, f"move_block_{direction.lower()}", title, _m_common.move_block_tooltip(direction))
      for direction, (title, _description, _key) in _m_common.MOVE_BLOCK_BUTTONS.items()),
)

classes = (
    *NAMED_BLOCK_BUTTONS,
    _m_retarget.ShotRigMappingCollection,
    _m_retarget.SHOTRIG_OT_mapping_collection,
    _m_retarget.SHOTRIG_OT_set_mapping_enabled,
    _m_retarget.SHOTRIG_MT_mapping_destination,
    _m_blocks.SHOTRIG_MT_collection_destination,
    _m_shortcuts.SHOTRIG_OT_clear_block_selection,
    _m_blocks.SHOTRIG_OT_collection_block,
    _m_blocks.SHOTRIG_OT_set_block_enabled,
    _m_blocks.SHOTRIG_OT_set_collection_expanded,
    _m_operators.SHOTRIG_OT_rename_property_label,
    _m_retarget.ShotRigOrientationRule,
    _m_retarget.ShotRigRetargetRule,
    _m_blocks.ShotRigPoleTargetSearchItem,
    _m_blocks.ShotRigSwitchParentOption,
    _m_blocks.ShotRigSnapLink,
    _m_operators.SHOTRIG_OT_snap_link,
    _m_blocks.ShotRigBoneRule,
    _m_blocks.ShotRigProperties,
    _m_orientation.SHOTRIG_UL_orientation_rules,
    _m_retarget.SHOTRIG_UL_retarget_rules,
    _m_posing.SHOTRIG_UL_bone_rules,
    _m_blocks.SHOTRIG_OT_set_all_blocks_enabled,
    _m_blocks.SHOTRIG_OT_add_bone_rule,
    _m_blocks.SHOTRIG_OT_copy_bone_rule,
    _m_blocks.SHOTRIG_OT_paste_bone_rule,
    _m_blocks.SHOTRIG_OT_copy_bone_rule_set,
    _m_blocks.SHOTRIG_OT_paste_bone_rule_set,
    _m_blocks.SHOTRIG_OT_remove_bone_rule,
    _m_blocks.SHOTRIG_OT_move_bone_rule,
    _m_blocks.SHOTRIG_OT_block_menu_action,
    _m_generated_ui.SHOTRIG_OT_move_generated_ui_block,
    _m_shortcuts.SHOTRIG_OT_paste_copied_bone_rule,
    _m_shortcuts.SHOTRIG_OT_rename_block,
    _m_shortcuts.SHOTRIG_OT_sidebar_shortcut,
    _m_shortcuts.SHOTRIG_OT_sidebar_hotkey_listener,
    _m_shortcuts.SHOTRIG_OT_select_generated_ui_block,
    _m_shortcuts.SHOTRIG_OT_toggle_generated_ui_block,
    _m_operators.SHOTRIG_OT_add_switch_parent,
    _m_operators.SHOTRIG_OT_remove_switch_parent,
    _m_operators.SHOTRIG_OT_new_rig,
    _m_operators.SHOTRIG_OT_restore_meta,
    _m_operators.SHOTRIG_OT_generate,
    _m_operators.SHOTRIG_OT_switch_object,
    _m_operators.SHOTRIG_OT_toggle_global_visibility,
    _m_operators.SHOTRIG_OT_toggle_local_collection,
    _m_operators.SHOTRIG_OT_go_to_pair_object,
    _m_operators.SHOTRIG_OT_copy_status,
    _m_operators.SHOTRIG_OT_clear_status,
    _m_posing.SHOTRIG_OT_snap_ik_fk,
    _m_posing.SHOTRIG_OT_set_chain_system,
    _m_posing.SHOTRIG_OT_set_parent_switch,
    _m_posing.SHOTRIG_OT_snap_parent_switch,
    _m_posing.SHOTRIG_OT_snap_chain_system,
    _m_posing.SHOTRIG_OT_key_controls,
    _m_posing.SHOTRIG_OT_delete_control_keys,
    _m_posing.SHOTRIG_OT_bake_control_group,
    _m_posing.SHOTRIG_OT_bake_current_pose_to_system,
    _m_dynamics.SHOTRIG_OT_bake_dynamics,
    _m_export_rig.SHOTRIG_OT_prepare_export_rig,
    _m_export_slots.SHOTRIG_OT_add_export_action,
    _m_retarget.SHOTRIG_OT_sync_bake_range,
    _m_export_fbx.SHOTRIG_OT_export_fbx,
    _m_export_fbx.SHOTRIG_OT_import_fbx,
    _m_posing.SHOTRIG_OT_toggle_stretch,
    _m_posing.SHOTRIG_OT_toggle_ik_rotation,
    _m_orientation.SHOTRIG_OT_add_orientation_rule,
    _m_orientation.SHOTRIG_OT_auto_orientation_rules,
    _m_orientation.SHOTRIG_OT_remove_orientation_rule,
    _m_orientation.SHOTRIG_OT_move_orientation_rule,
    _m_orientation.SHOTRIG_OT_copy_orientation_rule,
    _m_orientation.SHOTRIG_OT_paste_orientation_rule,
    _m_orientation.SHOTRIG_OT_copy_orientation_set,
    _m_orientation.SHOTRIG_OT_paste_orientation_set,
    _m_orientation.SHOTRIG_OT_normalize_meta_orientation,
    _m_retarget.SHOTRIG_OT_add_retarget_rule,
    _m_retarget.SHOTRIG_OT_auto_retarget_rules,
    _m_retarget.SHOTRIG_OT_switch_retarget_rig,
    _m_retarget.SHOTRIG_OT_go_to_retarget_object,
    _m_retarget.SHOTRIG_OT_remove_retarget_rule,
    _m_retarget.SHOTRIG_OT_move_retarget_rule,
    _m_retarget.SHOTRIG_OT_copy_retarget_rule,
    _m_retarget.SHOTRIG_OT_paste_retarget_rule,
    _m_retarget.SHOTRIG_OT_copy_retarget_set,
    _m_retarget.SHOTRIG_OT_paste_retarget_set,
    _m_retarget.SHOTRIG_OT_bake_retarget_animation,
    _m_retarget.SHOTRIG_OT_copy_retarget_status,
    _m_retarget.SHOTRIG_OT_clear_retarget_status,
    _m_panels.SHOTRIG_PT_main,
    _m_panels.SHOTRIG_PT_retargeting,
)

def ensure_sidebar_hotkey_listeners():
    if not _m_common.SIDEBAR_HOTKEY_LISTENER_ENABLED or bpy.app.background:
        return None
    if _m_mechanics.generation_running():
        return 1.0
    window_manager = bpy.context.window_manager
    for window in window_manager.windows:
        window_pointer = window.as_pointer()
        if window_pointer in _m_common.SIDEBAR_HOTKEY_LISTENER_WINDOWS:
            continue
        screen = window.screen
        area = next(
            (candidate for candidate in screen.areas if candidate.type == "VIEW_3D"),
            None,
        )
        if area is None:
            continue
        region = next(
            (candidate for candidate in area.regions if candidate.type == "WINDOW"),
            None,
        )
        if region is None:
            continue
        try:
            with bpy.context.temp_override(
                window=window,
                screen=screen,
                area=area,
                region=region,
            ):
                bpy.ops.shot_rig.sidebar_hotkey_listener("INVOKE_DEFAULT")
        except (AttributeError, RuntimeError):
            continue
    return 1.0

def remove_previous_shot_rig_callbacks():
    """A text-editor run must not leave an older installed copy synchronizing."""
    handler_names = (
        "depsgraph_update_pre", "frame_change_pre", "depsgraph_update_post", "frame_change_post", "load_post",
        "undo_pre", "undo_post", "redo_pre", "redo_post",
    )
    callback_names = {
        "sync_shot_rig_bone_names", "shot_rig_frame_visibility_update",
        "restore_bone_name_subscriptions", "shot_rig_undo_pre", "shot_rig_undo_post",
        "shot_rig_dynamics_frame", "shot_rig_dynamics_update", "shot_rig_dynamics_reset",
        "shot_rig_dynamics_prepare", "shot_rig_dynamics_pose_prepare",
    }
    previous_namespaces = []
    for handler_name in handler_names:
        handlers = getattr(bpy.app.handlers, handler_name, ())
        for callback in list(handlers):
            namespace = getattr(callback, "__globals__", {})
            if (
                getattr(callback, "__name__", "") not in callback_names
                or namespace is globals()
                or namespace.get("__package__") == __package__
                or namespace.get("bl_info", {}).get("name") != "Shot_Rig"
            ):
                continue
            handlers.remove(callback)
            if not any(namespace is previous for previous in previous_namespaces):
                previous_namespaces.append(namespace)
    timer_names = (
        "shot_rig_name_sync_timer", "shot_rig_context_sync_timer",
        "shot_rig_visibility_timer", "shot_rig_rule_storage_timer",
        "shot_rig_post_register_initialize", "ensure_sidebar_hotkey_listeners",
        "process_pending_stretch_updates", "shot_rig_resume_after_undo",
        "shot_rig_dynamics_tick",
    )
    for namespace in previous_namespaces:
        active_generation = namespace.get("GENERATION_PROGRESS", {}).get("operator")
        if active_generation is not None:
            active_generation.cancel(bpy.context)
        namespace.get("INLINE_RENAME_SESSION", {}).clear()
        namespace["SIDEBAR_HOTKEY_LISTENER_ENABLED"] = False
        namespace["IS_SYNCING_RULE_NAMES"] = True
        for timer_name in timer_names:
            timer = namespace.get(timer_name)
            if callable(timer) and bpy.app.timers.is_registered(timer):
                bpy.app.timers.unregister(timer)
        owner = namespace.get("MSGBUS_OWNER")
        if owner is not None:
            bpy.msgbus.clear_by_owner(owner)

def register():
    remove_previous_shot_rig_callbacks()
    
    
    _m_common.IS_UNDOING_SHOT_RIG = False
    _m_common.GENERATION_PROGRESS.clear()
    _m_common.BONE_LIST_DRAW_CACHE.clear()
    _m_common.STATISTICS_DRAW_CACHE.clear()
    _m_common.SIDEBAR_HOTKEY_LISTENER_ENABLED = True
    _m_common.RULE_SYNC_SIGNATURES.clear()
    _m_common.RULE_STORAGE_SIGNATURES.clear()
    _m_common.RULE_STORAGE_INPUTS.clear()
    _m_common.LOADED_META_OBJECTS.clear()
    _m_common.MISSING_PAIR_STATUS_CACHE.clear()
    _m_common.SIDEBAR_SHORTCUT_SCOPE_BY_WINDOW.clear()
    _m_common.RULE_STORAGE_CACHE.clear()
    _m_common.META_UID_VALIDATION_CACHE.clear()
    _m_common.ENUM_STRING_CACHE.clear()
    _m_common.IK_FK_VISIBILITY_CACHE.clear()
    _m_localization.register(classes)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.TOPBAR_MT_file_export.append(_m_export_fbx.draw_shot_rig_fbx_export)
    bpy.types.TOPBAR_MT_file_import.append(_m_export_fbx.draw_shot_rig_fbx_import)
    _m_blocks.register_block_context_menus()
    bpy.types.Scene.shot_rig_props = bpy.props.PointerProperty(type=_m_blocks.ShotRigProperties)
    _m_block_editing.register_bone_block_editors()
    _m_dynamics.register()
    bpy.types.Object.shot_rig_mapping_collections = bpy.props.CollectionProperty(
        type=_m_retarget.ShotRigMappingCollection, options=set(), override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_orientation_rules = bpy.props.CollectionProperty(
        type=_m_retarget.ShotRigOrientationRule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_orientation_active_index = bpy.props.IntProperty(
        name="Selected Orientation Block",
        description="Select an Orientation Block",
        default=-1,
        min=-1,
        update=_m_retarget.update_orientation_active_index,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_orientation_target = bpy.props.PointerProperty(
        name="TARGET",
        description="Armature whose rest bone orientation is copied to META",
        type=bpy.types.Object,
        poll=_m_common.armature_object_poll,
        update=_m_retarget.update_orientation_target,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_rules = bpy.props.CollectionProperty(
        type=_m_retarget.ShotRigRetargetRule,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_active_index = bpy.props.IntProperty(
        name="Selected Retarget Block",
        description="Select a Retarget Block",
        default=-1,
        min=-1,
        update=_m_retarget.update_retarget_active_index,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_sync_length = bpy.props.BoolProperty(
        name="Sync Length", description="Follow the active slot and enabled NLA strips automatically. Turn off to edit the bake range",
        translation_context=_m_localization.CONTEXT, options=set(), default=False,
        update=_m_retarget.update_sync_length, override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_frame_start = bpy.props.IntProperty(
        description="First frame to include when baking.",
        name="Start",
        default=1,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_frame_end = bpy.props.IntProperty(
        description="Last frame to include when baking.",
        name="End",
        default=250,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_export_target = bpy.props.PointerProperty(
        type=bpy.types.Object, name="EXPORT", poll=_m_export_slots.target_poll,
        description="Select the prepared rig to receive Actions. A single matching rig is found automatically",
        translation_context=_m_localization.CONTEXT, options=set(),
    )
    bpy.types.Object.shot_rig_export_action = bpy.props.PointerProperty(
        type=bpy.types.Action, name="Action", poll=_m_export_slots.source_action_poll,
        description="Bake this Action alone, or leave empty to use the current RIG animation including NLA",
        translation_context=_m_localization.CONTEXT, options=set(), override={"LIBRARY_OVERRIDABLE"},
        update=_m_export_slots.source_action_changed,
    )
    bpy.types.Object.shot_rig_export_slot = bpy.props.StringProperty(
        name="Slot", search=_m_export_slots.source_slot_search,
        description="Choose the source Slot. If empty, use the active or only object Slot of the chosen Action",
        translation_context=_m_localization.CONTEXT, options=set(), override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_hips_to_root = bpy.props.BoolProperty(
        name="Hips to Root", default=True, options=set(), override={"LIBRARY_OVERRIDABLE"},
        description="On Generate RIG, move horizontal Hips travel to Root and keep height and rotation on the pelvis controls",
        translation_context=_m_localization.CONTEXT,
    )
    bpy.types.Object.shot_rig_apply_modifiers = bpy.props.BoolProperty(
        name="Apply Modifiers", description=_m_common.APPLY_MODIFIERS_TIP,
        translation_context=_m_localization.CONTEXT, options=set(), override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_preserve_modifier_settings = bpy.props.BoolProperty(
        name="Preserve Modifier Settings", description=_m_common.PRESERVE_MODIFIERS_TIP,
        translation_context=_m_localization.CONTEXT, options=set(), override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_export_shape_corrections = bpy.props.BoolProperty(
        name=_m_common.EXPORT_MESH_CORRECTION_LABEL,
        description=_m_common.EXPORT_MESH_CORRECTION_TIP,
        translation_context=_m_localization.CONTEXT,
        default=False,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_bake_location = bpy.props.BoolProperty(
        description="Bake the visible location of the controls.",
        default=True,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_bake_rotation = bpy.props.BoolProperty(
        description="Bake the visible rotation of the controls.",
        default=True,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_bake_scale = bpy.props.BoolProperty(
        description="Bake the visible scale of the controls.",
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_bake_properties = bpy.props.BoolProperty(
        description="Bake animatable custom properties on the controls.",
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_only_selected = bpy.props.BoolProperty(
        description="Bake only the selected bones or controls.",
        name="Only Selected",
        translation_context=_m_localization.CONTEXT,
        default=False,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_status_message = bpy.props.StringProperty(
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_status_is_error = bpy.props.BoolProperty(
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_messages_collapsed = bpy.props.BoolProperty(
        description="Show or hide progress and operation messages",
        default=False,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    bpy.types.Object.shot_rig_retarget_target = bpy.props.PointerProperty(
        description="Choose the animated armature that supplies motion to the RIG.",
        name="TARGET",
        type=bpy.types.Object,
        poll=_m_common.armature_object_poll,
        update=_m_retarget.update_retarget_target,
        options=set(),
        override={"LIBRARY_OVERRIDABLE"},
    )
    if _m_handlers.sync_shot_rig_bone_names not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_m_handlers.sync_shot_rig_bone_names)
    if (
        _m_visibility.shot_rig_frame_visibility_update
        not in bpy.app.handlers.frame_change_post
    ):
        bpy.app.handlers.frame_change_post.append(
            _m_visibility.shot_rig_frame_visibility_update
        )
    if _m_handlers.restore_bone_name_subscriptions not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_m_handlers.restore_bone_name_subscriptions)
    if _m_handlers.shot_rig_undo_pre not in bpy.app.handlers.undo_pre:
        bpy.app.handlers.undo_pre.append(_m_handlers.shot_rig_undo_pre)
    if _m_handlers.shot_rig_undo_post not in bpy.app.handlers.undo_post:
        bpy.app.handlers.undo_post.append(_m_handlers.shot_rig_undo_post)
    if _m_handlers.shot_rig_undo_pre not in bpy.app.handlers.redo_pre:
        bpy.app.handlers.redo_pre.append(_m_handlers.shot_rig_undo_pre)
    if _m_handlers.shot_rig_undo_post not in bpy.app.handlers.redo_post:
        bpy.app.handlers.redo_post.append(_m_handlers.shot_rig_undo_post)
    _m_handlers.subscribe_to_bone_name_changes()
    if not bpy.app.timers.is_registered(_m_handlers.shot_rig_name_sync_timer):
        bpy.app.timers.register(
            _m_handlers.shot_rig_name_sync_timer,
            first_interval=_m_common.RULE_NAME_SYNC_INTERVAL,
            persistent=True,
        )
    if not bpy.app.timers.is_registered(_m_visibility.shot_rig_visibility_timer):
        bpy.app.timers.register(
            _m_visibility.shot_rig_visibility_timer,
            first_interval=_m_common.IK_FK_VISIBILITY_INTERVAL,
            persistent=True,
        )
    if not bpy.app.timers.is_registered(_m_handlers.shot_rig_rule_storage_timer):
        bpy.app.timers.register(
            _m_handlers.shot_rig_rule_storage_timer,
            first_interval=_m_common.RULE_STORAGE_INTERVAL,
            persistent=True,
        )
    if not bpy.app.timers.is_registered(_m_pairing.shot_rig_context_sync_timer):
        bpy.app.timers.register(
            _m_pairing.shot_rig_context_sync_timer,
            first_interval=_m_common.RIG_CONTEXT_SYNC_INTERVAL,
            persistent=True,
        )
    if not bpy.app.timers.is_registered(
        _m_handlers.shot_rig_post_register_initialize
    ):
        bpy.app.timers.register(
            _m_handlers.shot_rig_post_register_initialize,
            first_interval=0.0,
        )
    if not bpy.app.timers.is_registered(ensure_sidebar_hotkey_listeners):
        bpy.app.timers.register(
            ensure_sidebar_hotkey_listeners,
            first_interval=0.1,
            persistent=True,
        )

def unregister():
    _m_dynamics.unregister()
    _m_localization.unregister()
    bpy.types.TOPBAR_MT_file_export.remove(_m_export_fbx.draw_shot_rig_fbx_export)
    bpy.types.TOPBAR_MT_file_import.remove(_m_export_fbx.draw_shot_rig_fbx_import)
    bpy.types.UI_MT_list_item_context_menu.remove(_m_blocks.draw_native_block_context)
    bpy.types.UI_MT_button_context_menu.remove(_m_blocks.draw_generated_block_context)
    active_generation = _m_common.GENERATION_PROGRESS.get("operator")
    if active_generation is not None:
        active_generation.cancel(bpy.context)
    _m_common.GENERATION_PROGRESS.clear()
    _m_common.BONE_LIST_DRAW_CACHE.clear()
    _m_common.STATISTICS_DRAW_CACHE.clear()
    _m_common.INLINE_RENAME_SESSION.clear()
    if bpy.app.timers.is_registered(_m_handlers.shot_rig_resume_after_undo):
        bpy.app.timers.unregister(_m_handlers.shot_rig_resume_after_undo)
    if _m_handlers.shot_rig_undo_pre in bpy.app.handlers.redo_pre:
        bpy.app.handlers.redo_pre.remove(_m_handlers.shot_rig_undo_pre)
    if _m_handlers.shot_rig_undo_post in bpy.app.handlers.redo_post:
        bpy.app.handlers.redo_post.remove(_m_handlers.shot_rig_undo_post)
    if hasattr(bpy.types.Object, "shot_rig_mapping_collections"):
        del bpy.types.Object.shot_rig_mapping_collections
    
    _m_common.SIDEBAR_HOTKEY_LISTENER_ENABLED = False
    if bpy.app.timers.is_registered(ensure_sidebar_hotkey_listeners):
        bpy.app.timers.unregister(ensure_sidebar_hotkey_listeners)
    _m_common.RULE_SYNC_SIGNATURES.clear()
    _m_common.RULE_STORAGE_SIGNATURES.clear()
    _m_common.RULE_STORAGE_INPUTS.clear()
    _m_common.LOADED_META_OBJECTS.clear()
    _m_common.MISSING_PAIR_STATUS_CACHE.clear()
    _m_common.SIDEBAR_SHORTCUT_SCOPE_BY_WINDOW.clear()
    _m_common.RULE_STORAGE_CACHE.clear()
    _m_common.META_UID_VALIDATION_CACHE.clear()
    _m_common.ENUM_STRING_CACHE.clear()
    _m_common.IK_FK_VISIBILITY_CACHE.clear()
    _m_common.PENDING_STRETCH_UPDATES.clear()
    bpy.msgbus.clear_by_owner(_m_common.MSGBUS_OWNER)
    if bpy.app.timers.is_registered(_m_visibility.process_pending_stretch_updates):
        bpy.app.timers.unregister(_m_visibility.process_pending_stretch_updates)
    if bpy.app.timers.is_registered(
        _m_handlers.shot_rig_post_register_initialize
    ):
        bpy.app.timers.unregister(
            _m_handlers.shot_rig_post_register_initialize
        )
    if _m_handlers.restore_bone_name_subscriptions in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_m_handlers.restore_bone_name_subscriptions)
    if _m_handlers.shot_rig_undo_pre in bpy.app.handlers.undo_pre:
        bpy.app.handlers.undo_pre.remove(_m_handlers.shot_rig_undo_pre)
    if _m_handlers.shot_rig_undo_post in bpy.app.handlers.undo_post:
        bpy.app.handlers.undo_post.remove(_m_handlers.shot_rig_undo_post)
    if bpy.app.timers.is_registered(_m_handlers.shot_rig_name_sync_timer):
        bpy.app.timers.unregister(_m_handlers.shot_rig_name_sync_timer)
    if bpy.app.timers.is_registered(_m_visibility.shot_rig_visibility_timer):
        bpy.app.timers.unregister(_m_visibility.shot_rig_visibility_timer)
    if bpy.app.timers.is_registered(_m_handlers.shot_rig_rule_storage_timer):
        bpy.app.timers.unregister(_m_handlers.shot_rig_rule_storage_timer)
    if bpy.app.timers.is_registered(_m_pairing.shot_rig_context_sync_timer):
        bpy.app.timers.unregister(_m_pairing.shot_rig_context_sync_timer)
    if (
        _m_visibility.shot_rig_frame_visibility_update
        in bpy.app.handlers.frame_change_post
    ):
        bpy.app.handlers.frame_change_post.remove(
            _m_visibility.shot_rig_frame_visibility_update
        )
    if _m_handlers.sync_shot_rig_bone_names in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_m_handlers.sync_shot_rig_bone_names)
    del bpy.types.Object.shot_rig_retarget_target
    del bpy.types.Object.shot_rig_retarget_messages_collapsed
    del bpy.types.Object.shot_rig_retarget_status_is_error
    del bpy.types.Object.shot_rig_retarget_status_message
    del bpy.types.Object.shot_rig_retarget_only_selected
    del bpy.types.Object.shot_rig_retarget_bake_properties
    del bpy.types.Object.shot_rig_retarget_bake_scale
    del bpy.types.Object.shot_rig_retarget_bake_rotation
    del bpy.types.Object.shot_rig_retarget_bake_location
    del bpy.types.Object.shot_rig_export_shape_corrections
    del bpy.types.Object.shot_rig_apply_modifiers
    del bpy.types.Object.shot_rig_hips_to_root
    del bpy.types.Object.shot_rig_preserve_modifier_settings
    del bpy.types.Object.shot_rig_export_target
    del bpy.types.Object.shot_rig_export_action
    del bpy.types.Object.shot_rig_export_slot
    del bpy.types.Object.shot_rig_retarget_frame_end
    del bpy.types.Object.shot_rig_sync_length
    del bpy.types.Object.shot_rig_retarget_frame_start
    del bpy.types.Object.shot_rig_retarget_active_index
    del bpy.types.Object.shot_rig_retarget_rules
    del bpy.types.Object.shot_rig_orientation_target
    del bpy.types.Object.shot_rig_orientation_active_index
    del bpy.types.Object.shot_rig_orientation_rules
    _m_block_editing.unregister_bone_block_editors()
    del bpy.types.Scene.shot_rig_props
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


# Runtime dependencies are imported after definitions to break import cycles.
from . import handlers as _m_handlers
from . import mechanics as _m_mechanics
from . import pairing as _m_pairing
from . import visibility as _m_visibility

from .common import bl_info
