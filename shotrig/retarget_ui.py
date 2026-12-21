# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig retarget ui."""

from bl_ui.properties_constraint import ConstraintButtonsPanel

def draw_retarget_rule(layout, context, rig_obj, rule):
    box = layout.box()
    box.use_property_decorate = False
    box.prop(rule, "constraint_type")
    box.label(text="Bake Channels")
    channel_row = box.grid_flow(row_major=True, columns=2 if _compact(context) else 4, even_columns=True, align=True)
    channel_row.prop(rule, "bake_location", text="Location", toggle=True)
    channel_row.prop(rule, "bake_rotation", text="Rotation", toggle=True)
    channel_row.prop(rule, "bake_scale", text="Scale", toggle=True)
    channel_row.prop(
        rule,
        "bake_properties",
        text="Custom Properties",
        text_ctxt=_m_localization.CONTEXT,
        toggle=True,
    )
    pose_bone = rig_obj.pose.bones.get(rule.owner_bone)
    constraint = (
        pose_bone.constraints.get(_m_retarget.retarget_constraint_name(rule.uid))
        if pose_bone
        else None
    )
    if constraint is None:
        box.label(text="Constraint is missing.", icon="ERROR")
        return

    box.context_pointer_set("constraint", constraint)
    drawer = ConstraintButtonsPanel()
    drawer.layout = box
    drawer.custom_data = constraint
    draw_method = {
        "COPY_LOCATION": drawer.draw_locate_like,
        "COPY_ROTATION": drawer.draw_rotate_like,
        "COPY_SCALE": drawer.draw_size_like,
        "COPY_TRANSFORMS": drawer.draw_trans_like,
        "TRANSFORM": drawer.draw_transform,
    }.get(constraint.type)
    if draw_method:
        draw_method(context)

def _compact(context):
    return getattr(context.region, "width", 640) < 510 * context.preferences.system.ui_scale


def _compact_actions(layout, actions):
    grid = layout.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
    for operator, label, icon, enabled in actions:
        cell = grid.row(align=True)
        cell.enabled = enabled
        cell.operator(operator, text=label, icon=icon, text_ctxt=_m_localization.CONTEXT)


def draw_retarget_header_actions(action_grid, actions):
    for index, (operator_id, label, icon, enabled) in enumerate(actions):
        group = action_grid.row(align=True)
        group.alignment = "LEFT" if index == 0 else "RIGHT"
        group.scale_y = 2.0
        group.enabled = enabled
        caption = group.row(align=True)
        caption.ui_units_x = 5.5
        caption.alignment = "LEFT" if index == 0 else "RIGHT"
        caption.label(text=label)
        button = group.row(align=True)
        button.ui_units_x = 2.0
        button.scale_x = 2.0
        button.operator(operator_id, text="", icon=icon)

