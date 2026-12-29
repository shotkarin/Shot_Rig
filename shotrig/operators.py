# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig operators."""

import bpy
import json
import re
import uuid
import time
from mathutils import Matrix
from . import common as _m_common
from . import localization as _m_localization
from . import constraints as _m_constraints

class SHOTRIG_OT_snap_link(bpy.types.Operator):
    bl_idname = "shot_rig.snap_link"
    bl_label = "Edit Rotation Compensation"
    bl_description = "Add or remove a rotation compensation link for FK/IK snapping"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    remove_index: bpy.props.IntProperty(default=-1)

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        return bool(props and props.meta_object and context.active_object == props.meta_object
                    and not _m_mechanics.generation_running())

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            return {"CANCELLED"}
        rule = props.bone_rules[self.rule_index]
        if not (rule.ik and rule.fk and rule.snap_mapping and rule.snap_compensate):
            return {"CANCELLED"}
        if self.remove_index == -1:
            rule.snap_links.add()
        elif 0 <= self.remove_index < len(rule.snap_links):
            rule.snap_links.remove(self.remove_index)
        else:
            return {"CANCELLED"}
        _m_storage.save_bone_rules_to_meta(props, props.meta_object, force=True)
        return {"FINISHED"}


class SHOTRIG_OT_add_switch_parent(bpy.types.Operator):
    bl_idname = "shot_rig.add_switch_parent"
    bl_label = "Add Switch Parent"
    bl_description = "Add another META bone to the parent switch"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            _m_common.set_status(
                context,
                (
                    "Problem: Switch Parent field was not added.\n"
                    "Context: The Bone Block no longer exists.\n"
                    "Action: Select the Bone Block and try again."
                ),
                True,
            )
            return {"CANCELLED"}
        props.bone_rules[self.rule_index].switch_parents.add()
        _m_storage.save_bone_rules_to_meta(props, props.meta_object, force=True)
        return {"FINISHED"}

class SHOTRIG_OT_remove_switch_parent(bpy.types.Operator):
    bl_idname = "shot_rig.remove_switch_parent"
    bl_label = "Remove Switch Parent"
    bl_description = "Remove this additional parent"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    parent_index: bpy.props.IntProperty()

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            return {"CANCELLED"}
        parents = props.bone_rules[self.rule_index].switch_parents
        if not 0 <= self.parent_index < len(parents):
            return {"CANCELLED"}
        parents.remove(self.parent_index)
        _m_storage.save_bone_rules_to_meta(props, props.meta_object, force=True)
        return {"FINISHED"}

def place_new_rig_at_source(context, source, rig):
    """Keep the original object space, including its external parent."""
    world = source.matrix_world.copy()
    if source.parent is None:
        rig.matrix_world = world
        context.view_layer.update()
        return
    rig.parent = source.parent
    rig.parent_type = source.parent_type
    rig.parent_bone = source.parent_bone
    rig.parent_vertices = source.parent_vertices
    rig.matrix_parent_inverse = source.matrix_parent_inverse
    rig.matrix_basis = source.matrix_basis
    context.view_layer.update()
    # Object constraints can change the source's evaluated world transform.
    # Store that additional offset in the parent inverse, not in the local
    # TRS (whose decomposition could discard shear from the external parent).
    current = rig.matrix_world.copy()
    if any(abs(a - b) > 1e-6 for row_a, row_b in zip(current, world) for a, b in zip(row_a, row_b)):
        basis = rig.matrix_basis.copy()
        rig.matrix_parent_inverse = (rig.matrix_parent_inverse @ basis @ current.inverted_safe()
                                     @ world @ basis.inverted_safe())
        context.view_layer.update()


