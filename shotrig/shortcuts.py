# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig shortcuts."""

import bpy
from . import common as _m_common

SHOT_RIG_SIDEBAR_SCOPE_BY_CATEGORY = {
    "Shot_Rig": "MAIN",
    "Shot_Retarget": "RETARGET",
}
_CLIPBOARD_ACTIONS = {"COPY", "PASTE_MIRROR"}
_CLIPBOARD_LISTS = {
    "SHOTRIG_UL_bone_rules": ("MAIN", "BONE", {"active_rule_index", "list_block_name", "collection_title"}),
    "SHOTRIG_UL_orientation_rules": ("RETARGET", "ORIENTATION", {"shot_rig_orientation_active_index", "mapping_label"}),
    "SHOTRIG_UL_retarget_rules": ("RETARGET", "RETARGET", {"shot_rig_retarget_active_index", "mapping_label"}),
}

def shot_rig_sidebar_scope_from_region(region):
    if region is None or getattr(region, "type", "") != "UI":
        return ""
    return SHOT_RIG_SIDEBAR_SCOPE_BY_CATEGORY.get(
        str(getattr(region, "active_panel_category", "")),
        "",
    )

def shot_rig_sidebar_region_under_event(context, event):
    if event is None or context.window is None:
        return None, None
    mouse_x = getattr(event, "mouse_x", -1)
    mouse_y = getattr(event, "mouse_y", -1)
    for area in context.window.screen.areas:
        if area.type != "VIEW_3D":
            continue
        for region in area.regions:
            if (
                region.type == "UI"
                and shot_rig_sidebar_scope_from_region(region)
                and region.width > 1
                and region.height > 1
                and region.x <= mouse_x < region.x + region.width
                and region.y <= mouse_y < region.y + region.height
            ):
                return area, region
    return None, None

def shortcut_is_in_shot_rig_sidebar(context, event=None):
    if not getattr(context.scene, "shot_rig_props", None):
        return False
    if (
        event is None
        and context.area
        and context.area.type == "VIEW_3D"
        and context.region
        and shot_rig_sidebar_scope_from_region(context.region)
    ):
        return True
    if event is None:
        return False
    area, region = shot_rig_sidebar_region_under_event(context, event)
    return area is not None and region is not None

def shortcut_has_meta_edit_context(context):
    if not getattr(context.scene, "shot_rig_props", None):
        return False
    props = _m_common.get_props(context)
    active = _m_pairing.get_context_armature(context)
    return bool(
        context.mode == "EDIT_ARMATURE"
        and active is not None
        and active == props.meta_object
    )

def shortcut_has_retarget_context(context):
    if context.mode not in {"OBJECT", "POSE"}:
        return False
    owner, target = _m_retarget.retarget_pair_for_context(context)
    active = _m_pairing.get_context_armature(context)
    return bool(owner is not None and active in {owner, target})

def sidebar_button_shortcut_scope(context):
    """Identify which Shot_Rig panel owns the UI item under the pointer."""
    if getattr(context, "shot_rig_retarget_scope", None) is not None:
        return "RETARGET"
    if getattr(context, "shot_rig_main_scope", None) is not None:
        return "MAIN"
    button_operator = getattr(context, "button_operator", None)
    operator_identifier = str(
        getattr(getattr(button_operator, "bl_rna", None), "identifier", "")
    ).upper()
    if operator_identifier:
        if "RETARGET" in operator_identifier:
            return "RETARGET"
        if any(
            token in operator_identifier
            for token in (
                "BONE_RULE",
                "GENERATED_UI",
                "CHAIN_SYSTEM",
                "PARENT_SWITCH",
                "TOGGLE_STRETCH",
                "SWITCH_OBJECT",
                "GENERATE",
                "NEW_RIG",
                "RESTORE_META",
                "GO_TO_PAIR",
            )
        ):
            return "MAIN"

    button_property = getattr(context, "button_prop", None)
    property_identifier = str(
        getattr(button_property, "identifier", "")
    ).lower()
    if property_identifier.startswith(("shot_rig_retarget", "shot_rig_bake")):
        return "RETARGET"

    button_pointer = getattr(context, "button_pointer", None)
    pointer_identifier = str(
        getattr(getattr(button_pointer, "bl_rna", None), "identifier", "")
    )
    if pointer_identifier == "ShotRigRetargetRule":
        return "RETARGET"
    if pointer_identifier in {"ShotRigProperties", "ShotRigBoneRule"}:
        return "MAIN"
    return ""

def resolved_sidebar_shortcut_scope(context, update_from_pointer=True):
    window = getattr(context, "window", None)
    window_key = window.as_pointer() if window else 0
    region_scope = shot_rig_sidebar_scope_from_region(
        getattr(context, "region", None)
    )
    if region_scope:
        _m_common.SIDEBAR_SHORTCUT_SCOPE_BY_WINDOW[window_key] = region_scope
        return region_scope
    pointer_scope = (
        sidebar_button_shortcut_scope(context)
        if update_from_pointer
        else ""
    )
    if pointer_scope:
        _m_common.SIDEBAR_SHORTCUT_SCOPE_BY_WINDOW[window_key] = pointer_scope
        return pointer_scope
    cached_scope = _m_common.SIDEBAR_SHORTCUT_SCOPE_BY_WINDOW.get(window_key, "")
    if cached_scope:
        return cached_scope
    owner, target = _m_retarget.retarget_pair_for_context(context)
    active = _m_pairing.get_context_armature(context)
    if active is not None and active == target and owner is not None:
        return "RETARGET"
    return "MAIN"


def sidebar_clipboard_list(context):
    """Resolve only Blender's UIList under the mouse, not cached panel focus."""
    ui_list = getattr(context, "ui_list", None)
    scope, kind, row_fields = _CLIPBOARD_LISTS.get(getattr(ui_list, "bl_idname", ""), ("", "", ()))
    if not kind or scope != shot_rig_sidebar_scope_from_region(context.region):
        return ""
    # `button_prop` is primarily provided by Blender's context menus.
    # The screen `property` context is also available for a hovered button.
    # Within a list, leave its search/filter field to Blender while permitting
    # the row selector and the names displayed in the row.
    hovered = getattr(context, "property", None)
    path = hovered[1] if hovered else ""
    button_id = getattr(getattr(context, "button_prop", None), "identifier", "")
    if any(field and field not in row_fields for field in (path.rsplit(".", 1)[-1], button_id)):
        return ""
    return kind