def draw_retarget_object_navigation(
    layout,
    context,
    meta_obj,
    rig_obj,
    target_obj,
    target_mode="POSE",
    target_owner=None,
    target_property="",
    actions=(),
):
    active = _m_pairing.get_context_armature(context)
    if actions and _compact(context):
        draw_retarget_object_navigation(layout, context, meta_obj, rig_obj, target_obj,
                                        target_mode, target_owner, target_property)
        _compact_actions(layout, actions)
        return
    if actions:
        guide, action_fraction = _m_retarget.retarget_header_guide(context)
        header = layout.split(factor=guide, align=True)
    else:
        header = layout.row(align=True)
    object_container = header.row(align=True)
    object_container.alignment = "LEFT" if actions else "EXPAND"
    object_column = object_container.column(align=True)

    def navigation_action(row, role, obj, mode="POSE", text="", icon="OUTLINER_OB_ARMATURE", enabled=True):
        action = row.row(align=True)
        action.enabled = enabled and obj is not None and _m_pairing.object_is_scene_linked(
            obj,
            context.scene,
        )
        if context.mode == "OBJECT":
            operator = action.operator(
                "shot_rig.go_to_retarget_object",
                text=text,
                translate=False,
                icon=icon,
                depress=active == obj,
            )
            operator.target = role
            if role == "TARGET":
                operator.target_mode = mode
        else:
            operator = action.operator(
                "shot_rig.switch_retarget_rig",
                text=text,
                translate=False,
                icon=icon,
                depress=active == obj,
            )
            operator.destination = role
            if role == "TARGET":
                operator.target_mode = mode

    def navigation_row(role, obj, role_icon, mode="POSE"):
        row = object_column.row(align=True)
        show_action = context.mode == "OBJECT" or active != obj
        navigation_action(row, role, obj, mode, text=obj.name if obj else _m_localization.interface("Missing {role}", role=role),
                          icon=role_icon, enabled=show_action)

    navigation_row("META", meta_obj, "POSE_HLT", "EDIT")
    navigation_row("RIG", rig_obj, "ARMATURE_DATA", "POSE")

    if actions:
        action_grid = header.split(factor=action_fraction, align=True)
        draw_retarget_header_actions(action_grid, actions)

    target_width = max(getattr(context.region, "width", 800), 1)
    target_row = layout.split(
        factor=min(0.35, max(0.01, 100.0 * context.preferences.system.ui_scale / target_width)),
        align=True,
    )
    target_navigation = target_row.row(align=True)
    target_navigation.alignment = "LEFT"
    navigation_action(target_navigation, "TARGET", target_obj, target_mode,
                      text="TARGET", icon="OUTLINER_OB_ARMATURE",
                      enabled=context.mode == "OBJECT" or active in {meta_obj, rig_obj})
    target_fields = target_row.row(align=True)
    if target_owner is not None and target_property:
        target_fields.prop(target_owner, target_property, text="")
    else:
        target_fields.label(
            text=(
                target_obj.name
                if target_obj is not None
                else "Not assigned"
            ),
            icon="OUTLINER_OB_ARMATURE",
        )
    if context.mode != "OBJECT" and active in {meta_obj, rig_obj}:
        mode_actions = (layout.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
                        if _compact(context) else target_fields.row(align=True))
        navigation_action(
            mode_actions,
            "TARGET",
            target_obj,
            "EDIT",
            text="Edit",
            icon="EDITMODE_HLT",
        )
        navigation_action(
            mode_actions,
            "TARGET",
            target_obj,
            "POSE",
            text="Pose",
            icon="POSE_HLT",
        )

def draw_mapping_set_tools(layout, owner, kind, editable):
    prefix = "orientation" if kind == "ORIENTATION" else "retarget"
    rules = _m_retarget.mapping_rules(owner, kind)
    clipboard = _m_common.ORIENTATION_RULE_SET_CLIPBOARD if kind == "ORIENTATION" else _m_common.RETARGET_RULE_SET_CLIPBOARD
    tools = layout.row(align=True)
    tools.enabled = editable
    all_enabled = bool(rules) and all(rule.enabled for rule in rules)
    toggle = tools.operator("shot_rig.set_all_blocks_enabled", text="", emboss=False,
                            icon="CHECKBOX_HLT" if all_enabled else "CHECKBOX_DEHLT")
    toggle.target, toggle.enabled = kind, not all_enabled
    caption = "Orientation Blocks ({count})" if kind == "ORIENTATION" else "Retarget Blocks ({count})"
    tools.label(text=_m_localization.interface(caption, count=len(rules)), translate=False)
    tools.operator(f"shot_rig.copy_{prefix}_set", text="", icon="DUPLICATE")
    paste = tools.row(align=True)
    paste.alignment = "CENTER"
    paste.enabled = bool(clipboard.get("blocks")) if kind == "ORIENTATION" else clipboard.get("blocks") is not None
    paste.operator(f"shot_rig.paste_{prefix}_set", text="", icon="PASTEDOWN")
    tools.separator(factor=0.6)
    add = tools.row(align=True)
    add.ui_units_x = 2.0
    add.alignment = "CENTER"
    add.operator(f"shot_rig.add_{prefix}_rule", text="", icon="ADD")

