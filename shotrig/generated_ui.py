# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Generated RIG controls and the independent UI-only collection tree."""

import json

import bpy

def save_generated_ui_layout(context, props, rig_obj):
    meta_obj = props.meta_object
    if rig_obj is not None and rig_obj.type == "ARMATURE":
        _m_storage.save_runtime_rules_to_rig(
            rig_obj,
            props.bone_rules,
            meta_obj,
        )
    if meta_obj is not None and meta_obj.type == "ARMATURE":
        _m_storage.save_bone_rules_to_meta(
            props,
            meta_obj,
            force=True,
            sync_collections=False,
        )
    _m_blocks.redraw_view3d_areas(context)

def generated_ui_parent_property(kind):
    return {"GROUP": "generated_ui_group_parent_uid", "PARENT": "switch_parent_ui_parent_uid",
            "PROPERTIES": "custom_properties_ui_parent_uid"}.get(kind, "generated_ui_parent_uid")

def generated_ui_tree(rules, entries=None):
    """Arbitrary depth; UI-only overrides never reparent bones or META blocks."""
    entries = _m_blocks.generated_ui_block_entries(rules) if entries is None else entries
    folders = {rule.collection_uid: (index, rule) for index, rule in enumerate(rules)
               if rule.is_collection_block}
    nodes = {}
    for kind, index, rule in entries:
        nodes[kind, index] = dict(entry=(kind, index, rule), uid="", parent_uid=rule.parent_collection_uid)
    if folders:
        for uid, (index, rule) in folders.items():
            nodes["GROUP", index] = dict(entry=("GROUP", index, rule), uid=uid,
                                         parent_uid=rule.parent_collection_uid)
    else:
        for kind, index, rule, members in _m_blocks.generated_ui_display_units(entries):
            if kind == "GROUP":
                uid = "legacy:"+str(index)
                nodes[kind, index] = dict(entry=(kind, index, rule), uid=uid, parent_uid="")
                for leaf_kind, leaf_index, _rule in members:
                    nodes[leaf_kind, leaf_index]["parent_uid"] = uid
    by_uid = {node["uid"]: key for key, node in nodes.items() if node["uid"]}
    for key, node in nodes.items():
        kind, _index, rule = node["entry"]
        override = getattr(rule, generated_ui_parent_property(kind))
        uid = node["parent_uid"] if override == "__META__" else override
        node["parent"] = by_uid.get(uid)
        node["children"] = []
    for key, node in nodes.items():
        seen = {key}
        parent = node["parent"]
        while parent is not None:
            if parent in seen:
                node["parent"] = None
                break
            seen.add(parent)
            parent = nodes[parent]["parent"]
    # Keep collection headers only if they contain UI (directly or deeper).
    required = {key for key in nodes if key[0] != "GROUP"}
    for key in tuple(required):
        parent = nodes[key]["parent"]
        while parent is not None:
            required.add(parent)
            parent = nodes[parent]["parent"]
    nodes = {key: node for key, node in nodes.items() if key in required}
    for key, node in nodes.items():
        if node["parent"] is not None:
            nodes[node["parent"]]["children"].append(key)
    for node in nodes.values():
        node["children"].sort(key=lambda key: generated_ui_sort_key(nodes[key]))
    return nodes

def generated_ui_sort_key(node):
    kind, index, rule = node["entry"]
    order = getattr(rule, _m_blocks.generated_ui_order_property(kind))
    # Preserve historical root ordering for uncustomized Parent/Properties.
    fallback = {"PARENT": -200000, "PROPERTIES": -100000}.get(kind, 0)+index
    return order if order >= 0 else fallback, index