def shortcut_has_supported_context(context):
    if _m_pairing.has_ambiguous_shot_rig_selection(context):
        return False
    if shortcut_has_meta_edit_context(context):
        return True
    if shortcut_has_retarget_context(context):
        return True
    props = _m_common.get_props(context)
    active = _m_pairing.get_context_armature(context)
    if context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"} and active == props.meta_object and _m_storage.bone_rules_loaded_for_meta(props, active):
        return True
    active_meta, active_rig = _m_pairing.rig_pair_for_object(active, repair=False)
    if (
        active_meta is not None
        and active_rig is not None
        and active in {active_meta, active_rig}
        and context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}
    ):
        # Selection changes are reported before the periodic context timer.
        # Hotkeys must resolve that active pair immediately instead of being
        # rejected because Scene properties still point at the previous pair.
        return True
    if context.mode in {"OBJECT", "EDIT_ARMATURE"}:
        meta_obj, target_obj = _m_orientation.orientation_pair_for_context(context)
        if meta_obj is not None and active in {meta_obj, target_obj}:
            return True
    return bool(
        _m_visibility.pair_is_ready(props)
        and active in {props.meta_object, props.rig_object}
        and context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}
    )

def sidebar_hotkey_action_from_event(event):
    if getattr(event, "value", "") != "PRESS":
        return ""
    event_type = getattr(event, "type", "")
    use_ctrl = bool(getattr(event, "ctrl", False))
    use_alt = bool(getattr(event, "alt", False))
    use_shift = bool(getattr(event, "shift", False))
    if use_shift or getattr(event, "oskey", False):
        return ""
    if event_type == "H" and use_alt and not use_ctrl:
        return "COLLECTION_TOGGLE_ALL"
    if event_type == "A" and use_alt and not use_ctrl:
        return "DESELECT_BLOCKS"
    if use_alt:
        return ""
    if use_ctrl and event_type in {"UP_ARROW", "DOWN_ARROW", "LEFT_ARROW", "RIGHT_ARROW"}:
        return "MOVE_" + event_type.removesuffix("_ARROW")
    if event_type == "R" and not use_ctrl:
        return "RENAME"
    if event_type == "C" and not use_ctrl:
        return "COLLECTION_ADD"
    if event_type == "H" and not use_ctrl:
        return "COLLECTION_TOGGLE"
    if event_type == "B":
        return "ADD_COPIED" if use_ctrl else "ADD"
    if event_type == "X":
        if use_ctrl and getattr(event, "is_repeat", False):
            return ""
        return "DISSOLVE_COLLECTION" if use_ctrl else "REMOVE"
    if event_type == "C" and use_ctrl:
        return "COPY"
    if event_type == "V" and use_ctrl:
        return "PASTE_MIRROR"
    if event_type == "S" and not use_ctrl:
        return "SWITCH"
    return ""