def draw_mapping_rule_controls(list_row, owner, kind, editable):
    prefix = "orientation" if kind == "ORIENTATION" else "retarget"
    rules = _m_retarget.mapping_rules(owner, kind)
    index = getattr(owner, _m_retarget.mapping_index_property(kind))
    has_active = 0 <= index < len(rules)
    clipboard = _m_common.ORIENTATION_RULE_CLIPBOARD if kind == "ORIENTATION" else _m_common.RETARGET_RULE_CLIPBOARD
    controls = list_row.column(align=True)
    controls.ui_units_x = 2.0
    controls.enabled = editable
    for action, icon in (("copy", "DUPLICATE"), ("paste", "PASTEDOWN")):
        row = controls.row(align=True)
        row.alignment = "CENTER"
        row.enabled = has_active
        if action == "paste":
            row.enabled = has_active and (isinstance(clipboard.get("values"), dict)
                if kind == "ORIENTATION" else clipboard.get("values") is not None)
        row.operator(f"shot_rig.{action}_{prefix}_rule", text="", icon=icon)
    controls.separator()
    for direction, icon in (("UP", "TRIA_UP"), ("DOWN", "TRIA_DOWN")):
        row = controls.row(align=True)
        row.alignment = "CENTER"
        row.enabled = has_active and (index > 0 if direction == "UP" else index < len(rules) - 1)
        move = row.operator(f"shot_rig.move_block_{direction.lower()}", text="", icon=icon)
        move.kind = kind
    controls.separator()
    remove = controls.row(align=True)
    remove.alignment = "CENTER"
    remove.enabled = has_active
    remove.operator(f"shot_rig.remove_{prefix}_rule", text="", icon="X").index = index
    return index, has_active

def draw_orientation_retargeting(
    layout,
    context,
    meta_obj,
    show_info=True,
):
    body = layout.column()
    body.use_property_decorate = False
    body.enabled = _m_common.id_data_is_editable(meta_obj)
    rig_obj, target_obj = _m_retarget.retarget_object_navigation_pair(
        context,
        orientation_meta=meta_obj,
    )
    target_obj = meta_obj.shot_rig_orientation_target
    rules_editable = context.mode in {"OBJECT", "EDIT_ARMATURE"}
    rules = meta_obj.shot_rig_orientation_rules
    draw_retarget_object_navigation(
        body,
        context,
        meta_obj,
        rig_obj,
        target_obj,
        target_mode="EDIT",
        target_owner=meta_obj,
        target_property="shot_rig_orientation_target",
        actions=(
            ("shot_rig.auto_orientation_rules", "Auto Orientation", "CONSTRAINT_BONE",
             rules_editable and target_obj is not None),
            ("shot_rig.normalize_meta_orientation", "Normalize", "DRIVER_ROTATIONAL_DIFFERENCE",
             rules_editable and target_obj is not None and any(rule.enabled for rule in rules)),
        ),
    )
    draw_mapping_set_tools(body, meta_obj, "ORIENTATION", rules_editable)
    _m_retarget.draw_mapping_collections(body, meta_obj, "ORIENTATION")

    list_row = body.row()
    list_row.template_list(
        "SHOTRIG_UL_orientation_rules",
        "",
        meta_obj,
        "shot_rig_orientation_rules",
        meta_obj,
        "shot_rig_orientation_active_index",
        item_dyntip_propname="owner_bone",
        rows=6,
        maxrows=14,
    )
    index, has_active = draw_mapping_rule_controls(list_row, meta_obj, "ORIENTATION", rules_editable)

    if has_active:
        rule = rules[index]
        fields = body.box()
        fields.enabled = rules_editable
        fields.prop_search(
            rule,
            "owner_bone",
            meta_obj.data,
            "bones",
            text="META",
        )
        target_obj = meta_obj.shot_rig_orientation_target
        if target_obj is not None:
            fields.prop_search(
                rule,
                "target_bone",
                target_obj.data,
                "bones",
                text="TARGET",
            )
        else:
            fields.prop(rule, "target_bone", text="TARGET")

    if not show_info:
        return

    status_box = body.box()
    status_header = status_box.row(align=True)
    status_header.prop(
        meta_obj,
        "shot_rig_retarget_messages_collapsed",
        text="Info",
        icon=_m_common.info_disclosure_icon(meta_obj.shot_rig_retarget_messages_collapsed),
        emboss=False,
    )
    status_header.operator(
        "shot_rig.copy_retarget_status",
        text="",
        icon="DUPLICATE",
    )
    status_header.operator(
        "shot_rig.clear_retarget_status",
        text="",
        icon="TRASH",
    )
    status_box.alert = meta_obj.shot_rig_retarget_status_is_error
    if not meta_obj.shot_rig_retarget_messages_collapsed:
        if meta_obj.shot_rig_retarget_status_message:
            _m_common.draw_wrapped_ui_text(
                status_box,
                context,
                meta_obj.shot_rig_retarget_status_message,
                info_status=True,
                severity=(
                    "ERROR"
                    if meta_obj.shot_rig_retarget_status_is_error
                    else "INFO"
                ),
            )
        else:
            if meta_obj.shot_rig_orientation_target is None:
                _m_common.draw_wrapped_ui_text(
                    status_box,
                    context,
                    (
                        "TARGET is not assigned. Choose a TARGET armature, "
                        "then use Auto or create Orientation Blocks manually."
                    ),
                    severity="WARNING",
                )
            else:
                status_box.label(
                    text=(
                        "Edit Mode controls orientation; Object Mode is an "
                        "overview."
                    ),
                    icon="INFO",
                )