def generated_ui_move_plan(nodes, key, direction):
    if key not in nodes:
        return None
    parent = nodes[key]["parent"]
    siblings = (list(nodes[parent]["children"]) if parent else
                sorted((key for key in nodes if nodes[key]["parent"] is None),
                       key=lambda key: generated_ui_sort_key(nodes[key])))
    position = siblings.index(key)
    if direction in {"FIRST", "LAST"}:
        target = 0 if direction == "FIRST" else len(siblings) - 1
        if position == target:
            return None
        siblings.insert(target, siblings.pop(position))
        return parent, siblings
    if direction in {"UP", "DOWN"}:
        target = position+(-1 if direction == "UP" else 1)
        if not 0 <= target < len(siblings):
            return None
        siblings[position], siblings[target] = siblings[target], siblings[position]
        return parent, siblings
    if direction == "LEFT" and parent:
        grandparent = nodes[parent]["parent"]
        destination = (list(nodes[grandparent]["children"]) if grandparent else
                       sorted((k for k in nodes if nodes[k]["parent"] is None),
                              key=lambda k: generated_ui_sort_key(nodes[k])))
        destination.insert(destination.index(parent)+1, key)
        return grandparent, destination
    if direction == "RIGHT" and position > 0:
        destination = siblings[position-1]
        if destination[0] == "GROUP":
            return destination, nodes[destination]["children"]+[key]
    return None

def move_generated_ui_block(context, props, rig_obj, key, direction):
    nodes = generated_ui_tree(props.bone_rules)
    plan = generated_ui_move_plan(nodes, key, direction)
    if plan is None:
        return {"CANCELLED"}
    parent, siblings = plan
    kind, index, rule = nodes[key]["entry"]
    setattr(rule, generated_ui_parent_property(kind), nodes[parent]["uid"] if parent else "")
    for order, sibling in enumerate(siblings):
        sibling_kind, _index, sibling_rule = nodes[sibling]["entry"]
        setattr(sibling_rule, _m_blocks.generated_ui_order_property(sibling_kind), order)
    if parent:
        nodes[parent]["entry"][2].generated_ui_group_hidden = False
    props.generated_ui_active_rule_index = index
    props.generated_ui_active_block_kind = kind
    save_generated_ui_layout(context, props, rig_obj)
    return {"FINISHED"}