class SHOTRIG_OT_paste_copied_bone_rule(bpy.types.Operator):
    bl_idname = "shot_rig.paste_copied_bone_rule"
    bl_label = "Paste Bone Block"
    bl_description = _m_common.sidebar_shortcut_description(
        (
            "Paste settings into a different selected Bone Block without moving it. "
            "Keep the copied Bone Block or Collection Block selected to mirror its collection path"
        ),
        "PASTE_MIRROR",
    )
    bl_options = {"INTERNAL", "UNDO"}

    @classmethod
    def poll(cls, context):
        props = getattr(context.scene, "shot_rig_props", None)
        meta = props.meta_object if props else None
        if (
            _m_common.IS_UNDOING_SHOT_RIG or _m_mechanics.generation_running()
            or context.mode not in {"OBJECT", "EDIT_ARMATURE", "POSE"}
            or not _m_common.BONE_RULE_CLIPBOARD.get("values")
            or meta is None or meta != _m_pairing.get_context_armature(context)
            or not _m_common.id_data_is_editable(meta) or not _m_common.id_data_is_editable(meta.data)
        ):
            return False
        index = props.active_rule_index
        if _m_common.BONE_RULE_CLIPBOARD.get("kind") == "COLLECTION":
            return _m_blocks.collection_clipboard_can_paste_here(props, meta, _m_common.BONE_RULE_CLIPBOARD)
        return (
            not 0 <= index < len(props.bone_rules)
            or not props.bone_rules[index].is_collection_block
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        active = props.meta_object
        if active is None or active.type != "ARMATURE":
            return {"CANCELLED"}

        linked_rig = _m_pairing.linked_rig_for_meta(active)
        if linked_rig is None:
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(
            props,
            active,
            linked_rig,
        )
        if _m_common.BONE_RULE_CLIPBOARD.get("kind") == "COLLECTION":
            if not _m_blocks.collection_clipboard_can_paste_here(props, active, _m_common.BONE_RULE_CLIPBOARD):
                return {"CANCELLED"}
            return _m_blocks.paste_collection_block_payload(context, props, active, _m_common.BONE_RULE_CLIPBOARD)
        values = _m_common.BONE_RULE_CLIPBOARD.get("values")
        source_name = str(_m_common.BONE_RULE_CLIPBOARD.get("source_bone", ""))
        selected_target_index = props.active_rule_index
        if not isinstance(values, dict) or not source_name:
            _m_common.set_status(
                context,
                "Problem: Mirrored Bone Block was not pasted.\n"
                "Context: The Bone Block clipboard is empty.\n"
                "Action: Select a Bone Block and press Ctrl+C first.",
                True,
            )
            return {"CANCELLED"}
        source_is_in_active_pair = _m_blocks.block_clipboard_matches_meta(_m_common.BONE_RULE_CLIPBOARD, active)
        source_index = -1
        if source_is_in_active_pair:
            source_index = next(
                (
                    index
                    for index, rule in enumerate(props.bone_rules)
                    if _m_shapes.resolved_rule_bone_name(active, rule) == source_name
                ),
                -1,
            )
            if source_index < 0:
                _m_common.set_status(
                    context,
                    "Problem: Mirrored Bone Block was not pasted.\n"
                    f"Context: The copied source {source_name} no longer has a Bone Block.\n"
                    "Action: Select the source Bone Block and copy it again.",
                    True,
                )
                return {"CANCELLED"}

            # Within one META, refresh the source so edits made after Ctrl+C
            # are respected. Across META/RIG pairs the source is not present in
            # the destination working collection, so keep the copied snapshot.
            source_rule = props.bone_rules[source_index]
            fresh_payload = _m_storage.bone_rule_copy_payload(source_rule, active)
            values = fresh_payload["values"]
            dependency_state = fresh_payload["dependency_state"]
            source_name = fresh_payload["source_bone"]
            chain_name_is_inherited = fresh_payload["chain_name_is_inherited"]
        else:
            dependency_state = _m_common.BONE_RULE_CLIPBOARD.get("dependency_state", {})
            if not isinstance(dependency_state, dict):
                dependency_state = {}
            chain_name_is_inherited = bool(
                _m_common.BONE_RULE_CLIPBOARD.get("chain_name_is_inherited", False)
            )
        source_collection_uid = (
            props.bone_rules[source_index].parent_collection_uid
            if source_index >= 0 else ""
        )
        mirrored_name = _m_common.flip_side_name(source_name)
        explicit_target_selected = bool(
            0 <= selected_target_index < len(props.bone_rules)
            and (
                not source_is_in_active_pair
                or selected_target_index != source_index
            )
        )
        # Selecting the actual mirrored block must use the same mirror path
        # as pasting while the source is selected, including its Block Name.
        explicit_target_is_mirror = bool(
            explicit_target_selected
            and mirrored_name != source_name
            and _m_shapes.resolved_rule_bone_name(
                active, props.bone_rules[selected_target_index]
            ) == mirrored_name
        )
        if mirrored_name == source_name or (
            explicit_target_selected and not explicit_target_is_mirror
        ):
            target_index = selected_target_index
            if not 0 <= target_index < len(props.bone_rules):
                _m_common.set_status(
                    context,
                    "Problem: Bone Block settings were not pasted.\n"
                    "Context: No target Bone Block is selected.\n"
                    "Action: Select another Bone Block, then paste again.",
                    True,
                )
                return {"CANCELLED"}
            if target_index == source_index:
                _m_common.set_status(
                    context,
                    "Problem: Bone Block settings were not pasted.\n"
                    f"Context: {source_name} is both the copied source and target.\n"
                    "Action: Select a different Bone Block, then paste again.",
                    True,
                )
                return {"CANCELLED"}

            target_rule = props.bone_rules[target_index]
            target_name = _m_shapes.resolved_rule_bone_name(active, target_rule)
            preserved_label = target_rule.block_label
            preserved_collection_uid = target_rule.parent_collection_uid
            target_bone = _m_shapes.find_bone_by_name(active, target_name)
            if target_bone is None:
                _m_common.set_status(
                    context,
                    "Problem: Bone Block settings were not pasted.\n"
                    f"Context: Target META bone {target_name} was not found.\n"
                    "Action: Repair or recreate the target Bone Block.",
                    True,
                )
                return {"CANCELLED"}

            props.bone_rules.remove(target_index)
            target_rule = props.bone_rules.add()
            props.bone_rules.move(len(props.bone_rules) - 1, target_index)
            target_rule = props.bone_rules[target_index]
            _m_storage.mark_rule_owner(target_rule, active)
            target_rule.bone_name = target_name
            target_rule.bone_uid = _m_shapes.ensure_unique_bone_uid(active, target_bone)
            _m_pairing.apply_bone_rule_values(
                target_rule,
                values,
                source_name,
                target_name,
                active,
            )
            for identifier, value in dependency_state.items():
                if identifier in _m_common.BLOCK_COPY_DEPENDENCY_STATE_PROPERTIES:
                    setattr(target_rule, identifier, value)
            target_rule.bone_name = target_name
            target_rule.bone_uid = _m_shapes.ensure_unique_bone_uid(active, target_bone)
            target_rule.block_label = preserved_label
            target_rule.parent_collection_uid = preserved_collection_uid
            target_rule.collection_tree_migrated = True
            _m_blocks.sync_collection_block_groups(props.bone_rules)
            if chain_name_is_inherited:
                target_rule.rig_chain_name = preserved_label.strip() or target_name
            target_rule.rig_chain_inherited_name = preserved_label.strip() or target_name
            props.active_rule_index = target_index
            props.active_meta_bone_name = target_name
            _m_rules.update_meta_bone_color(target_rule, context)
            _m_storage.save_bone_rules_to_meta(props, active, force=True)
            _m_common.set_status(
                context,
                f"Result: Bone Block settings pasted to {target_name}.\n"
                f"Context: Settings copied from {source_name}; Block Name and collection preserved.\n"
                "Action: Review the copied settings.",
            )
            _m_blocks.redraw_view3d_areas(context)
            return {"FINISHED"}
        target_bone = _m_shapes.find_bone_by_name(active, mirrored_name)
        if target_bone is None:
            _m_common.set_status(
                context,
                "Problem: Mirrored Bone Block was not pasted.\n"
                f"Context: META bone {mirrored_name} was not found.\n"
                "Action: Create or rename the mirrored META bone.",
                True,
            )
            return {"CANCELLED"}

        target_index = next(
            (
                index
                for index, rule in enumerate(props.bone_rules)
                if _m_shapes.resolved_rule_bone_name(active, rule) == mirrored_name
            ),
            -1,
        )
        target_was_created = target_index < 0
        target_parent_collection = (
            props.bone_rules[target_index].parent_collection_uid
            if not target_was_created else source_collection_uid
        )
        if source_index >= 0 and selected_target_index == source_index:
            paths = [_m_blocks.collection_folder_clipboard_entry(folder)
                     for folder in reversed(_m_blocks.collection_block_ancestors(props.bone_rules[source_index], props.bone_rules))]
            try:
                mapping, folders, moves = _m_blocks.plan_mirrored_collection_paths(props.bone_rules, paths, True)
            except ValueError as error:
                _m_common.set_status(context, f"Mirrored Bone Block was not pasted: {error}", True)
                return {"CANCELLED"}
            target_parent_collection = mapping.get(source_collection_uid, "")
            _m_blocks.apply_mirrored_collection_plan(props.bone_rules, active, folders, moves)
        if not target_was_created:
            # Recreate the PropertyGroup instead of applying values over its
            # dependency caches. Otherwise hidden state from an older setup
            # can restore obsolete Target or Deform values after pasting.
            props.bone_rules.remove(target_index)
            target_rule = props.bone_rules.add()
            props.bone_rules.move(len(props.bone_rules) - 1, target_index)
            target_rule = props.bone_rules[target_index]
        else:
            target_rule = props.bone_rules.add()
        _m_storage.mark_rule_owner(target_rule, active)
        target_rule.bone_name = mirrored_name
        target_rule.bone_uid = _m_shapes.ensure_unique_bone_uid(active, target_bone)
        _m_pairing.apply_bone_rule_values(
            target_rule,
            values,
            source_name,
            mirrored_name,
            active,
        )
        for identifier, value in dependency_state.items():
            if identifier in _m_common.BLOCK_COPY_DEPENDENCY_STATE_PROPERTIES:
                setattr(target_rule, identifier, value)
        target_rule.bone_name = mirrored_name
        target_rule.bone_uid = _m_shapes.ensure_unique_bone_uid(active, target_bone)
        inherited_name = target_rule.block_label.strip() or mirrored_name
        target_rule.parent_collection_uid = target_parent_collection
        target_rule.collection_tree_migrated = True
        _m_blocks.sync_collection_block_groups(props.bone_rules)
        if chain_name_is_inherited:
            target_rule.rig_chain_name = inherited_name
        target_rule.rig_chain_inherited_name = inherited_name
        if target_was_created and source_index >= 0:
            created_index = len(props.bone_rules) - 1
            destination_index = min(source_index + 1, created_index)
            if created_index != destination_index:
                target_uid = target_rule.bone_uid
                props.bone_rules.move(created_index, destination_index)
                target_rule = next(
                    rule
                    for rule in props.bone_rules
                    if rule.bone_uid == target_uid
                )
        props.active_rule_index = next(
            index
            for index, rule in enumerate(props.bone_rules)
            if rule == target_rule
        )
        props.active_meta_bone_name = mirrored_name
        _m_rules.update_meta_bone_color(target_rule, context)
        _m_storage.save_bone_rules_to_meta(props, active, force=True)
        _m_common.set_status(
            context,
            f"Result: Mirrored Bone Block pasted to {mirrored_name}.\n"
            f"Context: Settings copied from {source_name}; side references mirrored.\n"
            "Action: Review side-specific Pole and Parent fields.",
        )
        _m_blocks.redraw_view3d_areas(context)
        return {"FINISHED"}

def draw_inline_rename_field(layout, context, item, property_name, icon="NONE"):
    """Replace only the edited name cell, never the list or its selection."""
    editor = _m_common.INLINE_RENAME_SESSION.get("editor")
    if (editor is not None and context.window is not None
            and _m_common.INLINE_RENAME_SESSION.get("window") == context.window.as_pointer()
            and editor.target(context) == item):
        field = layout.row(align=True)
        field.active = True
        field.prop(editor, "display", text="")
    else:
        layout.prop(item, property_name, text="", emboss=False, icon=icon)

def edit_inline_name(text, cursor, anchor, event, clipboard=""):
    """Pure text-buffer editing. No META/RIG data is written while typing."""
    lo, hi = sorted((cursor, anchor))
    key = event.type
    ctrl = bool(getattr(event, "ctrl", False) or getattr(event, "oskey", False))
    shift = bool(getattr(event, "shift", False))
    if ctrl and key == "A":
        return text, len(text), 0
    if key in {"LEFT_ARROW", "RIGHT_ARROW", "HOME", "END"}:
        if key == "HOME":
            position = 0
        elif key == "END":
            position = len(text)
        elif lo != hi and not shift:
            position = lo if key == "LEFT_ARROW" else hi
        else:
            direction = -1 if key == "LEFT_ARROW" else 1
            position = max(0, min(len(text), cursor + direction))
            if ctrl:
                while 0 < position < len(text) and not text[position - (direction < 0)].isspace():
                    position += direction
        return text, position, anchor if shift else position
    inserted = ""
    if ctrl and key == "V":
        inserted = clipboard.replace("\r", "").replace("\n", " ")
    elif key in {"BACK_SPACE", "DEL"} or (ctrl and key == "X"):
        if lo == hi and key == "BACK_SPACE":
            lo = max(0, lo - 1)
        elif lo == hi and key == "DEL":
            hi = min(len(text), hi + 1)
        return text[:lo] + text[hi:], lo, lo
    elif not ctrl and not getattr(event, "alt", False):
        inserted = getattr(event, "unicode", "")
        inserted = "".join(char for char in inserted if char.isprintable())
    if inserted:
        position = lo + len(inserted)
        return text[:lo] + inserted + text[hi:], position, position
    return text, cursor, anchor

class SHOTRIG_OT_rename_block(bpy.types.Operator):
    bl_idname = "shot_rig.rename_block"
    bl_label = "Rename Block or Collection"
    bl_description = "Rename the selected list entry; Bone Blocks also rename their META bone\nShortcut: R"
    bl_options = {"UNDO"}

    scope: bpy.props.StringProperty(default="MAIN", options={"HIDDEN"})
    owner_name: bpy.props.StringProperty(options={"HIDDEN"})
    kind: bpy.props.StringProperty(default="", options={"HIDDEN"})
    uid: bpy.props.StringProperty(options={"HIDDEN"})
    index: bpy.props.IntProperty(default=-1, options={"HIDDEN"})
    folder: bpy.props.BoolProperty(options={"HIDDEN"})
    name: bpy.props.StringProperty(name="Name")
    display: bpy.props.StringProperty(name="Edit Name", options={"HIDDEN", "SKIP_SAVE"})

    def finish_edit(self, context):
        if _m_common.INLINE_RENAME_SESSION.get("editor") == self:
            _m_common.INLINE_RENAME_SESSION.clear()
        _m_blocks.redraw_view3d_areas(context)

    def update_display(self):
        lo, hi = sorted((self._cursor, self._anchor))
        # Selection and caret belong to the transient display, not the name.
        self.display = (self.name[:lo] + "⟦" + self.name[lo:hi] + "⟧" + self.name[hi:]
                        if lo != hi else self.name[:lo] + "▏" + self.name[lo:])

    def modal(self, context, event):
        if (_m_common.IS_UNDOING_SHOT_RIG or _m_common.INLINE_RENAME_SESSION.get("editor") != self
                or self.target(context) is None):
            self.finish_edit(context)
            return {"CANCELLED"}
        if event.type in {"ESC", "RIGHTMOUSE", "WINDOW_DEACTIVATE"}:
            self.finish_edit(context)
            return {"CANCELLED"}
        if event.value != "PRESS":
            return {"RUNNING_MODAL"}
        if event.type in {"RET", "NUMPAD_ENTER", "TAB"}:
            result = self.execute(context)
            if result == {"FINISHED"}:
                self.finish_edit(context)
                return result
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE":
            result = self.execute(context)
            if result == {"FINISHED"}:
                self.finish_edit(context)
                return result
            return {"RUNNING_MODAL"}
        if getattr(event, "ctrl", False) or getattr(event, "oskey", False):
            if event.type in {"C", "X"} and self._cursor != self._anchor:
                lo, hi = sorted((self._cursor, self._anchor))
                context.window_manager.clipboard = self.name[lo:hi]
            if event.type == "Z":
                history, future = ((self._future, self._history) if getattr(event, "shift", False)
                                   else (self._history, self._future))
                if history:
                    future.append((self.name, self._cursor, self._anchor))
                    self.name, self._cursor, self._anchor = history.pop()
                    self.update_display()
                    _m_blocks.redraw_view3d_areas(context)
                return {"RUNNING_MODAL"}
        before = self.name, self._cursor, self._anchor
        self.name, self._cursor, self._anchor = edit_inline_name(
            self.name, self._cursor, self._anchor, event,
            context.window_manager.clipboard if event.type == "V" else "",
        )
        if self.name != before[0]:
            self._history.append(before)
            self._future.clear()
        self.update_display()
        _m_blocks.redraw_view3d_areas(context)
        return {"RUNNING_MODAL"}

    def cancel(self, context):
        self.finish_edit(context)

    def target(self, context):
        owner = bpy.data.objects.get(self.owner_name)
        if owner is None or not _m_common.id_data_is_editable(owner):
            return None
        if self.kind:
            rows = owner.shot_rig_mapping_collections if self.folder else _m_retarget.mapping_rules(owner, self.kind)
            return next((item for item in rows if item.uid == self.uid
                         and (not self.folder or item.kind == self.kind)), None)
        props = _m_common.get_props(context)
        if props.meta_object != owner:
            return None
        if self.uid:
            return next((item for item in props.bone_rules
                         if item.is_collection_block == self.folder
                         and (item.collection_uid if self.folder else item.bone_uid) == self.uid), None)
        return props.bone_rules[self.index] if 0 <= self.index < len(props.bone_rules) else None

    def invoke(self, context, event):
        if _m_common.IS_UNDOING_SHOT_RIG or _m_common.INLINE_RENAME_SESSION:
            return {"CANCELLED"}
        if self.scope == "RETARGET":
            owner = None
            if context.mode in {"OBJECT", "EDIT_ARMATURE"}:
                owner, _target = _m_orientation.orientation_pair_for_context(context)
            self.kind = "ORIENTATION"
            if owner is None:
                owner, _target = _m_retarget.retarget_pair_for_context(context)
                self.kind = "RETARGET"
            if owner is None:
                return {"CANCELLED"}
            selected, self.folder = _m_retarget.mapping_selection(owner, self.kind)
            if selected is None:
                return {"CANCELLED"}
            self.owner_name, self.uid = owner.name, selected.uid
        else:
            props = _m_common.get_props(context)
            owner = _m_pairing.get_context_armature(context)
            meta, rig = _m_pairing.rig_pair_for_object(owner, repair=False)
            if meta is None or rig is None or owner != meta:
                return {"CANCELLED"}
            _m_storage.ensure_bone_rules_loaded_for_meta(props, meta, rig)
            self.index = props.active_rule_index
            if not 0 <= self.index < len(props.bone_rules):
                return {"CANCELLED"}
            selected = props.bone_rules[self.index]
            self.folder = selected.is_collection_block
            self.owner_name = meta.name
            self.uid = selected.collection_uid if self.folder else selected.bone_uid
        self.name = (selected.title if self.kind else selected.collection_title) if self.folder else (
            selected.mapping_label or selected.owner_bone if self.kind else selected.list_block_name
        )
        if context.window is None or not _m_common.id_data_is_editable(bpy.data.objects.get(self.owner_name)):
            return {"CANCELLED"}
        self._cursor, self._anchor = len(self.name), 0
        self._history, self._future = [], []
        self.update_display()
        _m_common.INLINE_RENAME_SESSION.update(editor=self, window=context.window.as_pointer())
        context.window_manager.modal_handler_add(self)
        _m_blocks.redraw_view3d_areas(context)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if _m_common.IS_UNDOING_SHOT_RIG or not self.name.strip():
            return {"CANCELLED"}
        selected = self.target(context)
        if selected is None:
            return {"CANCELLED"}
        name = self.name.strip()
        if self.kind:
            setattr(selected, "title" if self.folder else "mapping_label", name)
        elif self.folder:
            selected.collection_title = name
        else:
            selected.list_block_name = name
            if selected.list_block_name != name:
                return {"CANCELLED"}
        _m_blocks.redraw_view3d_areas(context)
        return {"FINISHED"}

def run_dissolve_collection_shortcut(context, scope, undo=False):
    props = _m_common.get_props(context)
    active = _m_pairing.get_context_armature(context)
    if scope == "MAIN" and active and active == props.meta_object:
        return bpy.ops.shot_rig.collection_block("EXEC_DEFAULT", undo, action="DISSOLVE", index=props.active_rule_index)
    if scope == "RETARGET" and _m_common.MAPPING_COLLECTIONS_ENABLED:
        owner = _m_orientation.orientation_context_meta(context) if context.mode in {"OBJECT", "EDIT_ARMATURE"} else None
        kind = "ORIENTATION" if owner else "RETARGET"
        owner = owner or _m_retarget.retarget_context_rig(context)
        if owner:
            return bpy.ops.shot_rig.mapping_collection("EXEC_DEFAULT", undo, owner_name=owner.name, kind=kind, action="DISSOLVE")
    return {"PASS_THROUGH"}

class SHOTRIG_OT_sidebar_shortcut(bpy.types.Operator):
    bl_idname = "shot_rig.sidebar_shortcut"
    bl_label = "Shot_Rig Sidebar Shortcut"
    bl_description = "Context-sensitive shortcut for the Shot_Rig sidebar"
    bl_options = {"INTERNAL"}

    action: bpy.props.EnumProperty(
        items=(
            ("MOVE_UP", "Move Up", "Move up among siblings"),
            ("MOVE_DOWN", "Move Down", "Move down among siblings"),
            ("MOVE_LEFT", "Outdent", "Move out of the current collection"),
            ("MOVE_RIGHT", "Indent", "Move into the preceding collection"),
            ("RENAME", "Rename", "Rename the selected block or collection"),
            ("DESELECT_BLOCKS", "Deselect Blocks", "Clear selection in the Bone Blocks list"),
            ("COLLECTION_ADD", "Create Collection", "Create Collection Block"),
            ("COLLECTION_TOGGLE", "Toggle Collection", "Collapse or expand selected collection"),
            ("COLLECTION_TOGGLE_ALL", "Toggle All Collections", "Collapse or expand all collections"),
            ("ADD", "Add", "Add Bone Blocks to selected META bones"),
            ("ADD_COPIED", "Add with Copied Settings", "Add Bone Blocks with the settings copied from a Bone Block"),
            ("COPY", "Copy", "Copy the selected Bone Block"),
            (
                "PASTE_MIRROR",
                "Paste",
                "Mirror a sided block or copy settings to the selected block",
            ),
            ("REMOVE", "Remove", "Remove the selected Bone Block"),
            ("DISSOLVE_COLLECTION", "Remove Collection Only", "Keep nested collections and blocks"),
            ("SWITCH", "Switch", "Switch the active Shot_Rig context"),
        )
    )
    scope: bpy.props.EnumProperty(
        items=(
            ("AUTO", "Auto", "Resolve the panel under the mouse pointer"),
            ("MAIN", "Shot_Rig", "Use the META/RIG pair"),
            ("RETARGET", "Shot_Retarget", "Use the RIG/TARGET pair"),
        ),
        default="AUTO",
        options={"HIDDEN"},
    )
    clipboard_list: bpy.props.EnumProperty(
        items=(("AUTO", "Auto", "Use the current block context"),
               ("BONE", "Bone Blocks", "Use the Bone Blocks list"),
               ("ORIENTATION", "Orientation Blocks", "Use the Orientation Blocks list"),
               ("RETARGET", "Retarget Blocks", "Use the Retarget Blocks list")),
        default="AUTO", options={"HIDDEN", "SKIP_SAVE"},
    )

    @classmethod
    def poll(cls, context):
        return shortcut_has_supported_context(context)

    def invoke(self, context, event):
        if not shortcut_is_in_shot_rig_sidebar(context, event):
            return {"PASS_THROUGH"}
        if self.action in _CLIPBOARD_ACTIONS:
            area, region = shot_rig_sidebar_region_under_event(context, event)
            with context.temp_override(area=area, region=region):
                kind = sidebar_clipboard_list(context)
                if not kind:
                    return {"PASS_THROUGH"}
                self.clipboard_list = kind
                return self.execute(context)
        return self.execute(context)

    def execute(self, context):
        props = _m_common.get_props(context)
        active = _m_pairing.get_context_armature(context)
        scope = (
            self.scope
            if self.scope != "AUTO"
            else resolved_sidebar_shortcut_scope(context)
        )
        if self.action == "ADD_COPIED" and scope != "MAIN":
            return {"PASS_THROUGH"}
        clipboard_list = self.clipboard_list if self.action in _CLIPBOARD_ACTIONS else "AUTO"
        if self.action == "DISSOLVE_COLLECTION":
            return run_dissolve_collection_shortcut(context, scope)
        mapping_actions = {
            "COLLECTION_ADD": "ADD", "COLLECTION_TOGGLE": "TOGGLE",
            "COLLECTION_TOGGLE_ALL": "TOGGLE_ALL", "DESELECT_BLOCKS": "DESELECT",
        }
        if scope == "MAIN" and active == props.rig_object and context.mode == "POSE":
            if self.action.startswith("MOVE_"):
                return bpy.ops.shot_rig.move_generated_ui_block(direction=self.action.removeprefix("MOVE_"))
            if self.action == "DESELECT_BLOCKS":
                props.generated_ui_active_rule_index = -1
                props.generated_ui_active_block_kind = ""
                _m_blocks.redraw_view3d_areas(context)
                return {"FINISHED"}
            if self.action in {"COLLECTION_TOGGLE", "COLLECTION_TOGGLE_ALL"}:
                nodes = _m_generated_ui.generated_ui_tree(props.bone_rules)
                key = (props.generated_ui_active_block_kind, props.generated_ui_active_rule_index)
                if self.action == "COLLECTION_TOGGLE":
                    if key not in nodes or key[0] != "GROUP":
                        return {"CANCELLED"}
                    return bpy.ops.shot_rig.toggle_generated_ui_block(rule_index=key[1], block_kind="GROUP")
                folders = [node["entry"][2] for key, node in nodes.items() if key[0] == "GROUP"]
                hide = any(not rule.generated_ui_group_hidden for rule in folders)
                for rule in folders:
                    rule.generated_ui_group_hidden = hide
                _m_generated_ui.save_generated_ui_layout(context, props, props.rig_object)
                return {"FINISHED"}
        if self.action == "RENAME":
            return bpy.ops.shot_rig.rename_block("INVOKE_DEFAULT", scope=scope)
        if scope == "RETARGET" and self.action in mapping_actions:
            if not _m_common.MAPPING_COLLECTIONS_ENABLED and self.action != "DESELECT_BLOCKS":
                return {"CANCELLED"}
            owner = None
            kind = "ORIENTATION"
            if context.mode in {"OBJECT", "EDIT_ARMATURE"}:
                owner, _target = _m_orientation.orientation_pair_for_context(context)
            if owner is None:
                owner, _target = _m_retarget.retarget_pair_for_context(context)
                kind = "RETARGET"
            if owner is None:
                return {"CANCELLED"}
            return bpy.ops.shot_rig.mapping_collection(
                owner_name=owner.name, kind=kind, action=mapping_actions[self.action],
            )

        if (
            scope == "MAIN"
            and self.action != "SWITCH"
            and active is not None
            and context.mode in {"OBJECT", "EDIT_ARMATURE", "POSE"}
        ):
            active_meta, active_rig = _m_pairing.rig_pair_for_object(active, repair=False)
            if (
                active_meta is not None
                and active_rig is not None
                and active == active_meta
            ):
                _m_storage.ensure_bone_rules_loaded_for_meta(
                    props,
                    active_meta,
                    active_rig,
                )
                if not self.action.startswith("MOVE_"):
                    _m_handlers.sync_active_rule_index(active_meta, props)

        if self.action == "SWITCH":
            if scope == "RETARGET":
                owner = target = None
                if context.mode in {"OBJECT", "EDIT_ARMATURE"}:
                    owner, target = _m_orientation.orientation_pair_for_context(context)
                if owner is None or target is None:
                    owner, target = _m_retarget.retarget_pair_for_context(context)
                if owner is not None and target is not None:
                    return bpy.ops.shot_rig.switch_retarget_rig()
                meta, rig = _m_pairing.rig_pair_for_object(active, repair=False)
                if meta and rig:
                    return bpy.ops.shot_rig.switch_retarget_rig(destination="RIG" if active == meta else "META")
                return {"CANCELLED"}
            if scope == "MAIN" and (
                _m_visibility.pair_is_ready(props)
                and active in {props.meta_object, props.rig_object}
                and context.mode in {"EDIT_ARMATURE", "POSE"}
            ):
                return bpy.ops.shot_rig.switch_object()
            return {"CANCELLED"}

        if scope == "RETARGET" and clipboard_list != "RETARGET" and context.mode in {"OBJECT", "EDIT_ARMATURE"}:
            meta_obj, target_obj = _m_orientation.orientation_pair_for_context(context)
            if meta_obj is not None and active in {meta_obj, target_obj}:
                active_index = meta_obj.shot_rig_orientation_active_index
                has_active_rule = (
                    0 <= active_index < len(meta_obj.shot_rig_orientation_rules)
                )
                if self.action == "ADD":
                    return bpy.ops.shot_rig.add_orientation_rule()
                if self.action == "COPY" and has_active_rule:
                    return bpy.ops.shot_rig.copy_orientation_rule()
                if self.action == "PASTE_MIRROR" and has_active_rule:
                    return bpy.ops.shot_rig.paste_orientation_rule()
                if self.action == "REMOVE" and has_active_rule:
                    return bpy.ops.shot_rig.remove_orientation_rule(
                        index=active_index,
                    )
                return {"CANCELLED"}

        if scope == "RETARGET" and clipboard_list != "ORIENTATION" and shortcut_has_retarget_context(context):
            rig_obj = _m_retarget.retarget_context_rig(context)
            if rig_obj is None:
                return {"CANCELLED"}
            active_index = rig_obj.shot_rig_retarget_active_index
            has_active_rule = (
                0 <= active_index < len(rig_obj.shot_rig_retarget_rules)
            )
            if self.action == "ADD":
                return bpy.ops.shot_rig.add_retarget_rule()
            if self.action == "COPY":
                if not has_active_rule:
                    return {"CANCELLED"}
                return bpy.ops.shot_rig.copy_retarget_rule()
            if self.action == "PASTE_MIRROR":
                if not has_active_rule:
                    return {"CANCELLED"}
                return bpy.ops.shot_rig.paste_retarget_rule()
            if self.action == "REMOVE":
                if not has_active_rule:
                    return {"CANCELLED"}
                return bpy.ops.shot_rig.remove_retarget_rule(
                    index=active_index,
                )
            return {"CANCELLED"}

        if scope != "MAIN" or (
            context.mode not in {"OBJECT", "EDIT_ARMATURE", "POSE"}
            or active is None
            or active != props.meta_object
        ):
            return {"PASS_THROUGH"}

        linked_rig = _m_pairing.linked_rig_for_meta(active)
        if linked_rig is None:
            return {"CANCELLED"}
        _m_storage.ensure_bone_rules_loaded_for_meta(props, active, linked_rig)
        active_index = props.active_rule_index
        has_active_rule = 0 <= active_index < len(props.bone_rules)

        if self.action.startswith("MOVE_"):
            if not has_active_rule:
                return {"CANCELLED"}
            return bpy.ops.shot_rig.move_bone_rule(
                index=active_index, direction=self.action.removeprefix("MOVE_"),
            )
        if self.action == "DESELECT_BLOCKS":
            return bpy.ops.shot_rig.clear_block_selection()
        collection_actions = {
            "COLLECTION_ADD": "ADD", "COLLECTION_TOGGLE": "TOGGLE",
            "COLLECTION_TOGGLE_ALL": "TOGGLE_ALL",
        }
        if self.action in collection_actions:
            return bpy.ops.shot_rig.collection_block(action=collection_actions[self.action])
        if self.action in {"ADD", "ADD_COPIED"}:
            if not bpy.ops.shot_rig.add_bone_rule.poll():
                return {"CANCELLED"}
            return bpy.ops.shot_rig.add_bone_rule(from_clipboard=self.action == "ADD_COPIED")
        if self.action == "COPY":
            if not has_active_rule:
                return {"CANCELLED"}
            rule = props.bone_rules[active_index]
            return bpy.ops.shot_rig.copy_bone_rule(
                index=active_index,
                rule_uid=rule.bone_uid,
            )
        if self.action == "PASTE_MIRROR":
            if not bpy.ops.shot_rig.paste_copied_bone_rule.poll():
                if (_m_common.BONE_RULE_CLIPBOARD.get("kind") == "COLLECTION"
                        and not _m_blocks.collection_clipboard_can_paste_here(props, active, _m_common.BONE_RULE_CLIPBOARD)):
                    _m_common.set_status(context, "Select the copied Collection Block to mirror its contents.")
                    return {"CANCELLED"}
                _m_common.set_status(
                    context,
                    "Problem: Bone Block was not pasted.\n"
                    "Context: Paste is unavailable or the Bone Block clipboard is empty.\n"
                    "Action: Select the source Bone Block, press Ctrl+C, then paste again.",
                    True,
                )
                return {"CANCELLED"}
            return bpy.ops.shot_rig.paste_copied_bone_rule()
        if self.action == "REMOVE":
            if not has_active_rule:
                return {"CANCELLED"}
            if props.bone_rules[active_index].is_collection_block:
                return bpy.ops.shot_rig.collection_block(
                    "INVOKE_DEFAULT", action="DELETE", index=active_index,
                )
            return bpy.ops.shot_rig.remove_bone_rule(index=active_index)
        return {"CANCELLED"}

def clear_bone_block_list_selection(context, force=False):
    if _m_common.IS_UNDOING_SHOT_RIG:
        return False
    props = _m_common.get_props(context)
    meta = props.meta_object
    if meta is None or _m_pairing.get_context_armature(context) != meta:
        return False
    if not force and getattr(context, "button_prop", None) is not None:
        return False
    if not force and getattr(context, "button_operator", None) is not None:
        return False
    if not force and getattr(context, "button_pointer", None) is not None:
        return False
    if not force and resolved_sidebar_shortcut_scope(context) != "MAIN":
        return False
    bones = meta.data.edit_bones if meta.mode == "EDIT" else meta.data.bones
    # Keep the viewport's selected set, but remove the active-bone source
    # which would otherwise cause the next synchronization to select a row.
    bones.active = None
    props.bone_list_selection_cleared = True
    props.active_meta_bone_name = ""
    props.active_rule_index = -1
    _m_blocks.redraw_view3d_areas(context)
    return True

class SHOTRIG_OT_clear_block_selection(bpy.types.Operator):
    bl_idname = "shot_rig.clear_block_selection"
    bl_label = "Deselect Blocks"
    bl_description = _m_common.sidebar_shortcut_description(
        "Deselect the list entry; new Collection Blocks will be created at the top level", "DESELECT_BLOCKS")
    bl_options = {"INTERNAL"}

    def execute(self, context):
        return {"FINISHED"} if clear_bone_block_list_selection(context, force=True) else {"CANCELLED"}

def is_bone_block_list_blank(context):
    ui_list = getattr(context, "ui_list", None)
    if ui_list is None or getattr(ui_list, "bl_idname", "") != "SHOTRIG_UL_bone_rules":
        return False
    # template_list propagates draw_item's context store to the native row
    # background too. Missing RNA alone cannot distinguish rows from blanks.
    if getattr(context, "shot_rig_bone_block_row", None) is not None:
        return False
    prop = getattr(context, "button_prop", None)
    if prop is not None:
        return False
    return getattr(context, "button_operator", None) is None

class SHOTRIG_OT_sidebar_hotkey_listener(bpy.types.Operator):
    bl_idname = "shot_rig.sidebar_hotkey_listener"
    bl_label = "Shot_Rig Sidebar Hotkey Listener"
    bl_options = {"INTERNAL"}

    _timer = None
    _window_pointer = 0
    _blank_list_press = None

    def _finish(self, context):
        _m_common.SIDEBAR_HOTKEY_LISTENER_WINDOWS.discard(self._window_pointer)
        if self._timer is not None:
            try:
                context.window_manager.event_timer_remove(self._timer)
            except (ReferenceError, RuntimeError):
                pass
            self._timer = None

    def modal(self, context, event):
        if _m_common.INLINE_RENAME_SESSION:
            self._blank_list_press = None
            return {"PASS_THROUGH"}
        if _m_common.IS_UNDOING_SHOT_RIG:
            self._blank_list_press = None
            return {"PASS_THROUGH"}
        if not _m_common.SIDEBAR_HOTKEY_LISTENER_ENABLED:
            self._finish(context)
            return {"CANCELLED"}

        sidebar_area, sidebar_region = shot_rig_sidebar_region_under_event(
            context,
            event,
        )
        if sidebar_area is not None and sidebar_region is not None:
            with context.temp_override(
                area=sidebar_area,
                region=sidebar_region,
            ):
                resolved_sidebar_shortcut_scope(context)
                if event.type == "LEFTMOUSE":
                    if event.value == "PRESS":
                        self._blank_list_press = (
                            (event.mouse_x, event.mouse_y,
                             _m_common.get_props(context).bone_list_selection_revision,
                             _m_common.get_props(context).active_rule_index)
                            if not (event.ctrl or event.shift or event.alt)
                            and is_bone_block_list_blank(context) else None
                        )
                    elif event.value == "RELEASE":
                        press = self._blank_list_press
                        self._blank_list_press = None
                        if (
                            press is not None
                            and _m_common.get_props(context).bone_list_selection_revision == press[2]
                            and _m_common.get_props(context).active_rule_index == press[3]
                            and abs(event.mouse_x - press[0]) <= 3
                            and abs(event.mouse_y - press[1]) <= 3
                            and is_bone_block_list_blank(context)
                            and clear_bone_block_list_selection(context, force=True)
                        ):
                            return {"RUNNING_MODAL"}
        elif event.type == "LEFTMOUSE":
            self._blank_list_press = None

        action = sidebar_hotkey_action_from_event(event)
        if not action:
            return {"PASS_THROUGH"}
        if not shortcut_is_in_shot_rig_sidebar(context, event):
            return {"PASS_THROUGH"}
        if not shortcut_has_supported_context(context):
            return {"PASS_THROUGH"}

        # Keep native text editing shortcuts when a text property is active.
        button_property = getattr(context, "button_prop", None)
        if (
            action not in _CLIPBOARD_ACTIONS
            and button_property is not None
            and getattr(button_property, "type", "") == "STRING"
            and action != "RENAME"
            and not action.startswith("MOVE_")
        ):
            return {"PASS_THROUGH"}

        if sidebar_area is None or sidebar_region is None:
            return {"PASS_THROUGH"}
        with context.temp_override(
            area=sidebar_area,
            region=sidebar_region,
        ):
            clipboard_list = "AUTO"
            if action in _CLIPBOARD_ACTIONS:
                clipboard_list = sidebar_clipboard_list(context)
                if not clipboard_list:
                    return {"PASS_THROUGH"}
            scope = resolved_sidebar_shortcut_scope(context)
            if action == "DISSOLVE_COLLECTION":
                # Script calls default to no undo. Let Blender record this
                # as a native operator, including in Armature Edit Mode.
                result = run_dissolve_collection_shortcut(context, scope, undo=True)
            else:
                result = bpy.ops.shot_rig.sidebar_shortcut(
                    "EXEC_DEFAULT", action=action, scope=scope, clipboard_list=clipboard_list,
                )
        if "PASS_THROUGH" in result:
            return {"PASS_THROUGH"}
        return {"RUNNING_MODAL"}

    def invoke(self, context, _event):
        if context.window is None:
            return {"CANCELLED"}
        self._window_pointer = context.window.as_pointer()
        if self._window_pointer in _m_common.SIDEBAR_HOTKEY_LISTENER_WINDOWS:
            return {"CANCELLED"}
        _m_common.SIDEBAR_HOTKEY_LISTENER_WINDOWS.add(self._window_pointer)
        self._timer = context.window_manager.event_timer_add(
            0.25,
            window=context.window,
        )
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def cancel(self, context):
        self._finish(context)

class SHOTRIG_OT_select_generated_ui_block(bpy.types.Operator):
    bl_idname = "shot_rig.select_generated_ui_block"
    bl_label = "Select Generated UI Block"
    bl_description = "Select this block for the shared UI ordering controls"
    bl_options = set()

    rule_index: bpy.props.IntProperty()
    block_kind: bpy.props.EnumProperty(
        items=(
            ("PARENT", "Parent", ""),
            ("PROPERTIES", "Properties", ""),
            ("SYSTEM", "System", ""),
            ("GROUP", "Collection Group", ""),
        ),
        default="SYSTEM",
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "POSE"

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        if self.block_kind == "GROUP":
            valid = ("GROUP", self.rule_index) in _m_generated_ui.generated_ui_tree(props.bone_rules)
        elif self.block_kind == "PARENT":
            valid = _m_blocks.rule_has_generated_parent_ui(rule)
        elif self.block_kind == "PROPERTIES":
            valid = _m_blocks.rule_has_custom_properties_ui(rule)
        else:
            valid = _m_blocks.rule_has_generated_system_ui(rule)
        if not valid:
            return {"CANCELLED"}
        props.generated_ui_active_rule_index = self.rule_index
        props.generated_ui_active_block_kind = self.block_kind
        _m_blocks.redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_toggle_generated_ui_block(bpy.types.Operator):
    bl_idname = "shot_rig.toggle_generated_ui_block"
    bl_label = "Show or Hide Generated UI Block"
    bl_description = (
        "Show or hide this block's controls; "
        "the compact header remains visible"
    )
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    block_kind: bpy.props.EnumProperty(
        items=(
            ("PARENT", "Parent", ""),
            ("PROPERTIES", "Properties", ""),
            ("SYSTEM", "System", ""),
            ("GROUP", "Collection Group", ""),
        ),
        default="SYSTEM",
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "POSE"

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        if self.block_kind == "GROUP":
            if ("GROUP", self.rule_index) not in _m_generated_ui.generated_ui_tree(props.bone_rules):
                return {"CANCELLED"}
            rule.generated_ui_group_hidden = not rule.generated_ui_group_hidden
            _m_generated_ui.save_generated_ui_layout(context, props, _m_pairing.current_pose_rig(context, props))
            return {"FINISHED"}
        hidden_property = _m_blocks.generated_ui_hidden_property(
            self.block_kind
        )
        setattr(
            rule,
            hidden_property,
            not getattr(rule, hidden_property),
        )
        rig = _m_pairing.current_pose_rig(context, props)
        if self.block_kind == "SYSTEM":
            _m_operators.sync_system_eyes(props.meta_object, rig, props.bone_rules)
        _m_generated_ui.save_generated_ui_layout(context, props, rig)
        return {"FINISHED"}


# Runtime dependencies are imported after definitions to break import cycles.
from . import operators as _m_operators
from . import blocks as _m_blocks
from . import generated_ui as _m_generated_ui
from . import handlers as _m_handlers
from . import mechanics as _m_mechanics
from . import orientation as _m_orientation
from . import pairing as _m_pairing
from . import retarget as _m_retarget
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import storage as _m_storage
from . import visibility as _m_visibility

from .common import bl_info