def draw_retarget_bake(layout, rig_obj, width=640):
    buttons = []
    if _m_storage.rig_has_runtime_rules(rig_obj):
        buttons.extend(("shot_rig.bake_current_pose_to_system", system, system)
                       for system in ("FK", "IK", "SPL")
                       if _m_posing.control_bake_group_exists(rig_obj, system))
        buttons.extend(("shot_rig.bake_control_group", group, label)
                       for group, label in (("TGT", "CTRL"), ("TWEAK_BB", "Tweak & BB"))
                       if _m_posing.control_bake_group_exists(rig_obj, group))

    box = layout.box()
    box.label(text="RIG Controls Bake" if buttons else "Retarget Bake", text_ctxt=_m_localization.CONTEXT)
    compact = width < 520
    line = box if compact else box.split(factor=0.49, align=True)
    split = line.split(factor=0.5 if compact else 0.67, align=True)
    split.prop(rig_obj, "shot_rig_retarget_only_selected", text="Only Selected", text_ctxt=_m_localization.CONTEXT)
    split.prop(rig_obj, "shot_rig_sync_length", text="Sync Length", text_ctxt=_m_localization.CONTEXT)
    controls = line.row(align=True)
    settings = controls.split(factor=0.5, align=True)
    bounds = _m_retarget.bake_bounds(rig_obj) if rig_obj.shot_rig_sync_length else None
    for i, label in enumerate(("Start", "End")):
        if bounds:
            settings.label(text=f"{_m_localization.interface(label)}: {bounds[i]}", translate=False)
        else:
            settings.prop(rig_obj, "shot_rig_retarget_frame_" + label.lower(), text=label, text_ctxt=_m_localization.CONTEXT)
    controls.operator("shot_rig.sync_bake_range", text="", icon="FILE_REFRESH")
    if buttons:
        draw_control_buttons(box, buttons)
    if _m_storage.rig_has_runtime_rules(rig_obj) and any(
        bone.use_deform and bone.name.startswith(_m_common.DEF_PREFIX) for bone in rig_obj.data.bones
    ):
        box = layout.box()
        try:
            selected = _m_export_slots.preview_slot(rig_obj)
        except ValueError:
            selected = None  # The operator reports an ambiguous or missing Slot.
        header = box.row(align=True)
        header.label(text="EXPORT Preview", text_ctxt=_m_localization.CONTEXT)
        if selected and rig_obj.shot_rig_sync_length:
            export_bounds = _m_retarget.slot_bounds(rig_obj.shot_rig_export_action, selected)
            if export_bounds:
                header.label(text=f"{export_bounds[0]} – {export_bounds[1]}", translate=False)
        export = box if width < 390 else box.split(factor=0.5, align=True)
        export.operator("shot_rig.prepare_export_rig", text="Add EXPORT", text_ctxt=_m_localization.CONTEXT)
        export.operator("shot_rig.add_export_action", text="Add Animation to EXPORT", text_ctxt=_m_localization.CONTEXT)
        fields = box if compact else box.split(factor=0.5, align=True)
        fields.prop(rig_obj, "shot_rig_export_target", text="", placeholder="EXPORT")
        source = fields.split(factor=0.5, align=True)
        source.prop(rig_obj, "shot_rig_export_action", text="", placeholder="Action")
        slot = source.row(align=True)
        slot.enabled = bool(rig_obj.shot_rig_export_action or rig_obj.shot_rig_export_slot)
        slot.prop(rig_obj, "shot_rig_export_slot", text="", icon="ACTION_SLOT",
                  placeholder=selected.name_display if selected else "Slot", translate=False)
        box.prop(rig_obj, "shot_rig_export_shape_corrections",
                 text=_m_common.EXPORT_MESH_CORRECTION_LABEL, text_ctxt=_m_localization.CONTEXT)
        box.prop(rig_obj, "shot_rig_apply_modifiers")
        box.prop(rig_obj, "shot_rig_preserve_modifier_settings")