class SHOTRIG_OT_move_generated_ui_block(bpy.types.Operator):
    bl_idname = "shot_rig.move_generated_ui_block"
    bl_label = "Move Generated UI Block"
    bl_description = "Move the selected UI block without reparenting bones\nShortcut: Ctrl Arrow Keys"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty(default=-1)
    direction: bpy.props.EnumProperty(
        items=(("UP", "Up", ""), ("DOWN", "Down", ""),
               ("FIRST", "Move to First", ""), ("LAST", "Move to Last", ""),
               ("LEFT", "Outdent", ""), ("RIGHT", "Indent", ""))
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "POSE"

    def execute(self, context):
        props = _m_common.get_props(context)
        rig_obj = _m_pairing.current_pose_rig(context, props)
        key = ((self.block_kind, self.rule_index) if self.rule_index >= 0 else
               (props.generated_ui_active_block_kind, props.generated_ui_active_rule_index))
        return move_generated_ui_block(context, props, rig_obj, key, self.direction)

    block_kind: bpy.props.EnumProperty(
        items=(
            ("PARENT", "Parent", ""),
            ("PROPERTIES", "Properties", ""),
            ("SYSTEM", "System", ""),
            ("GROUP", "Collection Group", ""),
        ),
        default="SYSTEM",
    )

def draw_parent_switch_controls(
    layout,
    rig_obj,
    meta_obj,
    rule,
    rule_index,
    allow_snap,
):
    parent_names = _m_shapes.switch_parent_display_names(meta_obj, rule)
    property_key = _m_visibility.parent_switch_property_key(rule)
    if property_key not in rig_obj:
        layout.label(
            text="Generate RIG to create Parent Switch.",
            icon="ERROR",
        )
        return
    active_parent = _m_visibility.runtime_parent_switch_exact_index(
        rig_obj,
        rule,
        len(parent_names),
    )
    longest_name = max((len(name) for name in parent_names), default=2)
    per_button_width = max(
        0.085,
        min(0.22, 0.035 + longest_name * 0.009),
    )
    controls_width = min(0.66, per_button_width * len(parent_names))
    # Parent rows must live in one aligned column. Adding both splits directly
    # to a box leaves Blender's normal inter-row spacing between them.
    controls_column = layout.column(align=True)
    controls = controls_column.split(factor=controls_width, align=True)
    buttons = controls.row(align=True)
    for parent_index, parent_name in enumerate(parent_names):
        parent_op = buttons.operator(
            "shot_rig.set_parent_switch",
            text=parent_name,
            depress=parent_index == active_parent,
        )
        parent_op.rule_index = rule_index
        parent_op.parent_index = parent_index
    controls.prop(
        rig_obj,
        _m_common.id_property_path(property_key),
        text="",
        slider=True,
    )

    snap_split = controls_column.split(factor=controls_width, align=True)
    snap_grid = snap_split.grid_flow(
        columns=len(parent_names),
        even_columns=True,
        align=True,
    )
    snap_grid.enabled = bool(allow_snap)
    for parent_index, _parent_name in enumerate(parent_names):
        target_column = snap_grid.column(align=True)
        if parent_index == active_parent:
            target_column.label(text="")
            continue
        snap_op = target_column.operator(
            "shot_rig.snap_parent_switch",
            text="",
            icon="SNAP_ON",
        )
        snap_op.rule_index = rule_index
        snap_op.parent_index = parent_index
    snap_placeholder = snap_split.row(align=True)
    snap_placeholder.label(text="")

def generated_subcollection_layout(group_layout):
    """Return a child column with the same proportional indent as 0.51.9."""
    indent_split = group_layout.split(
        factor=_m_common.GENERATED_SUBCOLLECTION_INDENT_FACTOR,
        align=True,
    )
    indent_split.column(align=True)
    return indent_split.column(align=True)

def generated_standalone_system_layout(parent_layout):
    """Keep standalone system rows as tightly aligned as grouped systems."""
    return parent_layout.box().column(align=True)

def draw_generated_rig_object_preview(layout, props, rig_obj):
    preview = layout.column(align=True)
    # Outside Pose Mode expose only animator properties that may drive
    # visibility or other object-level systems. Pose controls and UI editing
    # belong to Pose Mode.
    entries = [
        entry
        for entry in _m_blocks.generated_ui_block_entries(props.bone_rules)
        if entry[0] == "PROPERTIES"
    ]
    system_groups = _m_blocks.generated_system_ui_groups(entries)
    system_group_layouts = {}
    for block_kind, rule_index, rule in entries:
        collection_name = str(
            getattr(rule, "collection_group", "") or ""
        ).strip()
        grouped_system = (
            block_kind == "SYSTEM"
            and len(system_groups.get(collection_name, ())) > 1
        )
        if grouped_system:
            group_entries = system_groups[collection_name]
            (
                _group_kind,
                group_rule_index,
                group_rule,
            ) = _m_blocks.generated_system_ui_group_representative(group_entries)
            group_layout = system_group_layouts.get(collection_name)
            if group_layout is None:
                group_box = preview.box()
                group_header = group_box.row(align=True)
                group_collection = _m_visibility.find_bone_collection(
                    rig_obj.data,
                    collection_name,
                )
                group_visible = (
                    _m_collections.bone_collection_is_visible(group_collection)
                    if group_collection is not None
                    else True
                )
                group_hidden = not group_visible
                group_is_selected = (
                    props.generated_ui_active_block_kind == "GROUP"
                    and props.generated_ui_active_rule_index
                    == group_rule_index
                )
                select_group = group_header.operator(
                    "shot_rig.select_generated_ui_block",
                    text="",
                    icon=(
                        "RADIOBUT_ON"
                        if group_is_selected
                        else "RADIOBUT_OFF"
                    ),
                    depress=group_is_selected,
                )
                select_group.rule_index = group_rule_index
                select_group.block_kind = "GROUP"
                toggle_group = group_header.operator(
                    "shot_rig.toggle_local_collection",
                    text="",
                    icon="HIDE_OFF" if group_visible else "HIDE_ON",
                    depress=group_visible,
                )
                toggle_group.collection_name = collection_name
                toggle_group.visible = not group_visible
                group_header.prop(
                    group_rule,
                    "generated_ui_group_name",
                    text="",
                    icon="GROUP_BONE",
                )
                group_layout = group_box.column(align=True)
                system_group_layouts[collection_name] = group_layout
            else:
                group_collection = _m_visibility.find_bone_collection(
                    rig_obj.data,
                    collection_name,
                )
                group_hidden = bool(
                    group_collection is not None
                    and not _m_collections.bone_collection_is_visible(
                        group_collection
                    )
                )
                if not group_hidden:
                    group_layout.separator()
            if group_hidden:
                continue
            box = generated_subcollection_layout(group_layout)
        else:
            box = generated_standalone_system_layout(preview)
        if block_kind == "PARENT":
            box.label(
                text=(
                    rule.switch_parent_ui_name.strip()
                    or rule.block_label.strip()
                    or _m_shapes.resolved_rule_bone_name(props.meta_object, rule)
                ),
                icon="CON_CHILDOF",
            )
            draw_parent_switch_controls(
                box,
                rig_obj,
                props.meta_object,
                rule,
                rule_index,
                allow_snap=False,
            )
            continue
        if block_kind == "PROPERTIES":
            box.label(
                text=rule.custom_properties_ui_name,
                icon="PROPERTIES",
            )
            property_bone, property_keys = _m_constraints.custom_property_pose_bone_for_rule(
                rig_obj,
                props.meta_object,
                rule,
            )
            if property_bone is not None:
                for property_name in property_keys:
                    box.prop(
                        property_bone,
                        _m_common.id_property_path(property_name),
                        text=_m_operators.custom_property_labels(rule).get(
                            property_name,
                            property_name,
                        ),
                    )
            continue
        enabled_systems = [
            label
            for enabled, label in (
                (rule.fk, "FK"),
                (rule.ik, "IK"),
                (rule.spline_ik, "SPL"),
            )
            if enabled
        ]
        box.label(
            text=(rule.rig_chain_name.strip() or rule.block_label.strip()),
            icon="CONSTRAINT_BONE",
        )
        if enabled_systems:
            active_system = _m_posing.current_chain_system(rig_obj, rule)
            systems = box.row(align=True)
            for system_name in enabled_systems:
                switch = systems.operator(
                    "shot_rig.set_chain_system",
                    text=system_name,
                    text_ctxt=_m_localization.CONTEXT,
                    depress=active_system == system_name,
                )
                switch.system = system_name
                switch.rule_index = rule_index
            property_key = _m_visibility.ik_fk_property_key(rule)
            if property_key in rig_obj:
                box.prop(
                    rig_obj,
                    f'["{property_key}"]',
                    text=" / ".join(_m_localization.interface(system) for system in enabled_systems),
                    translate=False,
                    slider=True,
                )
        if rule.ik:
            stretch = box.row(align=True)
            stretch.label(text="IK Stretch", text_ctxt=_m_localization.CONTEXT)
            stretch.operator(
                "shot_rig.toggle_stretch",
                text="",
                icon=(
                    "CHECKBOX_HLT"
                    if _m_visibility.runtime_stretch_value(rig_obj, rule)
                    else "CHECKBOX_DEHLT"
                ),
            ).rule_index = rule_index

def draw_ik_rotation(layout, rig_obj, rule, index):
    key = _m_visibility.ik_rotation_property_key(rule)
    enabled = key in rig_obj and rig_obj[key] > 0.0
    toggle = layout.row(align=True)
    toggle.alignment = "LEFT"
    toggle.label(text="IK Rotation", text_ctxt=_m_localization.CONTEXT)
    toggle.enabled = key in rig_obj
    toggle.operator("shot_rig.toggle_ik_rotation", text="",
                    icon="CHECKBOX_HLT" if enabled else "CHECKBOX_DEHLT",
                    depress=enabled).rule_index = index

_last_controller = None


def sync_controller_selection(context, props, rig):
    """Follow active-bone changes only; a manual header selection must stick."""
    global _last_controller
    bone = context.active_pose_bone if context.mode == "POSE" and rig and rig == props.rig_object else None
    if not bone or bone.id_data != rig or not bone.select:
        _last_controller = None
        return
    token = (context.scene.session_uid, rig.session_uid, bone.as_pointer(), bone.name)
    if token == _last_controller:
        return
    _last_controller = token
    if bone.name == _m_common.ROOT_BONE_NAME:
        return

    # Use the generated controller bindings, not the current blend value
    # or the user-editable names of collections and panel headers.
    blends = set()
    for key in rig.keys():
        if key.startswith("shot_rig_visibility_") and key.endswith("_blend"):
            prefix = key[:-len("_blend")]
            if any(bone.name in rig.get(prefix + suffix, "").splitlines()
                   for suffix in ("_fk_bones", "_ik_bones", "_spl_bones")):
                blends.add(rig[key])
    # A fixed Tweak base has no local Influence property. Prefer a moving
    # joint's own block at a shared endpoint, then an unambiguous base.
    anchors = set()
    if bone.name.startswith((_m_common.TWEAK_START_PREFIX, _m_common.TWEAK_END_PREFIX,
                             _m_common.TWEAK_MERGED_PREFIX)):
        try:
            paths = json.loads(rig.get(_m_dynamics.tweak_dynamics.CONFIG, "[]"))
            anchors = {key for key, path, *_ in paths if path and path[0] == bone.name}
        except (ValueError, TypeError, KeyError):
            pass
    match = None
    for kind, index, rule in _m_blocks.generated_ui_block_entries(props.bone_rules):
        if kind == "SYSTEM":
            tweak_key = _m_dynamics.tweak_dynamics.key(rule)
            if (_m_visibility.ik_fk_property_key(rule) in blends
                    or _m_dynamics.influence_key(rule) in bone
                    or tweak_key in bone):
                match = (kind, index)
                break
            if anchors == {tweak_key}:
                match = (kind, index)
        elif kind == "PARENT" and props.meta_object and bone.name == _m_rules.switch_parent_control_bone_name(
                props.meta_object, rule, rig):
            match = (kind, index)
    if match and match != (props.generated_ui_active_block_kind, props.generated_ui_active_rule_index):
        props.generated_ui_active_block_kind, props.generated_ui_active_rule_index = match
        _m_blocks.redraw_view3d_areas(context)


def draw_generated_rig_visibility(layout, rig_obj):
    groups = _m_collections.rig_visibility_collections(rig_obj.data)
    if not groups:
        return
    visibility_box = layout.box()
    visibility_box.label(text="Visibility", icon="HIDE_OFF")
    grid = visibility_box.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
    for group, (label, _tooltip) in _m_common.RIG_VISIBILITY_GROUPS.items():
        collections = groups.get(group, ())
        visible = _m_collections.rig_visibility_group_is_enabled(rig_obj, group, collections)
        if group == "TWEAK":
            detail = grid.split(factor=0.5, align=True)
        row = (detail if group in _m_common.TWEAK_BB_VISIBILITY_TYPES else grid).row(align=True)
        row.enabled = bool(collections)
        row.operator(
            "shot_rig.toggle_global_visibility", text=label,
            text_ctxt=_m_localization.CONTEXT,
            icon="HIDE_OFF" if visible else "HIDE_ON", depress=visible,
        ).group = group

def draw_generated_ui_tree(layout, context, props, rig_obj):
    entries = _m_blocks.generated_ui_block_entries(props.bone_rules)
    nodes = generated_ui_tree(props.bone_rules, entries)
    collection_names = {rule.collection_uid: rule.generated_ui_built_collection_title or rule.collection_title
                        for rule in props.bone_rules if rule.is_collection_block}
    active_key = _m_blocks.resolved_generated_ui_active_block(props, entries, nodes)
    area = layout.row(align=False)
    content, toolbar = area.column(align=True), area.column(align=True)
    toolbar.ui_units_x = 2.0
    for move_group in ((("LEFT", "TRIA_LEFT"), ("RIGHT", "TRIA_RIGHT")),
                       (("UP", "TRIA_UP"),), (("DOWN", "TRIA_DOWN"),)):
        direction_row = toolbar.row(align=True)
        direction_row.alignment = "CENTER"
        for direction, icon in move_group:
            row = direction_row.row(align=True)
            row.alignment = "CENTER"
            row.enabled = generated_ui_move_plan(nodes, active_key, direction) is not None
            op = row.operator(f"shot_rig.move_block_{direction.lower()}", text="", icon=icon)
            op.kind = "GENERATED"
            op.index = active_key[1]
            op.block_kind = active_key[0] or "SYSTEM"
    def draw_node(key, destination):
        node = nodes[key]
        kind, index, rule = node["entry"]
        if kind != "GROUP":
            draw_generated_ui_leaf(destination, context, props, rig_obj, node["entry"], active_key, collection_names)
            return
        box = destination.box()
        row = box.row(align=True)
        if hasattr(row, "context_pointer_set"):
            row.context_pointer_set("shot_rig_generated_group_row", rule)
        row.operator_context = "INVOKE_DEFAULT"
        select = row.operator("shot_rig.select_generated_ui_block", text="",
                              icon="RADIOBUT_ON" if active_key == key else "RADIOBUT_OFF",
                              depress=active_key == key)
        select.rule_index, select.block_kind = index, kind
        collapse = row.operator("shot_rig.toggle_generated_ui_block", text="", emboss=False,
                                icon="TRIA_RIGHT" if rule.generated_ui_group_hidden else "TRIA_DOWN")
        collapse.rule_index, collapse.block_kind = index, kind
        name = (generated_ui_bone_collection_name(rule, collection_names)
                if rule.is_collection_block else rule.collection_group)
        collection = _m_visibility.find_bone_collection(rig_obj.data, name)
        visible = collection is None or _m_collections.bone_collection_is_visible(collection)
        if collection:
            eye = row.operator("shot_rig.toggle_local_collection", text="",
                               icon="HIDE_OFF" if visible else "HIDE_ON", depress=visible)
            eye.collection_name, eye.visible = name, not visible
        row.prop(rule, "generated_ui_group_name", text="", **_m_shapes.block_icon(rule, "OUTLINER_COLLECTION", generated=True))
        if rule.generated_ui_group_hidden or not visible:
            return
        child_layout = generated_subcollection_layout(box)
        for child in node["children"]:
            draw_node(child, child_layout)

    for key in sorted((key for key in nodes if nodes[key]["parent"] is None),
                      key=lambda key: generated_ui_sort_key(nodes[key])):
        draw_node(key, content)

def generated_ui_bone_collection_name(rule, collection_names):
    """The visibility control addresses the built collection, not its UI alias."""
    if rule.is_collection_block:
        return rule.generated_ui_built_collection_title or rule.collection_title
    return collection_names.get(rule.parent_collection_uid) or _m_rig_model.rule_collection_group_value(rule, "subcollection_group")

def draw_generated_ui_leaf(layout, context, props, panel_rig, entry, active_key, collection_names):
    block_kind, index, rule = entry
    active_ui_block_kind, active_ui_rule_index = active_key
    is_selected = index == active_ui_rule_index and block_kind == active_ui_block_kind
    if block_kind == 'PARENT':
        property_key = _m_visibility.parent_switch_property_key(rule)
        parent_box = layout.box()
        parent_header = parent_box.row(align=True)
        if hasattr(parent_header, "context_pointer_set"):
            parent_header.context_pointer_set("shot_rig_generated_parent_row", rule)
        select_parent = parent_header.operator('shot_rig.select_generated_ui_block', text='', icon='RADIOBUT_ON' if is_selected else 'RADIOBUT_OFF', depress=is_selected)
        select_parent.rule_index = index
        select_parent.block_kind = 'PARENT'
        toggle_parent = parent_header.operator('shot_rig.toggle_generated_ui_block', text='', icon='HIDE_ON' if rule.switch_parent_ui_hidden else 'HIDE_OFF', depress=rule.switch_parent_ui_hidden)
        toggle_parent.rule_index = index
        toggle_parent.block_kind = 'PARENT'
        parent_header.prop(rule, 'switch_parent_ui_name', text='', **_m_shapes.block_icon(rule, "CON_CHILDOF"))
        if rule.switch_parent_ui_hidden:
            return
        if property_key not in panel_rig:
            parent_box.label(text='Generate RIG to create Parent Switch.', icon='ERROR')
            return
        draw_parent_switch_controls(parent_box, panel_rig, props.meta_object, rule, index, allow_snap=context.mode == 'POSE')
        return
    if block_kind == 'PROPERTIES':
        property_box = layout.box()
        property_header = property_box.row(align=True)
        if hasattr(property_header, "context_pointer_set"):
            property_header.context_pointer_set("shot_rig_generated_properties_row", rule)
        select_properties = property_header.operator('shot_rig.select_generated_ui_block', text='', icon='RADIOBUT_ON' if is_selected else 'RADIOBUT_OFF', depress=is_selected)
        select_properties.rule_index = index
        select_properties.block_kind = 'PROPERTIES'
        toggle_properties = property_header.operator('shot_rig.toggle_generated_ui_block', text='', icon='HIDE_ON' if rule.custom_properties_ui_hidden else 'HIDE_OFF', depress=rule.custom_properties_ui_hidden)
        toggle_properties.rule_index = index
        toggle_properties.block_kind = 'PROPERTIES'
        property_header.prop(rule, 'custom_properties_ui_name', text='', **_m_shapes.block_icon(rule, "PROPERTIES"))
        if rule.custom_properties_ui_hidden:
            return
        property_bone, property_keys = _m_constraints.custom_property_pose_bone_for_rule(panel_rig, props.meta_object, rule)
        if property_bone is None or not property_keys:
            property_box.label(text='Generate RIG to transfer properties.', icon='ERROR')
            return
        for property_name in property_keys:
            property_row = property_box.row(align=True)
            property_row.prop(property_bone, _m_common.id_property_path(property_name), text=_m_operators.custom_property_labels(rule).get(property_name, property_name), translate=False)
            rename = property_row.operator('shot_rig.rename_property_label', text='', icon='GREASEPENCIL')
            rename.rule_index = index
            rename.property_key = property_name
        return
    enabled_systems = [label for enabled, label in ((rule.fk, 'FK'), (rule.ik, 'IK'), (rule.spline_ik, 'SPL')) if enabled]
    ik_box = generated_standalone_system_layout(layout)
    system_header = ik_box.row(align=True)
    if hasattr(system_header, "context_pointer_set"):
        system_header.context_pointer_set("shot_rig_generated_system_row", rule)
    select_ui_block = system_header.operator('shot_rig.select_generated_ui_block', text='', icon='RADIOBUT_ON' if is_selected else 'RADIOBUT_OFF', depress=is_selected)
    select_ui_block.rule_index = index
    select_ui_block.block_kind = 'SYSTEM'
    system_collection_name = generated_ui_bone_collection_name(rule, collection_names)
    system_collection = _m_visibility.find_bone_collection(panel_rig.data, system_collection_name)
    if system_collection is not None:
        system_visible = _m_collections.bone_collection_is_visible(system_collection)
        system_ui_hidden = not system_visible
        toggle_ui = system_header.operator('shot_rig.toggle_local_collection', text='', icon='HIDE_OFF' if system_visible else 'HIDE_ON', depress=system_visible)
        toggle_ui.collection_name = system_collection_name
        toggle_ui.visible = not system_visible
    else:
        system_ui_hidden = rule.generated_ui_hidden
        toggle_ui = system_header.operator('shot_rig.toggle_generated_ui_block', text='', icon='HIDE_ON' if system_ui_hidden else 'HIDE_OFF', depress=system_ui_hidden)
        toggle_ui.rule_index = index
        toggle_ui.block_kind = 'SYSTEM'
    system_header.prop(rule, 'rig_chain_name', text='', **_m_shapes.block_icon(rule, "CONSTRAINT_BONE"))
    if system_ui_hidden:
        return
    property_key = _m_visibility.ik_fk_property_key(rule)
    if len(enabled_systems) >= 2:
        active_system = _m_posing.current_chain_system(panel_rig, rule)
        controls_width = min(0.27, 0.085 * len(enabled_systems))
        system_split = ik_box.split(factor=controls_width, align=True)
        system_row = system_split.row(align=True)
        for system_name in enabled_systems:
            system_op = system_row.operator(
                'shot_rig.set_chain_system', text=system_name,
                text_ctxt=_m_localization.CONTEXT, depress=active_system == system_name,
            )
            system_op.rule_index = index
            system_op.system = system_name
        if property_key in panel_rig:
            system_split.prop(panel_rig, f'["{property_key}"]', text='', slider=True)
        else:
            system_split.prop(rule, 'ik_fk_blend', text='', slider=True)
        action_split = ik_box.split(factor=controls_width, align=True)
        snap_grid = action_split.grid_flow(columns=len(enabled_systems), even_columns=True, align=True)
        for target_system in enabled_systems:
            target_column = snap_grid.column(align=True)
            if active_system in enabled_systems and target_system != active_system:
                snap_op = target_column.operator('shot_rig.snap_chain_system', text='', icon='SNAP_ON')
                snap_op.rule_index = index
                snap_op.source_system = active_system
                snap_op.target_system = target_system
            else:
                target_column.label(text='')
    if rule.ik:
        options = (action_split if len(enabled_systems) >= 2 else ik_box).row(align=True)
        options.alignment = 'LEFT'
        stretch_value = _m_visibility.runtime_stretch_value(panel_rig, rule)
        options.label(text='IK Stretch', text_ctxt=_m_localization.CONTEXT)
        stretch_toggle = options.operator('shot_rig.toggle_stretch', text='', icon='CHECKBOX_HLT' if stretch_value else 'CHECKBOX_DEHLT', depress=stretch_value)
        stretch_toggle.rule_index = index
        options.separator()
        draw_ik_rotation(options, panel_rig, rule, index)
    if rule.fk and getattr(rule, "damped_track", False):
        draw_dynamics_influence(ik_box, context, panel_rig, rule, "FK")
    if _m_dynamics.tweak_dynamics.enabled(rule):
        draw_dynamics_influence(ik_box, context, panel_rig, rule, "TWEAK")


def draw_dynamics_influence(layout, context, rig, rule, system):
    fk = system == "FK"
    key = _m_dynamics.influence_key(rule) if fk else _m_dynamics.tweak_dynamics.key(rule)
    if key not in rig:
        layout.label(text="Regenerate RIG to enable live Influence", icon='INFO',
                     text_ctxt=_m_localization.CONTEXT)
        return
    row = layout.row(align=True)
    row.enabled = not _m_dynamics.is_baked(rig, system)
    path = _m_common.id_property_path(key)
    row.prop(rig, path, text="FK Dynamics: Influence" if fk else "Tweak Dynamics: Influence", slider=True,
             text_ctxt=_m_localization.CONTEXT)
    bone = getattr(context, "active_pose_bone", None)
    if bone and bone.id_data == rig and bone.select and key in bone:
        row.prop(bone, path, text=bone.name, translate=False, slider=True)
        radius = _m_dynamics.collisions.radius_key(key)
        if radius in bone:
            row.prop(bone, _m_common.id_property_path(radius), text="Radius", text_ctxt=_m_localization.CONTEXT)


# Runtime dependencies are imported after definitions to break import cycles.
from . import blocks as _m_blocks
from . import collections as _m_collections
from . import common as _m_common
from . import localization as _m_localization
from . import constraints as _m_constraints
from . import dynamics as _m_dynamics
from . import operators as _m_operators
from . import pairing as _m_pairing
from . import posing as _m_posing
from . import rig_model as _m_rig_model
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import storage as _m_storage
from . import visibility as _m_visibility

from .common import bl_info