class SHOTRIG_OT_new_rig(bpy.types.Operator):
    bl_idname = "shot_rig.new_rig"
    bl_label = "New RIG"
    bl_description = "Create META and RIG armature objects from the selected armature"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        obj = _m_pairing.get_active_armature(context)
        meta_obj, rig_obj = _m_pairing.rig_pair_for_object(obj, repair=False)
        object_is_paired = meta_obj is not None and rig_obj is not None
        return (
            obj is not None
            and _m_common.id_data_is_editable(obj)
            and not _m_mechanics.generation_running()
            and context.mode in {"OBJECT", "EDIT_ARMATURE"}
            and not object_is_paired
            and (not _m_visibility.pair_is_ready(props) or (obj != props.meta_object and obj != props.rig_object))
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        source_obj = _m_pairing.get_active_armature(context)
        if source_obj is None:
            self.report({"ERROR"}, _m_localization.report("Select an Armature object in Object Mode."))
            return {"CANCELLED"}

        confirmed_meta, confirmed_rig = _m_pairing.rig_pair_for_object(
            source_obj,
            repair=False,
        )
        if confirmed_meta is not None and confirmed_rig is not None:
            self.report(
                {"ERROR"},
                _m_localization.report("This Armature already belongs to a Shot_Rig pair."),
            )
            return {"CANCELLED"}

        source_rule_payload = (
            source_obj.get(_m_common.RULE_STORAGE_KEY, "")
            or source_obj.get(_m_common.RULE_STORAGE_BACKUP_KEY, "")
        )
        old_meta = props.meta_object
        if old_meta and old_meta.type == "ARMATURE":
            _m_storage.save_bone_rules_to_meta(props, old_meta)

        _m_visibility.switch_to_object_mode(context)
        context.view_layer.update()
        _m_shapes.ensure_widget_collection(context.scene)
        _m_storage.clear_bone_rule_payload_cache(source_obj)
        _m_pairing.clear_pair_metadata(source_obj)
        _m_common.set_id_property(source_obj, _m_common.META_UID_KEY, uuid.uuid4().hex)
        if source_obj.data.users > 1 or _m_common.id_data_is_library_linked(source_obj.data):
            source_obj.data = source_obj.data.copy()

        base_name = _m_pairing.get_base_name(source_obj.name)
        meta_name = _m_pairing.make_unique_object_name(f"{_m_common.META_PREFIX}{base_name}")
        rig_name = _m_pairing.make_unique_object_name(f"{_m_common.RIG_PREFIX}{base_name}")

        source_obj.name = meta_name
        source_obj.data.name = f"{meta_name}_Data"
        source_obj.data.show_axes = True
        source_obj.data.axes_position = 0.0
        source_obj.data.display_type = "BBONE"
        for source_bone in source_obj.data.bones:
            _m_rig_model.set_bbone_display_size(source_bone, _m_common.BBONE_SIZE_META)
        source_bone_names = tuple(bone.name for bone in source_obj.data.bones)

        rig_data = bpy.data.armatures.new(f"{rig_name}_Data")
        rig_data.name = f"{rig_name}_Data"
        rig_data.display_type = "BBONE"

        rig_obj = bpy.data.objects.new(rig_name, rig_data)
        _m_visibility.link_object_like_source(source_obj, rig_obj)
        place_new_rig_at_source(context, source_obj, rig_obj)

        _m_pairing.ensure_rig_pair_identity(source_obj, rig_obj)
        source_rule_payload = _m_storage.clone_bone_rule_payload_for_meta(
            source_rule_payload,
            source_obj,
        )
        _m_common.set_id_property(source_obj, _m_common.RULE_STORAGE_KEY, source_rule_payload)
        _m_common.set_id_property(source_obj, _m_common.RULE_STORAGE_BACKUP_KEY, source_rule_payload)
        _m_common.set_id_property(
            source_obj,
            _m_common.RULE_STORAGE_EMPTY_CONFIRMED_KEY,
            _m_storage.bone_rule_payload_count(source_rule_payload) == 0,
        )
        _m_storage.cache_bone_rule_payload(source_obj, source_rule_payload)
        _m_pairing.switch_stored_rig_context(
            props,
            meta_obj=source_obj,
            rig_obj=rig_obj,
        )
        _m_storage.save_bone_rules_to_meta(props, source_obj, force=True)

        bound_count, _, skipped_groups = _m_weights.rebind_meshes_to_rig(
            source_obj,
            rig_obj,
            source_bone_names,
            keep_meta_binding=True,
        )
        _m_rig_model.initialize_root_rig(context, rig_obj, source_obj)
        _m_pairing.store_meta_recovery_backup(source_obj, rig_obj)
        _m_pairing.show_pair_objects(source_obj, rig_obj)
        _m_visibility.select_active(context, source_obj)
        bpy.ops.object.mode_set(mode="EDIT")
        _m_mechanics.clear_edit_bone_selection(source_obj)
        status_lines = [
            f"Created {source_obj.name} and {rig_obj.name}",
            (
                f"Meshes kept on META until generation: {bound_count}"
            ),
        ]
        if skipped_groups:
            status_lines.append(
                "Skipped existing DEF groups: " + ", ".join(skipped_groups[:5])
            )
        _m_common.set_status(context, "\n".join(status_lines))

        return {"FINISHED"}

class SHOTRIG_OT_restore_meta(bpy.types.Operator):
    bl_idname = "shot_rig.restore_meta"
    bl_label = "Restore META"
    bl_description = (
        "Restore the deleted META armature and its Bone Blocks from the "
        "recovery copy stored with this RIG"
    )
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        rig_obj = _m_pairing.active_runtime_rig(context) or props.rig_object
        return bool(
            rig_obj is not None
            and rig_obj.type == "ARMATURE"
            and _m_pairing.source_meta_for_rig(rig_obj) is None
            and _m_pairing.meta_can_be_restored(props, rig_obj)
            and _m_common.id_data_is_editable(rig_obj)
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        rig_obj = _m_pairing.active_runtime_rig(context) or props.rig_object
        if rig_obj is None or rig_obj.type != "ARMATURE":
            return {"CANCELLED"}
        _m_visibility.switch_to_object_mode(context)
        stored_meta = props.meta_object
        if (
            stored_meta is not None
            and stored_meta.type == "ARMATURE"
            and not _m_pairing.object_is_scene_linked(stored_meta, context.scene)
            and _m_pairing.ensure_object_linked_like_source(context, rig_obj, stored_meta)
        ):
            meta_obj = stored_meta
            _m_pairing.ensure_rig_pair_identity(meta_obj, rig_obj)
        else:
            meta_obj = _m_pairing.restore_meta_from_recovery_backup(context, rig_obj)
        if meta_obj is None:
            message = (
                "META could not be restored because this RIG has no recovery copy. "
                "Use a backup .blend file or recreate META manually."
            )
            _m_common.set_status(context, message, True)
            return {"CANCELLED"}
        _m_pairing.switch_stored_rig_context(
            props,
            meta_obj=meta_obj,
            rig_obj=rig_obj,
        )
        _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True)
        _m_pairing.store_meta_recovery_backup(meta_obj, rig_obj)
        vertex_group_result = _m_weights.set_pair_vertex_group_mode(
            meta_obj,
            rig_obj,
            "META",
            discover=True,
        )
        _m_pairing.show_pair_objects(meta_obj, rig_obj)
        _m_visibility.select_active(context, meta_obj)
        if bpy.ops.object.mode_set.poll():
            bpy.ops.object.mode_set(mode="EDIT")
        vertex_group_warning = _m_weights.vertex_group_switch_warning(vertex_group_result)
        _m_common.set_status(
            context,
            (
                f"Result: META restored as {meta_obj.name}.\n"
                f"Context: Bone Blocks and META settings recovered from {rig_obj.name}.\n"
                "Action: Review the restored META, then use Generate RIG when needed."
                + (
                    "\nWARNING: Vertex Groups need attention: "
                    + vertex_group_warning
                    if vertex_group_warning
                    else ""
                )
            ),
            severity="WARNING" if vertex_group_warning else "INFO",
        )
        return {"FINISHED"}

GENERATED_CONTROL_PREFIXES = (
    _m_common.FK_PREFIX,
    _m_common.IK_PREFIX,
    _m_common.SPL_PREFIX,
    *_m_common.SIMPLE_CONTROL_PREFIXES,
    _m_common.TWEAK_START_PREFIX,
    _m_common.TWEAK_END_PREFIX,
    _m_common.TWEAK_MERGED_PREFIX,
    _m_common.BBSH_PREFIX,
    _m_common.BBEH_PREFIX,
)

def generated_control_kind(bone_name):
    if bone_name == _m_common.ROOT_BONE_NAME:
        return "ROOT"
    for prefix in GENERATED_CONTROL_PREFIXES:
        if bone_name.startswith(prefix):
            return prefix
    return ""

def generated_control_pose_bones(rig_obj):
    if rig_obj is None or rig_obj.type != "ARMATURE" or rig_obj.pose is None:
        return []
    return [
        pose_bone
        for pose_bone in rig_obj.pose.bones
        if generated_control_kind(pose_bone.name)
    ]

def normalized_generated_source_name(bone_name):
    for prefix in GENERATED_CONTROL_PREFIXES:
        if not bone_name.startswith(prefix):
            continue
        source_name = _m_common.source_name_from_generated(
            bone_name,
            prefix,
            suffixes=("_Target", "_Parent", "_PoleTarget", "_SD"),
        )
        base_name, side_suffix = _m_common.split_side_suffix(source_name)
        base_name = re.sub(r"\.\d{3}$", "", base_name)
        return f"{base_name}{side_suffix}"
    return ""

def mechanism_only_sources(rule_map):
    """These META sources generate one authored MCH, not internal solver bones."""
    return {
        name for name, rule in rule_map.items()
        if not any((rule.deform, rule.fk, rule.ik, rule.spline_ik, rule.target, rule.tweak))
    }


def collection_editable_pose_bones(rig_obj, rule_map):
    bones = generated_control_pose_bones(rig_obj)
    if rig_obj is not None and rig_obj.pose is not None:
        bones.extend(
            bone for name in sorted(mechanism_only_sources(rule_map))
            if (bone := rig_obj.pose.bones.get(_m_common.MCH_PREFIX + name)) is not None
        )
    return bones


def generated_service_collection_sources(rig_obj, rule_map):
    """Resolve service bones to their META owner, including subdivided segments."""
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return {}
    result = {}
    for read_map in (_m_weights.rig_deform_segment_map, _m_weights.rig_org_segment_map):
        for source, names in read_map(rig_obj).items():
            if source in rule_map:
                result.update((name, source) for name in names if name in rig_obj.data.bones)
    for bone in rig_obj.data.bones:
        if bone.name.startswith(_m_common.MCH_PREFIX):
            source = bone.get(_m_visibility.MECHANISM_COLLECTION_SOURCE_KEY,
                              bone.name.removeprefix(_m_common.MCH_PREFIX))
            if source in rule_map:
                result[bone.name] = source
    return result


SYSTEM_EYE_HIDE = "shot_rig_system_eye_hide"


def sync_system_eyes(meta, rig, rules):
    """Layer system visibility over native pose hiding and collection visibility."""
    if not meta or not rig or not rig.pose:
        return
    hidden = {rule.as_pointer() for kind, _, rule in _m_blocks.generated_ui_block_entries(rules)
              if kind == "SYSTEM" and rule.generated_ui_hidden}
    names = set()
    if hidden:
        rule_map = _m_rig_model.build_rule_map(meta, rules)
        sources = {source for source, rule in rule_map.items() if rule.as_pointer() in hidden}
        names.update(name for name, source in generated_service_collection_sources(rig, rule_map).items()
                     if source in sources)
        for bone in generated_control_pose_bones(rig):
            try:
                source = json.loads(bone.get(_m_common.FAST_SHAPE_BINDING_KEY, "{}")).get("source")
            except (ValueError, TypeError, AttributeError):
                continue
            if source in sources and bone.name != _m_common.ROOT_BONE_NAME:
                names.add(bone.name)

        # Runtime bindings include unshaped IK links and shared targets.
        # A shared control stays available if any consumer is still shown.
        hidden_keys = {_m_visibility.ik_fk_property_key(rule) for rule in rules
                       if rule.as_pointer() in hidden}
        shared = set()
        for key in rig.keys():
            if key.startswith("shot_rig_visibility_") and key.endswith("_blend"):
                dest = names if rig[key] in hidden_keys else shared
                for system in ("fk", "ik", "spl"):
                    dest.update(rig.get(key[:-6] + "_" + system + "_bones", "").splitlines())
        names.difference_update(shared)
    for bone in rig.pose.bones:
        if bone.name in names:
            if not bone.hide:
                bone[SYSTEM_EYE_HIDE] = True
                bone.hide = True
        elif bone.get(SYSTEM_EYE_HIDE):
            bone.hide = False
            del bone[SYSTEM_EYE_HIDE]


def legacy_collection_homes(meta_obj, rig_obj, rules, rule_map, service_sources):
    """Reconstruct unambiguous homes in rigs without a recorded baseline."""
    groups = _m_rig_model.build_collection_group_map(meta_obj, rules)
    subgroups = _m_rig_model.build_collection_group_map(meta_obj, rules, "subcollection_group")
    result = {}
    sources = {f"CTRL-{name}": name for name, rule in rule_map.items() if rule.target} | service_sources
    for bone_name, source in sources.items():
        kind = bone_name.split("-", 1)[0]
        if kind == "MCH" and bone_name != f"MCH-{source}":
            continue  # Solver helpers can have a different generated home.
        group = subgroups.get(source) or groups.get(source, "")
        home = _m_visibility.bone_collection_name(kind, group)[0]
        if kind == "CTRL" and _m_rig_model.rule_hides_generated_features(meta_obj, rule_map[source], source):
            home = f"Hidden ({home})"
        if _m_visibility.find_bone_collection(rig_obj.data, home) is not None:
            result[bone_name] = (home,)
    return result


def ik_target_keep_override(meta_obj, recipe, rule_map, option):
    """An explicit successor block owns the IK target's shapes and relations settings."""
    if not isinstance(recipe, dict) or recipe.get("mode") != "ik_target":
        return None
    source = recipe.get("transform_source")
    rule = rule_map.get(source)
    if rule is not None and _m_shapes.resolved_rule_bone_name(meta_obj, rule) == source:
        return _m_rules.keeps_rig_override(rule, option)
    return None


def preserved_shape_control_names(meta_obj, rig_obj, rules, rule_map=None):
    return preserved_override_control_names(meta_obj, rig_obj, rules, "shapes", rule_map)

def preserved_override_control_names(meta_obj, rig_obj, rules, option, rule_map=None):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return set()
    if rule_map is None:
        rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    preserved_source_names = {
        source_name
        for source_name, rule in rule_map.items()
        if _m_rules.keeps_rig_override(rule, option)
    }
    if not preserved_source_names:
        return set()

    special_names = set()
    for rule in rules:
        if not _m_rules.keeps_rig_override(rule, option):
            continue
        source_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        if not source_name:
            continue
        special_names.update({
            _m_common.ik_parent_bone_name(source_name),
            _m_common.ik_target_bone_name(source_name),
            _m_common.ik_pole_bone_name(source_name),
            _m_common.automatic_ik_pole_bone_name(source_name, rule.block_label),
        })

    result = set()
    for pose_bone in collection_editable_pose_bones(rig_obj, rule_map):
        # The recipe distinguishes a separate successor from the chain owner
        # and disambiguates real .001 names from generated segment suffixes.
        try:
            recipe = json.loads(pose_bone.get(_m_common.FAST_SHAPE_BINDING_KEY, "{}"))
            source_name = recipe.get("source", "")
        except (AttributeError, TypeError, ValueError):
            recipe = {}
            source_name = ""
        keep_override = ik_target_keep_override(meta_obj, recipe, rule_map, option)
        if keep_override is not None:
            if keep_override:
                result.add(pose_bone.name)
            continue
        if not source_name:
            if pose_bone.name.startswith(_m_common.MCH_PREFIX):
                source_name = pose_bone.name.removeprefix(_m_common.MCH_PREFIX)
        if not source_name:
            prefix = generated_control_kind(pose_bone.name)
            exact = _m_common.source_name_from_generated(
                pose_bone.name, prefix, suffixes=("_Target", "_Parent", "_PoleTarget", "_SD"),
            )
            source_name = exact if exact in rule_map else normalized_generated_source_name(pose_bone.name)
        if source_name in preserved_source_names or pose_bone.name in special_names:
            result.add(pose_bone.name)
    return result


def snapshot_pose_bone_custom_shape(pose_bone):
    shape = getattr(pose_bone, "custom_shape", None)
    transform = getattr(pose_bone, "custom_shape_transform", None)
    values = {
        "custom_shape_name": shape.name if shape else "",
        "custom_shape_transform_name": transform.name if transform else "",
    }
    if transform and (effect := transform.constraints.get(_m_common.FK_DYNAMICS_CONSTRAINT)):
        helper = pose_bone.id_data.data.bones.get(getattr(effect, "subtarget", ""))
        if helper and helper.get("shot_rig_dynamic_input") == pose_bone.name:
            # The live widget follows ORG only while the generated solver exists.
            values.pop("custom_shape_transform_name")
    if hasattr(pose_bone, "hide"):
        values["pose_hide"] = bool(pose_bone.hide and not pose_bone.get(SYSTEM_EYE_HIDE))
    for identifier in (
        "custom_shape_scale_xyz",
        "custom_shape_translation",
        "custom_shape_rotation_euler",
    ):
        if hasattr(pose_bone, identifier):
            values[identifier] = tuple(getattr(pose_bone, identifier))
    for identifier in (
        "custom_shape_wire_width",
        "use_custom_shape_bone_size",
        "use_transform_at_custom_shape",
        "use_transform_around_custom_shape",
    ):
        if hasattr(pose_bone, identifier):
            values[identifier] = getattr(pose_bone, identifier)

    color = getattr(pose_bone, "color", None)
    if color is not None:
        values["color_palette"] = color.palette
        if color.palette == "CUSTOM":
            values["color_normal"] = tuple(color.custom.normal)
            values["color_select"] = tuple(color.custom.select)
            values["color_active"] = tuple(color.custom.active)

    data_bone = getattr(pose_bone, "bone", None)
    if data_bone is not None:
        for identifier in (
            "hide",
            "hide_select",
            "show_wire",
            "display_type",
        ):
            if hasattr(data_bone, identifier):
                values[f"bone_{identifier}"] = getattr(data_bone, identifier)
        data_color = getattr(data_bone, "color", None)
        if data_color is not None:
            values["bone_color_palette"] = data_color.palette
            if data_color.palette == "CUSTOM":
                values["bone_color_normal"] = tuple(data_color.custom.normal)
                values["bone_color_select"] = tuple(data_color.custom.select)
                values["bone_color_active"] = tuple(data_color.custom.active)
    return values

def remember_built_control_collections(meta_obj, rig_obj, rules):
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    names = {bone.name for bone in collection_editable_pose_bones(rig_obj, rule_map)}
    names.update(generated_service_collection_sources(rig_obj, rule_map))
    for name in names:
        bone = rig_obj.data.bones[name]
        if _m_common.BONE_VISIBILITY_COLLECTIONS_KEY in bone:
            continue
        _m_common.set_id_property(bone, _m_visibility.BUILT_CONTROL_COLLECTIONS_KEY,
                                  "\n".join(sorted(collection.name for collection in bone.collections)))


def snapshot_control_collection_override(bone, legacy_homes=None):
    members = {collection.name: collection for collection in bone.collections}
    names = tuple(filter(None, str(bone.get(_m_common.BONE_VISIBILITY_COLLECTIONS_KEY, "")).splitlines()))
    if names:
        family = _m_visibility.automatic_control_collection_family(names)
        replace = _m_visibility.has_manual_control_collection_assignment(bone, family, members)
        retained = members.keys() if replace else members.keys() - family
        if not replace and not retained:
            return None
    else:
        built = bone.get(_m_visibility.BUILT_CONTROL_COLLECTIONS_KEY)
        if built is None and legacy_homes is not None and bone.name in legacy_homes:
            built = "\n".join(legacy_homes[bone.name])
        if built is not None:
            if set(built.splitlines()) == members.keys():
                return None
        else:
            # Older rigs have no record of the generated layout. Collections
            # matching the control type are presumed to be its generated homes.
            kind = (generated_control_kind(bone.name).rstrip("-") or bone.name.split("-", 1)[0]).upper()
            kind = {"TWEAKS": "TWEAK", "TWEAKE": "TWEAK", "BBSH": "BB", "BBEH": "BB"}.get(kind, kind)
            if members and all(
                (name[8:-1] if _m_collections.is_hidden_rig_collection(collection) else name)
                .split("-", 1)[0].upper() == kind
                for name, collection in members.items()
            ):
                return None
        replace, retained = True, members.keys()

    def path(collection):
        items = []
        while collection is not None:
            items.append((collection.name, _m_collections.bone_collection_is_visible(collection)))
            collection = collection.parent
        return tuple(reversed(items))

    return replace, tuple(path(members[name]) for name in sorted(retained))


def restore_control_collection_override(bone, override):
    replace, paths = override
    armature = bone.id_data
    collections = []
    for path in paths:
        parent = None
        for name, visible in path:
            collection = _m_visibility.find_bone_collection(armature, name)
            if collection is None:
                collection = armature.collections.new(name, parent=parent)
                _m_collections.set_bone_collection_visible(collection, visible)
            parent = collection
        collections.append(parent)
    # Assign first: a failed assignment must not strip its generated home.
    for collection in collections:
        if not collection.assign(bone) and not _m_visibility.bone_collection_contains(collection, bone):
            raise RuntimeError("Could not restore the manual bone collection.")
    if replace:
        for collection in tuple(bone.collections):
            if collection not in collections:
                collection.unassign(bone)
        if bone.get(_m_common.BONE_VISIBILITY_COLLECTIONS_KEY):
            _m_common.set_id_property(bone, _m_visibility.KEEP_CONTROL_COLLECTIONS_KEY,
                                      True, overridable=False)


def reset_unpreserved_control_collections(meta_obj, rig_obj, rules):
    """Fast refresh: restore memberships only, never recreate rig bones."""
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    keep = preserved_shape_control_names(meta_obj, rig_obj, rules, rule_map)
    service_sources = generated_service_collection_sources(rig_obj, rule_map)
    keep.update(name for name, source in service_sources.items()
                if _m_rules.keeps_rig_override(rule_map[source], "shapes"))
    bone_names = dict.fromkeys(bone.name for bone in collection_editable_pose_bones(rig_obj, rule_map))
    bone_names.update(dict.fromkeys(service_sources))
    legacy_homes = None
    plan = []
    for name in bone_names:
        if name in keep:
            continue
        bone = rig_obj.data.bones[name]
        built = bone.get(_m_visibility.BUILT_CONTROL_COLLECTIONS_KEY)
        homes = str(bone.get(_m_common.BONE_VISIBILITY_COLLECTIONS_KEY, "")).splitlines()
        if built is None and not homes:
            if legacy_homes is None:
                legacy_homes = legacy_collection_homes(meta_obj, rig_obj, rules, rule_map, service_sources)
            if bone.name in legacy_homes:
                built = "\n".join(legacy_homes[bone.name])
        if snapshot_control_collection_override(bone, legacy_homes) is None and not (
                homes and bone.get("shot_rig_preserved_hide", False)):
            continue
        if homes:
            previous = bone.get(_m_visibility.AUTO_CONTROL_COLLECTIONS_KEY, "")
            last_auto = previous.splitlines()
            previous_collections = [_m_visibility.find_bone_collection(rig_obj.data, name) for name in last_auto]
            # The runtime updater will move to the correct side for the
            # current blend after the generated homes have been restored.
            names = last_auto if last_auto and all(previous_collections) else homes
        elif built is not None:
            names = built.splitlines()
        else:
            # A legacy, non-runtime control has no record of its original
            # membership. Full Generate establishes a reliable baseline.
            raise ValueError("The original Bone Collections are unavailable. Use Generate RIG to restore them.")
        destination = [_m_visibility.find_bone_collection(rig_obj.data, name) for name in names]
        if any(collection is None for collection in destination):
            raise ValueError("The original Bone Collections are unavailable. Use Generate RIG to restore them.")
        plan.append((bone, homes, names, destination))
    for bone, homes, names, destination in plan:
        for collection in destination:
            collection.assign(bone)
        for collection in tuple(bone.collections):
            if collection not in destination:
                collection.unassign(bone)
        if homes:
            _m_common.set_id_property(bone, _m_visibility.AUTO_CONTROL_COLLECTIONS_KEY,
                                      "\n".join(sorted(names)), overridable=False)
            _m_common.delete_id_property(bone, _m_visibility.KEEP_CONTROL_COLLECTIONS_KEY)
            _m_common.delete_id_property(bone, "shot_rig_preserved_hide")
    if plan:
        _m_common.IK_FK_VISIBILITY_CACHE.pop(rig_obj.as_pointer(), None)
        _m_visibility.update_ik_fk_collection_visibility(rig_obj)


def snapshot_preserved_rig_shapes(meta_obj, rig_obj, rules):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return {}
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    shape_names = preserved_shape_control_names(meta_obj, rig_obj, rules, rule_map)
    service_sources = generated_service_collection_sources(rig_obj, rule_map)
    service_names = {name for name, source in service_sources.items()
                     if _m_rules.keeps_rig_override(rule_map[source], "shapes")}
    if not shape_names and not service_names:
        return {}
    snapshot = {}
    legacy_homes = legacy_collection_homes(meta_obj, rig_obj, rules, rule_map, service_sources)
    for bone_name in shape_names | service_names:
        bone = rig_obj.pose.bones.get(bone_name)
        if bone is None:
            continue
        values = snapshot_pose_bone_custom_shape(bone) if bone_name in shape_names else {}
        override = snapshot_control_collection_override(bone.bone, legacy_homes)
        if override is not None:
            values["collections"] = override
        automatic_membership = bone.bone.get(_m_visibility.AUTO_CONTROL_COLLECTIONS_KEY, "")
        if (automatic_membership.startswith("Hidden (")
                and not bone.bone.get("shot_rig_preserved_hide", False)):
            # FK/IK visibility changes Bone.hide as well as collection
            # membership. Do not turn that transient state into a saved hide.
            values.pop("bone_hide", None)
        if values:
            snapshot[bone_name] = values
    return snapshot

def restore_preserved_rig_shapes(rig_obj, snapshot):
    restored = 0
    skipped = 0
    for bone_name, values in snapshot.items():
        pose_bone = rig_obj.pose.bones.get(bone_name)
        if pose_bone is None:
            skipped += 1
            continue
        try:
            if "custom_shape_name" in values:
                shape_name = values["custom_shape_name"]
                pose_bone.custom_shape = bpy.data.objects.get(shape_name) if shape_name else None
            if "custom_shape_transform_name" in values:
                transform_name = values["custom_shape_transform_name"]
                pose_bone.custom_shape_transform = rig_obj.pose.bones.get(transform_name) if transform_name else None
            for identifier in (
                "custom_shape_scale_xyz",
                "custom_shape_translation",
                "custom_shape_rotation_euler",
                "custom_shape_wire_width",
                "use_custom_shape_bone_size",
                "use_transform_at_custom_shape",
                "use_transform_around_custom_shape",
            ):
                if identifier in values and hasattr(pose_bone, identifier):
                    setattr(pose_bone, identifier, values[identifier])
            color = getattr(pose_bone, "color", None)
            if color is not None and "color_palette" in values:
                color.palette = values["color_palette"]
                if color.palette == "CUSTOM":
                    color.custom.normal = values["color_normal"]
                    color.custom.select = values["color_select"]
                    color.custom.active = values["color_active"]
            if "pose_hide" in values and hasattr(pose_bone, "hide"):
                pose_bone.hide = bool(values["pose_hide"])
            data_bone = getattr(pose_bone, "bone", None)
            if data_bone is not None:
                for identifier in (
                    "hide",
                    "hide_select",
                    "show_wire",
                    "display_type",
                ):
                    key = f"bone_{identifier}"
                    if key in values and hasattr(data_bone, identifier):
                        setattr(data_bone, identifier, values[key])
                if "bone_hide" in values:
                    data_bone["shot_rig_preserved_hide"] = bool(
                        values["bone_hide"]
                    )
                if "collections" in values:
                    restore_control_collection_override(data_bone, values["collections"])
                data_color = getattr(data_bone, "color", None)
                if data_color is not None and "bone_color_palette" in values:
                    data_color.palette = values["bone_color_palette"]
                    if data_color.palette == "CUSTOM":
                        data_color.custom.normal = values["bone_color_normal"]
                        data_color.custom.select = values["bone_color_select"]
                        data_color.custom.active = values["bone_color_active"]
            restored += 1
        except (AttributeError, TypeError, ValueError, RuntimeError, ReferenceError):
            skipped += 1
    return restored, skipped

def constraint_record_map(rig_obj, key):
    try:
        record = json.loads(rig_obj.get(key, "{}"))
    except (TypeError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def preserved_constraint_control_names(meta_obj, rig_obj, rules, bindings=None):
    if rig_obj is None or rig_obj.type != "ARMATURE":
        return set()
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    preserved_source_names = {
        source_name
        for source_name, rule in rule_map.items()
        if _m_rules.keeps_rig_override(rule, "constraints")
    }
    if not preserved_source_names:
        return set()

    special_names = set()
    for rule in rules:
        if not _m_rules.keeps_rig_override(rule, "constraints"):
            continue
        source_name = _m_shapes.resolved_rule_bone_name(meta_obj, rule)
        if not source_name:
            continue
        special_names.update({
            _m_common.ik_parent_bone_name(source_name),
            _m_common.ik_target_bone_name(source_name),
            _m_common.ik_pole_bone_name(source_name),
            _m_common.automatic_ik_pole_bone_name(source_name, rule.block_label),
        })

    if bindings is None:
        bindings = constraint_record_map(rig_obj, _m_common.FAST_CONSTRAINT_BINDINGS_KEY)
    # Bindings identify the real META source, including names with .001,
    # foot successors, and mechanism-only MCH/ORG destinations.
    result = {name for name, binding in bindings.items() if binding[0] in preserved_source_names}
    for pose_bone in collection_editable_pose_bones(rig_obj, rule_map):
        name = pose_bone.name
        if name in bindings:
            continue
        prefix = generated_control_kind(name) or _m_common.MCH_PREFIX
        exact = _m_common.source_name_from_generated(name, prefix, ("_Target", "_Parent", "_PoleTarget", "_SD"))
        source_name = exact if exact in rule_map else normalized_generated_source_name(name)
        if source_name in preserved_source_names or name in special_names:
            result.add(name)
    return result

def constraint_is_shot_rig_managed(owner_bone, constraint, rig_obj):
    if constraint.name.startswith(_m_common.BB_GUIDE_CONSTRAINT_PREFIX):
        return True
    if constraint.type == "IK" and constraint.name == "IK" and owner_bone.name.startswith(_m_common.IK_PREFIX):
        source = owner_bone.name.removeprefix(_m_common.IK_PREFIX)
        if rig_obj.pose.bones.get(_m_common.ik_target_bone_name(source)) is not None:
            return True
    if constraint.name in _m_common.SHOT_RIG_MANAGED_CONSTRAINT_NAMES:
        return True
    if owner_bone.name.startswith((_m_common.BBSH_PREFIX, _m_common.BBEH_PREFIX)):
        target = getattr(constraint, "target", None)
        subtarget = getattr(constraint, "subtarget", "")
        if target == rig_obj and subtarget.startswith(
            (_m_common.TWEAK_START_PREFIX, _m_common.TWEAK_END_PREFIX, _m_common.TWEAK_MERGED_PREFIX)
        ):
            return True
    return False

def snapshot_constraint_pointer(value, rig_obj):
    if value is None:
        return None
    if value == rig_obj:
        return {"is_rig": True, "name": rig_obj.name}
    return {
        "is_rig": False,
        "name": getattr(value, "name", ""),
        "id_type": value.__class__.__name__,
    }

def snapshot_pose_constraint(constraint, rig_obj):
    values = {
        "name": constraint.name,
        "type": constraint.type,
        "properties": {},
        "pointers": {},
        "targets": [],
    }
    for prop in constraint.bl_rna.properties:
        identifier = prop.identifier
        if identifier in {"rna_type", "type", "name", "targets", "action_slot"} or prop.is_readonly:
            continue
        try:
            value = getattr(constraint, identifier)
            if prop.type == "POINTER":
                values["pointers"][identifier] = snapshot_constraint_pointer(
                    value,
                    rig_obj,
                )
            elif prop.type != "COLLECTION":
                if isinstance(value, Matrix):
                    value = [list(row) for row in value]
                elif getattr(prop, "is_array", False):
                    value = list(value)
                values["properties"][identifier] = value
        except (AttributeError, TypeError, ValueError, ReferenceError):
            continue
    if constraint.type == "ACTION":
        slot = constraint.action_slot
        values["action_slot"] = slot.handle if slot is not None else None
    if constraint.type == "ARMATURE":
        for target in constraint.targets:
            values["targets"].append({
                "target": snapshot_constraint_pointer(target.target, rig_obj),
                "subtarget": target.subtarget,
                "weight": target.weight,
            })
    return values

def snapshot_preserved_rig_constraints(meta_obj, rig_obj, rules, scratch):
    if rig_obj is None:
        return {}, 0
    bindings = constraint_record_map(rig_obj, _m_common.FAST_CONSTRAINT_BINDINGS_KEY)
    copies = constraint_record_map(rig_obj, _m_common.RIG_META_CONSTRAINT_MAP_KEY)
    names = preserved_constraint_control_names(meta_obj, rig_obj, rules, bindings)
    # Pre-0.58 generated aims had Blender's default name. Only discard
    # those matching the previously built block and its own FK child.
    cache = constraint_record_map(rig_obj, _m_common.FAST_RIG_CACHE_KEY) if names else {}
    legacy_aims = set()
    if cache and not cache.get("fk_aim_layout"):
        try:
            fields = _m_generation.FAST_RIG_STRUCTURE_FIELDS
            blocks = json.loads(cache["meta"])[1]
            aimed = {row[fields.index("bone_uid")] or row[fields.index("bone_name")]
                     for row, _ in blocks if row[fields.index("fk")] and row[fields.index("damped_track")]}
            legacy_aims = {_m_common.FK_PREFIX + entry["source_name"] for entry in cache["specs"]
                           if entry["rule_key"] in aimed}
        except (KeyError, ValueError, IndexError, TypeError):
            pass
    snapshot = {}
    by_path = {}
    ignored = 0
    for bone_name in names:
        pose_bone = rig_obj.pose.bones.get(bone_name)
        if pose_bone is None:
            continue
        constraints = []
        for constraint in pose_bone.constraints:
            copied = [constraint.name, constraint.type] in copies.get(bone_name, ())
            if (not copied and bone_name in legacy_aims and constraint.type == "DAMPED_TRACK"
                    and constraint.name == "Damped Track" and constraint.target == rig_obj
                    and constraint.subtarget.startswith(_m_common.FK_PREFIX)
                    and any(child.name == constraint.subtarget for child in pose_bone.children)):
                ignored += 1
                continue
            if not copied and constraint_is_shot_rig_managed(pose_bone, constraint, rig_obj):
                ignored += 1
                continue
            values = snapshot_pose_constraint(constraint, rig_obj)
            by_path[constraint.path_from_id()] = values
            if copied:
                values["meta_binding"] = bindings.get(bone_name)
            constraints.append(values)
        if constraints:
            snapshot[bone_name] = constraints
    if by_path and rig_obj.animation_data:
        mapped = _m_snap_mapping.state(rig_obj).get("managed", {})
        # Edit-bone removal invalidates the original FCurves. Keep native
        # copies, including variables, modifiers and keyframes, outside the
        # scene until the matching constraint has passed the restore checks.
        backup = None
        for curve in rig_obj.animation_data.drivers:
            owner, _, _prop = curve.data_path.rpartition(".")
            values = by_path.get(owner)
            if values is None and ".targets[" in owner:
                # Armature constraint target weights are nested RNA paths.
                values = by_path.get(owner.rpartition(".targets[")[0])
            if values is None:
                continue
            record = mapped.get(curve.data_path)
            if record and _m_snap_mapping.managed_curve(curve, rig_obj, record):
                # The generated IK multiplier is not a user override. Keep
                # the undriven strength, not the sampled FK value of zero.
                values["properties"]["influence"] = record["strength"]
                continue
            if backup is None:
                backup = scratch.objects.new("Constraint drivers", None).animation_data_create().drivers
            values.setdefault("drivers", []).append(backup.from_existing(src_driver=curve))
    return snapshot, ignored

def resolve_constraint_pointer(values, rig_obj):
    if not values:
        return None
    if values.get("is_rig"):
        return rig_obj
    name = values.get("name", "")
    collection_name = {"Object": "objects", "Action": "actions",
                       "CacheFile": "cache_files", "MovieClip": "movieclips"}.get(values.get("id_type"))
    collection = getattr(bpy.data, collection_name, None) if collection_name else None
    return collection.get(name) if collection is not None and name else None


def saved_constraint_targets_exist(values, pointers, rig_obj):
    properties = values.get("properties", {})

    def exists(saved_target, target, subtarget):
        if saved_target is None:
            return True
        if target is None:
            return False
        return not subtarget or getattr(target, "type", None) != "ARMATURE" or subtarget in target.pose.bones

    for target_field, bone_field in (
        ("target", "subtarget"),
        ("pole_target", "pole_subtarget"),
        ("space_object", "space_subtarget"),
        ("target_space_object", "target_space_subtarget"),
        ("owner_space_object", "owner_space_subtarget"),
    ):
        if not exists(values.get("pointers", {}).get(target_field), pointers.get(target_field),
                      properties.get(bone_field, "")):
            return False
    for entry in values["targets"]:
        if not exists(entry["target"], resolve_constraint_pointer(entry["target"], rig_obj), entry["subtarget"]):
            return False
    return not values.get("pointers", {}).get("action") or pointers.get("action") is not None

def restore_preserved_rig_constraints(rig_obj, snapshot):
    restored = 0
    skipped = 0
    bindings = constraint_record_map(rig_obj, _m_common.FAST_CONSTRAINT_BINDINGS_KEY)
    copies = constraint_record_map(rig_obj, _m_common.RIG_META_CONSTRAINT_MAP_KEY)
    for bone_name, constraint_values in snapshot.items():
        pose_bone = rig_obj.pose.bones.get(bone_name)
        if pose_bone is None:
            skipped += len(constraint_values)
            continue
        for values in constraint_values:
            try:
                constraint = pose_bone.constraints.get(values["name"])
                signature = [values["name"], values["type"]]
                if "meta_binding" in values:
                    old_binding = values["meta_binding"]
                    if (constraint is None or signature not in copies.get(bone_name, ())
                            or (old_binding is not None and old_binding != bindings.get(bone_name))):
                        skipped += 1
                        continue
                elif constraint is not None and (
                    signature in copies.get(bone_name, ())
                    or constraint_is_shot_rig_managed(pose_bone, constraint, rig_obj)
                ):
                    skipped += 1
                    continue
                if constraint is not None and constraint.type != values["type"]:
                    skipped += 1
                    continue
                pointers = {identifier: resolve_constraint_pointer(pointer, rig_obj)
                            for identifier, pointer in values.get("pointers", {}).items()}
                properties = values.get("properties", {})
                if not saved_constraint_targets_exist(values, pointers, rig_obj):
                    skipped += 1
                    continue
                if constraint is None:
                    constraint = pose_bone.constraints.new(type=values["type"])
                constraint.name = values["name"]
                for identifier, pointer in pointers.items():
                    if hasattr(constraint, identifier):
                        try:
                            setattr(
                                constraint,
                                identifier,
                                pointer,
                            )
                        except (AttributeError, TypeError, ValueError):
                            pass
                if constraint.type == "ARMATURE":
                    while constraint.targets:
                        constraint.targets.remove(constraint.targets[-1])
                    for target_values in values.get("targets", []):
                        target = constraint.targets.new()
                        target.target = resolve_constraint_pointer(
                            target_values.get("target"),
                            rig_obj,
                        )
                        target.subtarget = target_values.get("subtarget", "")
                        target.weight = target_values.get("weight", 0.0)
                # Assigning a Target can make Blender reset target_space to
                # WORLD. Restore all non-pointer settings after targets, and
                # apply coordinate spaces last so constraint preservation keeps
                # the exact Local Space / Owner Orientation configuration.
                property_order = [
                    identifier
                    for identifier in properties
                    if identifier not in {"target_space", "owner_space"}
                ]
                property_order.extend(
                    identifier
                    for identifier in ("target_space", "owner_space")
                    if identifier in properties
                )
                for identifier in property_order:
                    if hasattr(constraint, identifier):
                        try:
                            value = properties[identifier]
                            # RNA interprets raw matrix sequences in column-major order.
                            if isinstance(getattr(constraint, identifier), Matrix):
                                value = Matrix(value)
                            setattr(constraint, identifier, value)
                        except (AttributeError, TypeError, ValueError):
                            pass
                if constraint.type == "ACTION" and constraint.action is not None and "action_slot" in values:
                    slot = next((slot for slot in constraint.action.slots if slot.handle == values["action_slot"]), None)
                    constraint.action_slot = slot
                if values.get("drivers"):
                    drivers = rig_obj.animation_data_create().drivers
                    for curve in values["drivers"]:
                        # A fresh META copy can already occupy this channel.
                        old = drivers.find(curve.data_path, index=curve.array_index)
                        if old is not None:
                            drivers.remove(old)
                        drivers.from_existing(src_driver=curve)
                restored += 1
            except (AttributeError, TypeError, ValueError, RuntimeError, ReferenceError):
                skipped += 1
    return restored, skipped

class SHOTRIG_OT_rename_property_label(bpy.types.Operator):
    bl_idname = "shot_rig.rename_property_label"
    bl_label = "Rename Property Label"
    bl_description = "Change only the displayed label; preserve the property key and drivers"
    bl_options = {"UNDO"}

    rule_index: bpy.props.IntProperty()
    property_key: bpy.props.StringProperty()
    label: bpy.props.StringProperty(description="Enter the label shown in Generated RIG. The property key does not change.", name="Display Name")

    def invoke(self, context, event):
        rule = _m_common.get_props(context).bone_rules[self.rule_index]
        self.label = custom_property_labels(rule).get(self.property_key, self.property_key)
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        props = _m_common.get_props(context)
        if not 0 <= self.rule_index < len(props.bone_rules):
            return {'CANCELLED'}
        rule = props.bone_rules[self.rule_index]
        labels = custom_property_labels(rule)
        labels[self.property_key] = self.label.strip() or self.property_key
        rule.custom_properties_ui_labels = json.dumps(labels, ensure_ascii=False)
        return {'FINISHED'}

def custom_property_labels(rule):
    try:
        labels = json.loads(rule.custom_properties_ui_labels)
        return labels if isinstance(labels, dict) else {}
    except (ValueError, TypeError):
        return {}

class SHOTRIG_OT_generate(bpy.types.Operator):
    bl_idname = "shot_rig.generate"
    bl_label = "Generate RIG"
    bl_description = "Rebuild the RIG armature from the META armature"
    bl_options = {"UNDO"}

    reuse_ik_angles: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        if properties.reuse_ik_angles:
            return _m_localization.tooltip(
                "Refresh shapes, colors, constraints and unprotected weights without resetting the pose. Transform locks always follow META, even with Keep RIG Overrides. Structural changes require Generate RIG."
            )
        return _m_localization.tooltip(
            "Rebuild the rig from META. Keep compatible control transforms and switches when the RIG has animation. Without animation, reset the manual pose and switches."
        )

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        return not _m_mechanics.generation_running() and props.meta_object is not None and props.meta_object.type == "ARMATURE"

    def start_generation(self, context):
        self._iterator = self.generation_steps(context)
        self._timer = None
        self._window_manager = context.window_manager
        self._window, self._area, self._region = context.window, context.area, context.region
        _m_common.GENERATION_PROGRESS.clear()
        _m_common.GENERATION_PROGRESS.update(running=True, operator=self, scene=context.scene.as_pointer(),
                                   meta_name=_m_common.get_props(context).meta_object.name,
                                   fraction=0.0, stage="Preparing generation", detail="",
                                   operation="Regenerate RIG" if self.reuse_ik_angles else "Generate RIG",
                                   started_at=time.perf_counter(), updates=0, max_slice_seconds=0.0)
        if not bpy.app.background:
            context.window_manager.progress_begin(0, 100)
        _m_blocks.redraw_view3d_areas(context)

    def finish_generation(self, context, result):
        if self._timer is not None:
            self._window_manager.event_timer_remove(self._timer)
            self._timer = None
        iterator, self._iterator = self._iterator, None
        if iterator is not None:
            iterator.close()
        state = _m_common.GENERATION_PROGRESS
        state.update(running=False, operator=None, elapsed=time.perf_counter()-state["started_at"])
        if result == {"FINISHED"}:
            state.update(fraction=1.0, stage="Completed", detail="")
            _m_dynamics.initialize(context, _m_common.get_props(context).rig_object)
        else:
            state.update(stage="Generation stopped; see Info for details", detail="")
        if not bpy.app.background:
            self._window_manager.progress_end()
        _m_blocks.redraw_view3d_areas(context)
        return result

    def generation_failed(self, context, error):
        message = f"Rig generation failed: {error}"
        try:
            props = _m_common.get_props(context)
            _m_visibility.return_to_meta_after_error(context, props.meta_object, props.rig_object, message)
        except (AttributeError, ReferenceError, RuntimeError, TypeError):
            _m_common.set_status(context, message, True)
        return self.finish_generation(context, {"CANCELLED"})

    def execute(self, context):
        if _m_mechanics.generation_running():
            return {"CANCELLED"}
        self.start_generation(context)
        try:
            while True:
                try:
                    step = next(self._iterator)
                except StopIteration as completed:
                    return self.finish_generation(context, completed.value)
                _m_mechanics.update_generation_progress(context, step)
        except Exception as error:
            return self.generation_failed(context, error)

    def invoke(self, context, _event):
        if bpy.app.background or context.window is None:
            return self.execute(context)
        if _m_mechanics.generation_running():
            return {"CANCELLED"}
        self.start_generation(context)
        self._initial_draw = True
        self._timer = context.window_manager.event_timer_add(.01, window=context.window)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if _m_common.GENERATION_PROGRESS.get("operator") != self:
            return {"CANCELLED"}
        if _m_common.IS_UNDOING_SHOT_RIG:
            return self.finish_generation(context, {"CANCELLED"})
        if event.type != "TIMER":
            # Do not allow edits/Undo or saving a half-built armature. Escape
            # is deliberately not an unsafe cancellation path for this job.
            return {"RUNNING_MODAL"}
        if self._initial_draw:
            self._initial_draw = False
            _m_mechanics.redraw_generation_info(context)
            return {"RUNNING_MODAL"}
        started = time.perf_counter()
        try:
            with context.temp_override(window=self._window, area=self._area, region=self._region):
                while True:
                    try:
                        step = next(self._iterator)
                    except StopIteration as completed:
                        return self.finish_generation(context, completed.value)
                    _m_mechanics.update_generation_progress(context, step)
                    if time.perf_counter() - started >= .008:
                        break
        except Exception as error:
            return self.generation_failed(context, error)
        _m_common.GENERATION_PROGRESS["max_slice_seconds"] = max(
            _m_common.GENERATION_PROGRESS["max_slice_seconds"], time.perf_counter() - started)
        _m_mechanics.redraw_generation_info(context)
        return {"RUNNING_MODAL"}

    def cancel(self, context):
        if _m_common.GENERATION_PROGRESS.get("operator") == self:
            self.finish_generation(context, {"CANCELLED"})

    def generation_steps(self, context):
        yield _m_mechanics.generation_step(0.0, "Preparing generation")
        props = _m_common.get_props(context)
        started_at = time.perf_counter()
        if self.reuse_ik_angles and (props.rig_object is None or _m_common.FAST_RIG_CACHE_KEY not in props.rig_object):
            message = 'Run Generate RIG once with this version to prepare fast Regenerate.'
            _m_common.set_status(context, message, True)
            return {'CANCELLED'}
        meta_obj = props.meta_object
        if meta_obj is None or meta_obj.type != "ARMATURE":
            _m_common.set_status(context, "META field must contain an Armature object.", True)
            return {"CANCELLED"}

        if self.reuse_ik_angles:
            if _m_pairing.get_context_armature(context) == meta_obj:
                _m_pairing.remember_meta_work_mode(meta_obj, context.mode)
            if not _m_pairing.object_is_in_view_layer(context, props.rig_object):
                _m_common.set_status(context, "Enable the RIG collection in this View Layer before Regenerate.", True)
                return {"CANCELLED"}
            try:
                changed, weights = yield from _m_generation.iter_refresh_generated_rig(context, meta_obj, props.rig_object, props.bone_rules)
            except ValueError as error:
                _m_common.set_status(context, str(error), True)
                return {"CANCELLED"}
            message = (f"Refreshed {changed} Bone Shapes; skeleton and IK unchanged.\n"
                       f"META weights: {weights['updated_weights']} groups applied, {weights['renamed']} bindings switched.\n"
                       f"Regenerate RIG time: {time.perf_counter()-started_at:.2f} s")
            warning = _m_weights.vertex_group_switch_warning(weights)
            if warning:
                message += f"\nWARNING: {warning}"
            _m_common.set_status(context, message, severity="WARNING" if warning else None)
            return {"FINISHED"}

        # Closing the generation iterator also frees temporary driver data
        # on cancellation or an error during a modal rebuild.
        with bpy.data.temp_data() as scratch:
            return (yield from self._full_generation_steps(context, props, meta_obj, started_at, scratch))

    def _full_generation_steps(self, context, props, meta_obj, started_at, scratch):
        if _m_pairing.get_context_armature(context) == meta_obj:
            _m_pairing.remember_meta_work_mode(meta_obj, context.mode)

        existing_rig = props.rig_object
        if (
            existing_rig is not None
            and existing_rig.type == "ARMATURE"
            and not _m_pairing.object_is_in_view_layer(context, existing_rig)
        ):
            _m_pairing.ensure_object_linked_like_source(context, meta_obj, existing_rig)
            context.view_layer.update()
            if not _m_pairing.object_is_in_view_layer(context, existing_rig):
                message = (
                    f"RIG {existing_rig.name} could not be restored to the current "
                    "View Layer. Enable the META collection and try Generate RIG again."
                )
                _m_common.set_status(context, message, True)
                return {"CANCELLED"}

        yield _m_mechanics.generation_step(0.015, 'Checking Bone Blocks')
        if meta_obj.mode == "EDIT" and any(r.enabled and r.ik and r.snap_mapping for r in props.bone_rules):
            # Snap links are picked on EditBones, but validation and the
            # dependency graph read the armature and pose before leaving Edit.
            meta_obj.update_from_editmode()
        _m_rules.sync_rule_references(meta_obj, props.bone_rules)
        _m_snap_mapping.migrate(meta_obj, existing_rig, props.bone_rules)
        if existing_rig is None:
            for rule in props.bone_rules:
                rule.snap_migrated = True
        yield _m_mechanics.generation_step(0.03, 'Synchronizing block names')
        _m_handlers.sync_inherited_rig_chain_names(props.bone_rules, existing_rig)
        _m_storage.prepare_runtime_rule_chains(meta_obj, props.bone_rules)
        yield _m_mechanics.generation_step(0.05, 'Saving META settings')
        _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True)
        yield _m_mechanics.generation_step(0.065, 'Validating rig configuration')
        errors = _m_rig_model.validate_rules(meta_obj, props.bone_rules)
        if not errors:
            try:
                snap_plan = _m_snap_mapping.build_plan(meta_obj, props.bone_rules)
            except ValueError as error:
                errors.append(str(error))
        if errors:
            _m_common.set_status(context, "\n\n".join(errors), True)
            return {"CANCELLED"}

        yield _m_mechanics.generation_step(0.08, 'Loading Bone Shapes')
        _m_shapes.ensure_widget_collection(context.scene)
        rig_name = props.rig_object.name if props.rig_object else f"{_m_common.RIG_PREFIX}{_m_pairing.get_base_name(meta_obj.name)}"
        _m_visibility.switch_to_object_mode(context)
        _m_control_naming.migrate_generated_control_names(props.rig_object)
        animated_pose = _m_animation.snapshot_animated_pose(existing_rig)
        legacy_fk = animated_pose is not None and _m_animation.legacy_fk_motion(existing_rig)
        yield _m_mechanics.generation_step(0.1, 'Preserving Bone Shapes')
        shape_snapshot = snapshot_preserved_rig_shapes(
            meta_obj,
            props.rig_object,
            props.bone_rules,
        )
        parent_snapshot = _m_generation.snapshot_kept_ik_goal_parents(
            existing_rig, preserved_override_control_names(meta_obj, existing_rig, props.bone_rules, "relations"),
        )
        mapped_parents = _m_snap_mapping.parents(snap_plan)
        previous_parents = _m_snap_mapping.parents(_m_snap_mapping.state(existing_rig).get("plan", {}))
        parent_snapshot = {goal: parent for goal, parent in parent_snapshot.items()
                           if goal not in mapped_parents and previous_parents.get(goal) != parent}
        constraint_preservation_enabled = any(
            rule.enabled
            and _m_rules.keeps_rig_override(rule, "constraints")
            for rule in props.bone_rules
        )
        yield _m_mechanics.generation_step(0.11, 'Preserving user constraints')
        dynamics_snapshot = _m_dynamics.snapshot_overrides(existing_rig, props.bone_rules)
        (
            constraint_snapshot,
            _managed_constraint_count,
        ) = snapshot_preserved_rig_constraints(
            meta_obj,
            props.rig_object,
            props.bone_rules,
            scratch,
        )
        _m_visibility.switch_to_object_mode(context)
        yield _m_mechanics.generation_step(0.12, 'Preparing skin bindings')
        keep_weights = _m_weights.kept_rig_weight_bindings(meta_obj, existing_rig, props.bone_rules)
        specs = None
        if keep_weights:
            specs = _m_rig_model.collect_meta_bones(context, meta_obj, props.bone_rules)
            conflicts = _m_weights.incompatible_kept_weight_sources(
                existing_rig, keep_weights, specs, _m_generation.deform_segment_layout(specs),
            )
            if conflicts:
                _m_common.set_status(context,
                    "Problem: Protected RIG weights cannot be mapped to the new deform groups: "
                    + ", ".join(conflicts) + ".\n"
                    "Action: Restore the previous deform layout or disable Weights under Keep RIG Overrides for these blocks.",
                    True)
                return {"CANCELLED"}
        collapse_sources = {
            source for source, rule in _m_rig_model.build_rule_map(meta_obj, props.bone_rules).items()
            if rule.deform and not rule.subdivide
            and not (rule.exclude_hidden_def and _m_rig_model.rule_hides_generated_features(meta_obj, rule, source))
        } if props.rig_object is not None else set()
        vertex_group_mode_result = (
            _m_weights.set_pair_vertex_group_mode(
                meta_obj,
                props.rig_object,
                "RIG",
                discover=True,
                defer_collapses=collapse_sources,
                keep_weights=keep_weights,
            )
            if props.rig_object is not None
            else {
                "objects": 0,
                "renamed": 0,
                "conflicts": [],
                "warnings": [],
            }
        )

        try:
            rig_obj = yield from _m_mechanics.generation_substeps(_m_generation.iter_build_rig_from_meta(
                context, meta_obj, rig_name, props.bone_rules,
                existing_rig=props.rig_object, reuse_ik_angles=True,
                specs=specs,
                preserve_animation=animated_pose is not None,
            ), .14, .83)
        except Exception as error:
            if props.rig_object is not None:
                _m_weights.set_pair_vertex_group_mode(
                    meta_obj,
                    props.rig_object,
                    "META",
                )
            _m_visibility.return_to_meta_after_error(
                context,
                meta_obj,
                props.rig_object,
                str(error),
            )
            return {"CANCELLED"}
        yield _m_mechanics.generation_step(0.84, 'Connecting META and RIG')
        _m_pairing.ensure_rig_pair_identity(meta_obj, rig_obj)
        yield _m_mechanics.generation_step(0.85, 'Synchronizing META weights')
        meta_weight_sync_result = (
            _m_weights.sync_generated_meta_weights(meta_obj, rig_obj, keep_weights)
            if not self.reuse_ik_angles
            else None
        )
        yield _m_mechanics.generation_step(0.86, 'Redistributing Subdivide weights')
        weight_result = _m_weights.redistribute_subdivide_weights(
            meta_obj,
            rig_obj,
            props.bone_rules,
            handled_collapses=(meta_weight_sync_result or {}).get("handled_subdivide_collapses"),
            keep_weights=keep_weights,
        )
        yield _m_mechanics.generation_step(0.9, 'Updating skin bindings')
        vertex_group_refresh_result = _m_weights.refresh_pair_vertex_group_bindings(
            meta_obj,
            rig_obj,
            mark_all_generated=True,
        )
        yield _m_mechanics.generation_step(0.91, 'Restoring Bone Shapes')
        remember_built_control_collections(meta_obj, rig_obj, props.bone_rules)
        shape_restore_count, shape_skip_count = restore_preserved_rig_shapes(
            rig_obj,
            shape_snapshot,
        )
        if shape_restore_count:
            _m_shapes.reconcile_fk_ik_widget_sizes(
                rig_obj, _m_rig_model.build_rule_map(meta_obj, props.bone_rules), shape_snapshot,
            )
        yield _m_mechanics.generation_step(0.92, 'Restoring user constraints')
        (
            constraint_restore_count,
            constraint_skip_count,
        ) = restore_preserved_rig_constraints(
            rig_obj,
            constraint_snapshot,
        )
        if constraint_restore_count:
            _m_constraints.move_switch_parent_constraints_last(rig_obj)
        parent_restore_count = parent_skip_count = 0
        if mapped_parents or parent_snapshot:
            yield _m_mechanics.generation_step(0.935, "Restoring IK target parents")
            parent_restore_count, parent_skip_count = _m_generation.restore_manual_ik_goal_parents(
                context, rig_obj, {**mapped_parents, **parent_snapshot},
                set(mapped_parents).union(preserved_override_control_names(meta_obj, rig_obj, props.bone_rules, "relations")),
            )
        mapping_warnings = _m_snap_mapping.install(rig_obj, snap_plan)
        mapped_count = 0
        for goal, parent in mapped_parents.items():
            bone = rig_obj.data.bones.get(goal)
            if not bone or not bone.parent or bone.parent.name != parent:
                mapping_warnings.append(f"IK Target Setup: unsafe or missing parent {parent} for {goal}.")
            else:
                mapped_count += 1
        parent_restore_count -= mapped_count
        parent_skip_count -= len(mapped_parents) - mapped_count
        _m_collections.reset_generated_visibility(rig_obj)
        _m_storage.prepare_runtime_rule_chains(meta_obj, props.bone_rules)
        yield _m_mechanics.generation_step(0.955, 'Saving runtime configuration')
        colors_changed = _m_shapes.sync_generated_collection_colors(props.bone_rules)
        if _m_handlers.sync_generated_collection_titles(props.bone_rules) or colors_changed:
            _m_storage.save_bone_rules_to_meta(props, meta_obj, force=True, sync_collections=False)
        _m_storage.save_runtime_rules_to_rig(rig_obj, props.bone_rules, meta_obj)
        sync_system_eyes(meta_obj, rig_obj, props.bone_rules)
        for rule in props.bone_rules:
            _m_common.PENDING_STRETCH_UPDATES.pop(
                (context.scene.name, rule.bone_uid or rule.bone_name), None,
            )
        yield _m_mechanics.generation_step(0.96, 'Updating META recovery copy')
        _m_pairing.store_meta_recovery_backup(meta_obj, rig_obj)
        yield _m_mechanics.generation_step(0.97, 'Activating generated rig')
        _m_pairing.switch_stored_rig_context(
            props,
            meta_obj=meta_obj,
            rig_obj=rig_obj,
        )
        yield _m_mechanics.generation_step(0.98, 'Updating drivers and Shape Keys')
        (
            driver_owner_count,
            driver_count,
            driver_target_count,
        ) = _m_drivers.rebind_shape_key_drivers(meta_obj, rig_obj)
        _m_visibility.switch_to_object_mode(context)
        _m_visibility.select_active(context, rig_obj)
        if not bpy.ops.object.mode_set.poll():
            _m_visibility.return_to_meta_after_error(
                context,
                meta_obj,
                rig_obj,
                "The generated RIG object could not be activated for Pose Mode.",
            )
            return {"CANCELLED"}
        bpy.ops.object.mode_set(mode="POSE")
        _m_pairing.show_pair_objects(meta_obj, rig_obj)
        copied_curves = int(
            rig_obj.get("shot_rig_copied_animation_curves", 0)
        )
        copied_pose_drivers = int(
            rig_obj.get("shot_rig_copied_meta_pose_drivers", 0)
        )
        baked_bones = int(
            rig_obj.get("shot_rig_baked_animation_bones", 0)
        )
        status = f"Rig generated successfully: {rig_obj.name}"
        status += (f"\nIK angles: reused {rig_obj.get('shot_rig_ik_cache_reused', 0)}, "
                   f"calculated {rig_obj.get('shot_rig_ik_cache_calculated', 0)}")
        status_severity = "INFO"
        status_action = ""
        if mapping_warnings:
            status += "\nWARNING: " + "; ".join(mapping_warnings)
            status_severity = "WARNING"
        vertex_group_warnings = []
        vertex_group_mode_warning = _m_weights.vertex_group_switch_warning(
            vertex_group_mode_result
        )
        if vertex_group_mode_warning:
            vertex_group_warnings.append(vertex_group_mode_warning)
        vertex_group_warnings.extend(vertex_group_refresh_result["warnings"])
        if meta_weight_sync_result is not None:
            sync_warning = _m_weights.vertex_group_switch_warning(meta_weight_sync_result)
            if sync_warning:
                vertex_group_warnings.append(sync_warning)
            status += (
                "\nMETA skin groups synchronized: "
                f"{meta_weight_sync_result['renamed']} renamed, "
                f"{meta_weight_sync_result['updated_weights']} weights updated"
            )
            if meta_weight_sync_result["collapsed_weights"]:
                status += f", {meta_weight_sync_result['collapsed_weights']} subdivided weights consolidated"
        if vertex_group_warnings:
            status += (
                "\nWARNING: Vertex Groups need attention: "
                + "; ".join(vertex_group_warnings[:5])
            )
            status_severity = "WARNING"
        if keep_weights:
            status += f"\nRIG weights kept: {sum(map(len, keep_weights.values()))} mesh/bone bindings."
        if copied_curves:
            status += f"\nAnimation F-Curves copied: {copied_curves}"
        if copied_pose_drivers:
            status += f"\nMETA Pose drivers copied: {copied_pose_drivers}"
        if baked_bones:
            status += (
                "\nMETA animation baked: "
                f"{baked_bones} control bone"
                f"{'' if baked_bones == 1 else 's'}"
            )
        if driver_count:
            status += (
                f"\nDrivers updated: {driver_count} "
                f"on {driver_owner_count} data block"
                f"{'' if driver_owner_count == 1 else 's'} "
                f"({driver_target_count} targets)"
            )
        if weight_result["objects"]:
            status += (
                "\nSubdivide weights updated: "
                f"{weight_result['objects']} Mesh object"
                f"{'' if weight_result['objects'] == 1 else 's'}, "
                f"{weight_result['vertices']} weighted vertices; "
                f"groups created {weight_result['groups_created']}, "
                f"removed {weight_result['groups_removed']}"
            )
            if weight_result["locked_groups"]:
                status += (
                    "; locked groups preserved "
                    f"{weight_result['locked_groups']}"
                )
        if weight_result["warnings"]:
            status += (
                "\nWARNING: Subdivide weights need attention: "
                + "; ".join(weight_result["warnings"][:5])
            )
            status_severity = "WARNING"
        deferred_driver_targets = int(
            rig_obj.get("shot_rig_deferred_driver_targets", 0)
        )
        if deferred_driver_targets:
            status += (
                "\nDrivers kept on META until matching Bone Blocks exist: "
                f"{deferred_driver_targets}"
            )
        unresolved_driver_targets = int(
            rig_obj.get(_m_common.RIG_UNRESOLVED_DRIVER_TARGETS_KEY, 0)
        )
        if unresolved_driver_targets:
            status += (
                "\nWARNING: Driver Target IDs are missing: "
                f"{unresolved_driver_targets}."
            )
            status_severity = "WARNING"
            status_action = (
                "Restore the intended Target objects in the Drivers editor "
                "or remove orphaned drivers."
            )
        animation_warning = rig_obj.get("shot_rig_animation_warning", "")
        if animation_warning:
            status += f"\nWARNING: {animation_warning}"
            status_severity = "WARNING"
        if shape_snapshot:
            status += (
                f"\nRIG Shapes kept: {shape_restore_count}"
                + (
                    f"; skipped after structural changes: {shape_skip_count}"
                    if shape_skip_count
                    else ""
                )
            )
            if shape_skip_count:
                status_severity = "WARNING"
        if constraint_preservation_enabled:
            status += (
                f"\nRIG Constraints kept: {constraint_restore_count}"
                + (
                    "\nWARNING: RIG Constraints unavailable after structural "
                    f"changes: {constraint_skip_count}. A control, target or matching META constraint is unavailable."
                    if constraint_skip_count
                    else ""
                )
            )
            if constraint_skip_count:
                status_severity = "WARNING"
        if snap_plan:
            driver_count = len(_m_snap_mapping.state(rig_obj)["managed"])
            status += f"\nIK Target Setup: {mapped_count} IK target parent(s), {driver_count} generated driver(s)."
        if parent_restore_count:
            status += f"\nIK target parents kept: {parent_restore_count}."
        if parent_skip_count:
            status += f"\nWARNING: IK target parents not kept: {parent_skip_count}. The parent is unavailable or would create a dependency cycle."
            status_severity = "WARNING"
        if status_action:
            status += f"\nAction: {status_action}"
        operation_name = 'Regenerate RIG' if self.reuse_ik_angles else 'Generate RIG'
        _m_generation.store_fast_rig_cache(meta_obj, rig_obj, props.bone_rules, dynamics_snapshot)
        _m_animation.restore_animated_pose(context, rig_obj, animated_pose)
        if legacy_fk:
            status_severity = "WARNING"
            status += "\nWARNING: Older RIG: check FK location and scale keys previously limited by IK Stretch."
        if animated_pose is not None and meta_obj.animation_data and meta_obj.animation_data.action:
            status += "\nKept existing RIG animation instead of copying the META Action."
        missing = _m_animation.missing_animation_targets(rig_obj)
        if missing:
            status_severity = "WARNING"
            status += f"\nWARNING: Missing animation targets ({len(missing)}). Keys kept."
            status += "\n" + "\n".join(missing)
        _m_common.MISSING_PAIR_STATUS_CACHE.pop(context.scene.as_pointer(), None)
        status += f"\n{operation_name} time: {time.perf_counter() - started_at:.2f} s"
        _m_common.set_status(context, status, severity=status_severity)
        for transient_key in (
            "shot_rig_copied_animation_curves",
            "shot_rig_copied_meta_pose_drivers",
            "shot_rig_baked_animation_bones",
            "shot_rig_deferred_driver_targets",
            _m_common.RIG_UNRESOLVED_DRIVER_TARGETS_KEY,
            "shot_rig_animation_warning",
        ):
            _m_common.delete_id_property(rig_obj, transient_key)

        return {"FINISHED"}

class SHOTRIG_OT_switch_object(bpy.types.Operator):
    bl_idname = "shot_rig.switch_object"
    bl_label = "SWITCH META/RIG"
    bl_description = _m_common.sidebar_shortcut_description(
        "Switch between the last META Edit/Pose Mode and RIG Pose Mode",
        "SWITCH",
    )
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        active = _m_pairing.get_active_armature(context)
        return (
            _m_visibility.pair_is_ready(props)
            and active in {props.meta_object, props.rig_object}
            and context.mode in {"EDIT_ARMATURE", "POSE"}
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        active = _m_pairing.get_active_armature(context)
        if active == props.meta_object:
            _m_pairing.remember_meta_work_mode(props.meta_object, context.mode)
            target = props.rig_object
            target_mode = "POSE"
        else:
            target = props.meta_object
            target_mode = _m_pairing.remembered_meta_work_mode(props.meta_object)

        bpy.ops.object.mode_set(mode="OBJECT")
        _m_drivers.switch_shape_key_driver_bindings(
            props.meta_object, props.rig_object,
            "RIG" if target == props.rig_object else "META",
        )
        vertex_group_result = _m_weights.set_pair_vertex_group_mode(
            props.meta_object,
            props.rig_object,
            "RIG" if target == props.rig_object else "META",
            discover=True,
            keep_weights=_m_weights.kept_rig_weight_bindings(props.meta_object, props.rig_object, props.bone_rules)
            if target == props.rig_object else None,
        )
        _m_pairing.show_pair_objects(props.meta_object, props.rig_object)
        _m_visibility.select_active(context, target)
        bpy.ops.object.mode_set(mode=target_mode)
        vertex_group_warning = _m_weights.vertex_group_switch_warning(vertex_group_result)
        if vertex_group_warning:
            _m_common.set_status(
                context,
                "WARNING: Vertex Groups need attention: "
                + vertex_group_warning,
                severity="WARNING",
            )

        return {"FINISHED"}

class SHOTRIG_OT_toggle_global_visibility(bpy.types.Operator):
    bl_idname = "shot_rig.toggle_global_visibility"
    bl_label = "Toggle Bone Collection Visibility"
    bl_description = "Show or hide these bone collections without switching the active chain system"
    bl_options = {"UNDO", "INTERNAL"}

    group: bpy.props.EnumProperty(
        items=[(group, label, tooltip) for group, (label, tooltip) in _m_common.RIG_VISIBILITY_GROUPS.items()],
    )

    @classmethod
    def description(cls, _context, properties):
        return _m_localization.tooltip(
            _m_common.RIG_VISIBILITY_GROUPS.get(properties.group, ("", cls.bl_description))[1]
        )

    @classmethod
    def poll(cls, context):
        props = getattr(context.scene, "shot_rig_props", None)
        active = _m_pairing.get_context_armature(context)
        return (
            props is not None and active is not None and active.type == "ARMATURE"
            and active == props.rig_object and props.meta_object is not None
            and _m_pairing.source_meta_for_rig(active) == props.meta_object
            and _m_common.id_data_is_editable(active) and _m_common.id_data_is_editable(active.data)
            and not _m_mechanics.generation_running()
        )

    def execute(self, context):
        rig_obj = _m_common.get_props(context).rig_object
        collections = _m_collections.rig_visibility_collections(rig_obj.data).get(self.group, ())
        if not collections:
            return {"CANCELLED"}
        visible = not _m_collections.rig_visibility_group_is_enabled(rig_obj, self.group, collections)
        if not _m_common.set_id_property(rig_obj, _m_common.BONE_TYPE_VISIBILITY_KEY + self.group, visible):
            return {"CANCELLED"}
        managed = {}
        if self.group == "CONTROLS":
            _m_visibility.update_ik_fk_collection_visibility(rig_obj)
            managed = _m_common.IK_FK_VISIBILITY_CACHE[rig_obj.as_pointer()]["expected_collections"]
        for collection in collections:
            if collection.name not in managed:
                _m_collections.set_bone_collection_visible(collection, visible)
        _m_blocks.redraw_view3d_areas(context)
        return {"FINISHED"}

class SHOTRIG_OT_toggle_local_collection(bpy.types.Operator):
    bl_idname = "shot_rig.toggle_local_collection"
    bl_label = "Toggle Collection Layer"
    bl_description = (
        "Show or hide this animator collection layer and all of its contents "
        "without overwriting the individual visibility of nested collections"
    )
    bl_options = {"UNDO"}

    collection_name: bpy.props.StringProperty()
    visible: bpy.props.BoolProperty(default=True)

    @classmethod
    def poll(cls, context):
        props = _m_common.get_props(context)
        active = _m_pairing.get_context_armature(context)
        return (
            active is not None
            and active == props.rig_object
            and active.type == "ARMATURE"
            and _m_pairing.source_meta_for_rig(active) == props.meta_object
        )

    def execute(self, context):
        rig_obj = _m_common.get_props(context).rig_object
        collection = (
            _m_visibility.find_bone_collection(rig_obj.data, self.collection_name)
            if rig_obj and rig_obj.type == "ARMATURE"
            else None
        )
        if collection is None:
            _m_common.set_status(
                context,
                "Problem: Bone Collection was not found.\n"
                f"Context: {self.collection_name}.\n"
                "Action: Regenerate the RIG and try again.",
                True,
            )
            return {"CANCELLED"}
        _m_collections.set_bone_collection_visible(collection, self.visible)
        _m_blocks.redraw_view3d_areas(context)
        _m_common.set_status(
            context,
            f"{collection.name} Collection "
            + ("visible." if self.visible else "hidden."),
        )
        return {"FINISHED"}

class SHOTRIG_OT_go_to_pair_object(bpy.types.Operator):
    bl_idname = "shot_rig.go_to_pair_object"
    bl_label = "Go to META/RIG"
    bl_description = "Enter the selected object of the current META/RIG pair"
    bl_options = {"UNDO"}

    target: bpy.props.EnumProperty(
        items=(
            ("META", "META", "Enter the last META Edit or Pose Mode"),
            ("RIG", "RIG", "Enter RIG Pose Mode"),
        ),
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and _m_visibility.pair_is_ready(
            _m_common.get_props(context)
        )

    def execute(self, context):
        props = _m_common.get_props(context)
        target_obj = (
            props.meta_object
            if self.target == "META"
            else props.rig_object
        )
        target_mode = (
            _m_pairing.remembered_meta_work_mode(props.meta_object)
            if self.target == "META"
            else "POSE"
        )
        if target_obj is None or target_obj.type != "ARMATURE":
            self.report({"ERROR"}, _m_localization.report("The target Armature was not found."))
            return {"CANCELLED"}

        meta_obj, rig_obj = _m_pairing.rig_pair_for_object(
            target_obj,
            repair=False,
        )
        if meta_obj is None or rig_obj is None:
            self.report({"ERROR"}, _m_localization.report("The META/RIG pair is no longer valid."))
            return {"CANCELLED"}

        _m_pairing.switch_stored_rig_context(
            props,
            meta_obj=meta_obj,
            rig_obj=rig_obj,
        )
        vertex_group_result = _m_weights.set_pair_vertex_group_mode(
            meta_obj,
            rig_obj,
            self.target,
            discover=True,
            keep_weights=_m_weights.kept_rig_weight_bindings(meta_obj, rig_obj, props.bone_rules)
            if self.target == "RIG" else None,
        )
        _m_pairing.show_pair_objects(meta_obj, rig_obj)
        _m_visibility.select_active(context, target_obj)
        if not bpy.ops.object.mode_set.poll():
            self.report({"ERROR"}, _m_localization.report(f"Could not enter {target_mode} Mode."))
            return {"CANCELLED"}
        bpy.ops.object.mode_set(mode=target_mode)
        vertex_group_warning = _m_weights.vertex_group_switch_warning(vertex_group_result)
        if vertex_group_warning:
            _m_common.set_status(
                context,
                "WARNING: Vertex Groups need attention: "
                + vertex_group_warning,
                severity="WARNING",
            )
        return {"FINISHED"}

class SHOTRIG_OT_clear_status(bpy.types.Operator):
    bl_idname = "shot_rig.clear_status"
    bl_label = "Clear"
    bl_description = "Clear the operation messages shown in Info."
    bl_options = {"INTERNAL"}

    def execute(self, context):
        props = _m_common.get_props(context)
        props.status_message = ""
        props.status_is_error = False
        props.status_severity = "INFO"
        return {"FINISHED"}

class SHOTRIG_OT_copy_status(bpy.types.Operator):
    bl_idname = "shot_rig.copy_status"
    bl_label = "Copy Info"
    bl_description = "Copy all Info text to the clipboard"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        props = _m_common.get_props(context)
        context.window_manager.clipboard = _m_common.localized_info_status(props.status_message)
        return {"FINISHED"}


# Runtime dependencies are imported after definitions to break import cycles.
from . import animation as _m_animation
from . import blocks as _m_blocks
from . import collections as _m_collections
from . import control_naming as _m_control_naming
from . import drivers as _m_drivers
from . import dynamics as _m_dynamics
from . import generation as _m_generation
from . import handlers as _m_handlers
from . import mechanics as _m_mechanics
from . import pairing as _m_pairing
from . import rig_model as _m_rig_model
from . import rules as _m_rules
from . import shapes as _m_shapes
from . import snap_mapping as _m_snap_mapping
from . import storage as _m_storage
from . import visibility as _m_visibility
from . import weights as _m_weights

from .common import bl_info
