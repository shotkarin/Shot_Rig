# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig panels."""

import bpy

class SHOTRIG_PT_main(bpy.types.Panel):
    bl_label = "Shot_Rig"
    bl_idname = "SHOTRIG_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Shot_Rig"

    def draw(self, context):
        layout = self.layout
        props = _m_common.get_props(context)
        if _m_mechanics.generation_running():
            box = layout.box()
            box.label(text="Info", icon="INFO")
            _m_mechanics.draw_generation_progress(box, context)
            return
        if hasattr(layout, "context_pointer_set"):
            layout.context_pointer_set("shot_rig_main_scope", props)
        if _m_pairing.has_ambiguous_shot_rig_selection(context):
            box = layout.box()
            box.label(text="Multiple META/RIG pairs selected", icon="INFO")
            box.label(text="Shot_Rig pair controls are paused.")
            box.label(text="Keep one pair active to edit its settings.")
            return
        active = _m_pairing.get_context_armature(context)
        has_pair = _m_visibility.pair_is_ready(props)
        stored_meta = props.meta_object
        stored_rig = props.rig_object
        meta_available = _m_pairing.object_is_scene_linked(stored_meta, context.scene)
        rig_available = _m_pairing.object_is_scene_linked(stored_rig, context.scene)
        active_is_meta = meta_available and active == stored_meta
        runtime_rig = _m_pairing.active_runtime_rig(context)
        panel_rig = runtime_rig or (stored_rig if rig_available else None)
        active_is_rig = active == panel_rig
        active_is_external_armature = active is not None and not active_is_meta and not active_is_rig
        meta_missing = not meta_available and panel_rig is not None
        rig_missing = meta_available and not rig_available
        show_bone_blocks = (
            context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}
            and active_is_meta
            and _m_storage.bone_rules_loaded_for_meta(props, active)
        )

        # Scene properties remember the last active META/RIG pair. They must
        # not leak that unrelated pair into the panel of a newly selected,
        # unpaired Armature object.
        if context.mode == "OBJECT" and active_is_external_armature:
            row = layout.row()
            row.enabled = active is not None and active.type == "ARMATURE"
            row.operator(
                "shot_rig.new_rig",
                text="New",
                icon="OUTLINER_OB_ARMATURE",
            )
            return

        expected_meta_name = (
            str(panel_rig.get("shot_rig_source", ""))
            if meta_missing
            else ""
        )
        expected_rig_name = (
            str(props.meta_object.get("shot_rig_target", ""))
            if rig_missing
            else ""
        )
        # The object names themselves are the navigation buttons. Keep the
        # existing mode-specific operators (including driver/skin swapping).
        show_generation = rig_missing or (
            context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"} and active_is_meta
        )
        # Reserve a compact, fixed-width generation group around the panel's
        # center. Reuse its left guide below for the Collection Block caption.
        ui_scale = max(context.preferences.system.ui_scale, 0.1)
        header_width = max(getattr(context.region, "width", 800) / ui_scale - 40.0, 1.0)
        generate_width = 6.5 * 20.0
        header_guide_fraction = max(0.15, min(0.48, 0.5 - generate_width / (2.0 * header_width)))
        header = (layout.split(factor=header_guide_fraction, align=True)
                  if show_generation else layout.row(align=True))
        object_container = header.row(align=True)
        object_container.alignment = "LEFT"
        object_column = object_container.column(align=True)
        for target, title, missing, is_active, other_active, icon in (
            ("META", stored_meta.name if meta_available else
             _m_localization.interface("Missing META ({name})", name=expected_meta_name or _m_localization.interface("unknown")),
             meta_missing, active_is_meta, active_is_rig, "POSE_HLT"),
            ("RIG", panel_rig.name if panel_rig else
             _m_localization.interface("Missing RIG ({name})", name=expected_rig_name or _m_localization.interface("not generated")),
             rig_missing, active_is_rig, active_is_meta, "ARMATURE_DATA"),
        ):
            object_row = object_column.row(align=True)
            object_row.alignment = "EXPAND"
            if target == "META" and meta_missing:
                object_row.enabled = _m_pairing.meta_can_be_restored(props, panel_rig)
                object_row.operator("shot_rig.restore_meta", text=title, icon="RECOVER_LAST", translate=False)
            elif context.mode == "OBJECT" and has_pair and not active_is_external_armature:
                operator = object_row.operator("shot_rig.go_to_pair_object", text=title,
                                               icon=icon, depress=is_active, translate=False)
                operator.target = target
            elif context.mode in {"EDIT_ARMATURE", "POSE"} and has_pair and other_active:
                object_row.operator("shot_rig.switch_object", text=title, icon=icon, translate=False)
            else:
                object_row.enabled = False
                operator = object_row.operator("shot_rig.go_to_pair_object", text=title,
                                               icon="ERROR" if missing else icon,
                                               depress=is_active, translate=False)
                operator.target = target
        if show_generation:
            generation_row = header.split(
                factor=min(0.95, generate_width / (header_width * (1.0 - header_guide_fraction))),
                align=True,
            )
            generate_group = generation_row.row(align=True)
            generate_group.alignment = "LEFT"
            generate_group.scale_y = 2.0
            generate_label = generate_group.row(align=True)
            generate_label.ui_units_x = 4.5
            generate_label.alignment = "LEFT"
            generate_label.label(text="Generate RIG")
            generate_button = generate_group.row(align=True)
            generate_button.ui_units_x = 2.0
            generate_button.scale_x = 2.0
            generate_button.alignment = "EXPAND"
            generate_button.operator_context = "INVOKE_DEFAULT"
            generate_button.operator("shot_rig.generate", text="", icon="MOD_BUILD")
            if not rig_missing and panel_rig is not None:
                regenerate_row = generation_row.row(align=True)
                regenerate_row.alignment = "RIGHT"
                regenerate_row.scale_y = 2.0
                regenerate_row.enabled = _m_common.FAST_RIG_CACHE_KEY in panel_rig and _m_generation.rig_has_ik_calibration_cache(panel_rig)
                regenerate_label = regenerate_row.row(align=True)
                regenerate_label.alignment = "RIGHT"
                regenerate_label.label(text="Regenerate RIG")
                regenerate_button = regenerate_row.row(align=True)
                regenerate_button.ui_units_x = 2.0
                regenerate_button.scale_x = 2.0
                regenerate_button.alignment = "EXPAND"
                regenerate_button.operator_context = "INVOKE_DEFAULT"
                regenerate = regenerate_button.operator(
                    'shot_rig.generate', text='', icon='FILE_REFRESH',
                )
                regenerate.reuse_ik_angles = True
            else:
                generation_row.column(align=True)
            if active_is_meta and _m_animation.hips_source(stored_meta):
                layout.prop(stored_meta, "shot_rig_hips_to_root")
        layout.separator()

        if (
            has_pair
            and active_is_rig
            and active in {props.meta_object, props.rig_object}
            and panel_rig is not None
        ):
            _m_generated_ui.draw_generated_rig_visibility(layout, panel_rig)

        if context.mode == "OBJECT":
            if rig_missing:
                layout.label(
                    text="Generated RIG was removed. Generate it again.",
                    icon="INFO",
                )
            elif meta_missing:
                layout.label(
                    text="META was removed. Restore it from this RIG.",
                    icon="INFO",
                )
                if not _m_pairing.meta_can_be_restored(props, panel_rig):
                    layout.label(
                        text="No recovery copy in this older RIG.",
                        icon="ERROR",
                    )
            elif has_pair and not active_is_external_armature:
                pass
            else:
                row = layout.row()
                row.enabled = (
                    active is not None
                    and active.type == "ARMATURE"
                )
                row.operator(
                    "shot_rig.new_rig",
                    text="New",
                    icon="OUTLINER_OB_ARMATURE",
                )
                if active is None:
                    layout.label(text="Select Armature object.")
        elif rig_missing:
            layout.label(
                text="Generated RIG was removed. Generate it again.",
                icon="INFO",
            )
        elif meta_missing:
            layout.label(
                text="META was removed. Restore it from this RIG.",
                icon="INFO",
            )
            if not _m_pairing.meta_can_be_restored(props, panel_rig):
                layout.label(
                    text="No recovery copy in this older RIG.",
                    icon="ERROR",
                )
        elif has_pair and not active_is_external_armature:
            pass
        else:
            row = layout.row()
            row.enabled = active is not None and context.mode in {"OBJECT", "EDIT_ARMATURE"}
            row.operator(
                "shot_rig.new_rig",
                text="New",
                icon="OUTLINER_OB_ARMATURE",
            )

            if active is None:
                layout.label(text="Select Armature object.")

        if show_bone_blocks:
            layout.separator()
            bone_blocks_editable = context.mode in {
                "OBJECT",
                "EDIT_ARMATURE",
                "POSE",
            }
            active_bone_name = _m_blocks.active_edit_bone_name(context)
            # Use the generation label's left guide, not an independent split.
            blocks_header = layout.split(factor=header_guide_fraction, align=True)
            blocks_header.enabled = bone_blocks_editable
            block_count_row = blocks_header.row(align=True)
            block_count_row.alignment = "LEFT"
            all_bone_blocks_enabled = bool(props.bone_rules) and all(
                rule.local_enabled for rule in props.bone_rules
            )
            toggle_all = block_count_row.operator(
                "shot_rig.set_all_blocks_enabled",
                text="",
                icon=(
                    "CHECKBOX_HLT"
                    if all_bone_blocks_enabled
                    else "CHECKBOX_DEHLT"
                ),
                emboss=False,
            )
            toggle_all.target = "BONE"
            toggle_all.enabled = not all_bone_blocks_enabled
            block_count = sum(not rule.is_collection_block for rule in props.bone_rules)
            block_count_row.label(text=_m_localization.interface("Bone Blocks ({count})", count=block_count), translate=False)
            row = blocks_header.row(align=True)
            destination_row = row.row(align=True)
            destination_caption = destination_row.row(align=True)
            destination_caption.ui_units_x = 4.8
            destination_caption.alignment = "LEFT"
            destination_caption.label(text="Collection Block:")
            destination_label = " "
            if 0 <= props.active_rule_index < len(props.bone_rules):
                selected = props.bone_rules[props.active_rule_index]
                ancestors = _m_blocks.collection_block_ancestors(selected, props.bone_rules)
                destination_label = ": ".join(item.collection_title for item in reversed(ancestors)) or " "
            destination_menu = destination_row.row(align=True)
            destination_menu.enabled = bool(_m_blocks.collection_block_move_destinations(props))
            destination_menu.menu("SHOTRIG_MT_collection_destination", text=destination_label, translate=False)
            header_actions = row.row(align=True)
            header_actions.alignment = "RIGHT"
            header_actions.operator("shot_rig.add_collection_block", text="", icon="COLLECTION_NEW")
            header_actions.separator(factor=0.6)
            header_actions.operator(
                "shot_rig.copy_bone_rule_set",
                text="",
                icon="DUPLICATE",
            )
            paste_all_row = header_actions.row(align=True)
            paste_all_row.alignment = "CENTER"
            paste_all_row.enabled = bool(
                _m_common.BONE_RULE_SET_CLIPBOARD.get("blocks")
            )
            paste_all_row.operator(
                "shot_rig.paste_bone_rule_set",
                text="",
                icon="PASTEDOWN",
            )
            header_actions.separator(factor=0.6)
            add_row = row.row(align=True)
            # Match the two-button toolbar below, but keep the single ADD
            # button at its native width and centered on the same axis.
            add_row.ui_units_x = 2.0
            add_row.alignment = "CENTER"
            add_row.operator("shot_rig.add_bone_rule", text="", icon="ADD")
            if not props.bone_rules:
                layout.label(text="Add active META bone.")
            else:
                list_row = layout.row()
                list_column = list_row.column(align=True)
                list_column.template_list(
                    "SHOTRIG_UL_bone_rules",
                    "",
                    props,
                    "bone_rules",
                    props,
                    "active_rule_index",
                    item_dyntip_propname="row_tooltip",
                    rows=8,
                    maxrows=16,
                )

                controls = list_row.column(align=True)
                controls.ui_units_x = 2.0
                controls.enabled = bone_blocks_editable
                active_index = props.active_rule_index
                has_active_rule = (
                    0 <= active_index < len(props.bone_rules)
                )

                copy_row = controls.row(align=True)
                copy_row.alignment = "CENTER"
                copy_row.enabled = has_active_rule
                copy_block = copy_row.operator(
                    "shot_rig.copy_bone_rule",
                    text="",
                    icon="DUPLICATE",
                )
                copy_block.index = active_index
                copy_block.rule_uid = (
                    props.bone_rules[active_index].bone_uid
                    if has_active_rule
                    else ""
                )

                paste_row = controls.row(align=True)
                paste_row.alignment = "CENTER"
                paste_row.operator(
                    "shot_rig.paste_copied_bone_rule",
                    text="",
                    icon="PASTEDOWN",
                )

                controls.separator()

                for move_group in (
                    (("LEFT", "TRIA_LEFT"), ("RIGHT", "TRIA_RIGHT")),
                    (("UP", "TRIA_UP"),),
                    (("DOWN", "TRIA_DOWN"),),
                ):
                    direction_row = controls.row(align=True)
                    direction_row.alignment = "CENTER"
                    for direction, icon in move_group:
                        move_cell = direction_row.row(align=True)
                        move_cell.alignment = "CENTER"
                        move_cell.enabled = (
                            not _m_common.IS_UNDOING_SHOT_RIG
                            and _m_blocks.bone_block_move_plan(props.bone_rules, active_index, direction) is not None
                        )
                        move = move_cell.operator(f"shot_rig.move_block_{direction.lower()}", text="", icon=icon)
                        move.index = active_index

                controls.separator()

                remove_row = controls.row(align=True)
                remove_row.alignment = "CENTER"
                folder_selected = has_active_rule and props.bone_rules[active_index].is_collection_block
                dissolve_cell = remove_row.row(align=True)
                dissolve_cell.enabled = folder_selected
                dissolve = dissolve_cell.operator("shot_rig.dissolve", text="", icon=_m_blocks.COLLECTION_DISSOLVE_ICON)
                dissolve.index = active_index
                remove_cell = remove_row.row(align=True)
                remove_cell.enabled = has_active_rule
                remove = remove_cell.operator("shot_rig.remove_block", text="", icon="X")
                remove.index = active_index

                if has_active_rule:
                    rule_details = layout.column()
                    rule_details.enabled = bone_blocks_editable
                    previous = _m_common.SHAPE_ENUM_BATCH_CACHE
                    _m_common.SHAPE_ENUM_BATCH_CACHE = {}
                    try:
                        _m_posing.draw_active_bone_rule(
                            rule_details, context, props, props.bone_rules[active_index],
                        )
                    finally:
                        _m_common.SHAPE_ENUM_BATCH_CACHE = previous

        rig_matches_meta = (
            active_is_rig
            and panel_rig is not None
            and (
                _m_storage.rig_has_runtime_rules(panel_rig)
                or _m_pairing.source_meta_for_rig(panel_rig)
                == props.meta_object
            )
        )
        if rig_matches_meta and context.mode in {
            "OBJECT",
            "EDIT_ARMATURE",
            "POSE",
        }:
            layout.separator()
            layout.label(text="Generated RIG")
            if context.mode in {"OBJECT", "EDIT_ARMATURE"}:
                _m_generated_ui.draw_generated_rig_object_preview(layout, props, panel_rig)
            elif context.mode == "POSE":
                key_controls_row = layout.split(factor=0.5, align=True)
                key_controls_row.operator(
                    "shot_rig.key_controls",
                    text="Insert Key",
                    text_ctxt=_m_localization.CONTEXT,
                    icon="KEY_HLT",
                )
                key_controls_row.operator(
                    "shot_rig.delete_control_keys",
                    text="Delete Key",
                    text_ctxt=_m_localization.CONTEXT,
                    icon="KEY_DEHLT",
                )
                _m_generated_ui.draw_generated_ui_tree(layout, context, props, panel_rig)
        layout.separator()
        status_box = layout.box()
        status_header = status_box.row(align=True)
        status_severity = getattr(props, "status_severity", "INFO")
        status_header.prop(
            props,
            "messages_collapsed",
            text="Info",
            icon=_m_common.info_disclosure_icon(props.messages_collapsed),
            emboss=False,
        )
        status_header.operator(
            "shot_rig.copy_status",
            text="",
            icon="DUPLICATE",
        )
        status_header.operator("shot_rig.clear_status", text="", icon="TRASH")
        status_box.alert = status_severity == "ERROR"
        if not props.messages_collapsed:
            _m_mechanics.draw_generation_progress(status_box, context)
            status_content = status_box.split(factor=0.5, align=False)
            message_column = status_content.column(align=True)
            statistics_column = status_content.column(align=True)
            if props.status_message:
                _m_common.draw_wrapped_ui_text(
                    message_column,
                    context,
                    props.status_message,
                    width_fraction=0.46,
                    severity=status_severity,
                    info_status=True,
                )
            else:
                message_column.label(text="No information.")
            generation_stats = _m_rig_model.cached_preview_generation_statistics(
                props.meta_object,
                props.bone_rules,
            )
            _m_rig_model.draw_generation_statistics(
                statistics_column,
                generation_stats,
            )