def draw_control_buttons(box, buttons):
    # Keep incomplete rows full-width instead of leaving an empty cell.
    columns = 2 if len(buttons) == 4 else 3
    for i, (operator, value, label) in enumerate(buttons):
        if i % columns == 0:
            grid = box.grid_flow(row_major=True, columns=min(columns, len(buttons)-i), even_columns=True, align=True)
        entry = grid.operator(operator, text=label, text_ctxt=_m_localization.CONTEXT, icon="ACTION")
        if operator == "shot_rig.bake_current_pose_to_system":
            entry.target_system = value
            entry.rule_index = -1
        else:
            entry.control_group = value


def draw_retargeting(
    layout,
    context,
    rig_obj,
    show_header=True,
    show_info=True,
):
    body = layout.column()
    if hasattr(body, "context_pointer_set"):
        body.context_pointer_set("shot_rig_retarget_scope", rig_obj)
    body.use_property_decorate = False
    body.enabled = _m_common.id_data_is_editable(rig_obj)
    active = _m_pairing.get_context_armature(context)
    target = rig_obj.shot_rig_retarget_target
    show_bake = context.mode in {"OBJECT", "POSE"} and active == rig_obj
    rules_editable = context.mode in {"OBJECT", "POSE"}
    actions = (
        ("shot_rig.auto_retarget_rules", "Auto Retarget", "CONSTRAINT_BONE",
         rules_editable and target is not None),
        ("shot_rig.bake_retarget_animation", "Bake Retarget", "ACTION", show_bake),
    )
    if show_header:
        meta_obj, _paired_rig = _m_pairing.rig_pair_for_object(
            rig_obj,
            repair=False,
        )
        draw_retarget_object_navigation(
            body,
            context,
            meta_obj,
            rig_obj,
            target,
            target_mode="POSE",
            target_owner=rig_obj,
            target_property="shot_rig_retarget_target",
            actions=actions,
        )
    elif _compact(context):
        _compact_actions(body, actions)
    else:
        guide, action_fraction = _m_retarget.retarget_header_guide(context)
        action_header = body.split(factor=guide, align=True)
        action_header.column(align=True)
        draw_retarget_header_actions(action_header.split(factor=action_fraction, align=True), actions)
    draw_mapping_set_tools(body, rig_obj, "RETARGET", rules_editable)
    _m_retarget.draw_mapping_collections(body, rig_obj, "RETARGET")

    list_row = body.row()
    list_row.template_list(
        "SHOTRIG_UL_retarget_rules",
        "",
        rig_obj,
        "shot_rig_retarget_rules",
        rig_obj,
        "shot_rig_retarget_active_index",
        item_dyntip_propname="owner_bone",
        rows=6,
        maxrows=14,
    )
    index, has_active = draw_mapping_rule_controls(list_row, rig_obj, "RETARGET", rules_editable)

    if has_active:
        rule_details = body.column()
        rule_details.enabled = rules_editable
        draw_retarget_rule(
            rule_details,
            context,
            rig_obj,
            rig_obj.shot_rig_retarget_rules[index],
        )

    if show_bake:
        draw_retarget_bake(body, rig_obj, getattr(context.region, "width", 640) / context.preferences.system.ui_scale)
    if not show_info:
        return
    status_box = layout.box()
    status_header = status_box.row(align=True)
    status_header.prop(
        rig_obj,
        "shot_rig_retarget_messages_collapsed",
        text="Info",
        icon=_m_common.info_disclosure_icon(rig_obj.shot_rig_retarget_messages_collapsed),
        emboss=False,
    )
    status_header.operator(
        "shot_rig.copy_retarget_status",
        text="",
        icon="DUPLICATE",
    )
    status_header.operator(
        "shot_rig.clear_retarget_status",
        text="",
        icon="TRASH",
    )
    status_box.alert = rig_obj.shot_rig_retarget_status_is_error
    if not rig_obj.shot_rig_retarget_messages_collapsed:
        status_content = status_box.split(factor=0.5, align=False)
        message_column = status_content.column(align=True)
        statistics_column = status_content.column(align=True)
        if rig_obj.shot_rig_retarget_status_message:
            _m_common.draw_wrapped_ui_text(
                message_column,
                context,
                rig_obj.shot_rig_retarget_status_message,
                info_status=True,
                width_fraction=0.46,
                severity=(
                    "ERROR"
                    if rig_obj.shot_rig_retarget_status_is_error
                    else "INFO"
                ),
            )
        else:
            if rig_obj.shot_rig_retarget_target is None:
                _m_common.draw_wrapped_ui_text(
                    message_column,
                    context,
                    (
                        "TARGET is not assigned. Choose an animated TARGET "
                        "armature before configuring Retarget Blocks."
                    ),
                    width_fraction=0.46,
                    severity="WARNING",
                )
            else:
                message_column.label(
                    text=(
                        "Pose Mode controls retargeting; Object Mode is an "
                        "overview."
                    ),
                    icon="INFO",
                )
        _m_retarget.draw_retargeting_statistics(
            statistics_column,
            _m_retarget.retargeting_statistics(rig_obj),
        )