class SHOTRIG_PT_retargeting(bpy.types.Panel):
    bl_label = "Shot_Retarget"
    bl_idname = "SHOTRIG_PT_retargeting"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    # A separate Sidebar category is intentional. Blender's public Python API
    # exposes the active Sidebar category to keyboard events, but not the
    # rectangle of an individual panel inside one category. Keeping
    # Shot_Retarget in its own category makes the S shortcut deterministic:
    # Shot_Rig switches META/RIG, Shot_Retarget switches RIG/Target RIG.
    bl_category = "Shot_Retarget"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return _m_pairing.get_context_armature(context) is not None

    def draw(self, context):
        if _m_pairing.has_ambiguous_shot_rig_selection(context):
            box = self.layout.box()
            box.label(text="Multiple META/RIG pairs selected", icon="INFO")
            box.label(text="Shot_Retarget controls are paused.")
            box.label(text="Native multi-object editing remains available.")
            return
        meta_obj = _m_orientation.orientation_context_meta(context)
        rig_obj = _m_retarget.retarget_context_rig(context)
        active = _m_pairing.get_context_armature(context)
        if (
            context.mode == "OBJECT"
            and meta_obj is not None
            and rig_obj is not None
            and active == meta_obj.shot_rig_orientation_target
            and active == rig_obj.shot_rig_retarget_target
        ):
            _m_retarget_ui.draw_orientation_retargeting(
                self.layout,
                context,
                meta_obj,
                show_info=False,
            )
            self.layout.separator()
            _m_retarget_ui.draw_retargeting(
                self.layout,
                context,
                rig_obj,
                show_header=False,
                show_info=False,
            )
            _m_retarget_ui.draw_combined_retarget_info(
                self.layout,
                context,
                meta_obj,
                rig_obj,
            )
            return
        if meta_obj:
            _m_retarget_ui.draw_orientation_retargeting(self.layout, context, meta_obj)
            return
        if rig_obj:
            _m_retarget_ui.draw_retargeting(self.layout, context, rig_obj)
            return


# Runtime dependencies are imported after definitions to break import cycles.
from . import blocks as _m_blocks
from . import common as _m_common
from . import animation as _m_animation
from . import generated_ui as _m_generated_ui
from . import generation as _m_generation
from . import mechanics as _m_mechanics
from . import orientation as _m_orientation
from . import pairing as _m_pairing
from . import posing as _m_posing
from . import retarget as _m_retarget
from . import retarget_ui as _m_retarget_ui
from . import rig_model as _m_rig_model
from . import storage as _m_storage
from . import visibility as _m_visibility

from .common import bl_info
from . import localization as _m_localization