def draw_combined_retarget_info(layout, context, meta_obj, rig_obj):
    status_box = layout.box()
    status_header = status_box.row(align=True)
    has_error = bool(
        meta_obj.shot_rig_retarget_status_is_error
        or rig_obj.shot_rig_retarget_status_is_error
    )
    status_header.prop(
        meta_obj,
        "shot_rig_retarget_messages_collapsed",
        text="Info",
        icon=_m_common.info_disclosure_icon(meta_obj.shot_rig_retarget_messages_collapsed),
        emboss=False,
    )
    status_header.operator(
        "shot_rig.copy_retarget_status",
        text="",
        icon="DUPLICATE",
    )
    status_header.operator(
        "shot_rig.clear_retarget_status",
        text="",
        icon="TRASH",
    )
    status_box.alert = has_error
    if meta_obj.shot_rig_retarget_messages_collapsed:
        return
    content = status_box.split(factor=0.58, align=False)
    messages = content.column(align=True)
    statistics = content.column(align=True)
    orientation_message = meta_obj.shot_rig_retarget_status_message
    retarget_message = rig_obj.shot_rig_retarget_status_message
    if orientation_message:
        messages.label(text="Orientation:", icon="EDITMODE_HLT")
        _m_common.draw_wrapped_ui_text(
            messages,
            context,
            orientation_message,
            width_fraction=0.54,
            info_status=True,
            severity=(
                "ERROR"
                if meta_obj.shot_rig_retarget_status_is_error
                else "INFO"
            ),
        )
    if retarget_message:
        messages.label(text="Retarget:", icon="POSE_HLT")
        _m_common.draw_wrapped_ui_text(
            messages,
            context,
            retarget_message,
            width_fraction=0.54,
            info_status=True,
            severity=(
                "ERROR"
                if rig_obj.shot_rig_retarget_status_is_error
                else "INFO"
            ),
        )
    if not orientation_message and not retarget_message:
        messages.label(text="TARGET overview.", icon="INFO")
    messages.label(
        text="Edit Mode: Orientation Blocks · Pose Mode: Retarget Blocks.",
        icon="INFO",
    )
    _m_retarget.draw_retargeting_statistics(
        statistics,
        _m_retarget.retargeting_statistics(rig_obj),
    )


# Runtime dependencies are imported after definitions to break import cycles.
from . import common as _m_common
from . import export_slots as _m_export_slots
from . import pairing as _m_pairing
from . import posing as _m_posing
from . import retarget as _m_retarget
from . import storage as _m_storage

from .common import bl_info
from . import localization as _m_localization
