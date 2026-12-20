# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Expose META settings to Blender's native Alt editing without duplicating them."""

from uuid import uuid4

import bpy

from . import blocks as _m_blocks
from . import common as _m_common
from . import mechanics as _m_mechanics
from . import rules as _m_rules
from . import storage as _m_storage


_PREFIX = "shot_rig_block_"
_FLAGS = (
    "deform smooth_bb_angle subdivide_weights relations hide_children hide_parent "
    "remove_parent switch_parent keep_deform_bones switch_direction tweak target snap_shared_rotation fk "
    "tweak_dynamics damped_track ik snap_mapping snap_compensate spline_ik keep_rig_overrides keep_rig_constraints "
    "keep_rig_shapes keep_rig_relations keep_rig_weights"
).split()
_SHAPE_SCALES = {
    f"{kind}_shape_uniform_scale": kind for kind, _label in _m_common.BONE_SHAPE_LABELS
}
_COLLECTIONS = {"dynamics_collection", "tweak_collection", "dynamics_field_collection", "tweak_field_collection"}
_UNDO_STRINGS = _COLLECTIONS.union(_m_common.SNAP_REFERENCE_FIELDS,
                                   (field + "_uid" for field in _m_common.SNAP_REFERENCE_FIELDS))
_FIELDS = (*_FLAGS, *_m_common.SNAP_REFERENCE_FIELDS, "bbone_segments", "subdivide", "dynamics_field_collection", "tweak_field_collection",
           "tweak_stiffness", "tweak_damping", "tweak_gravity", "tweak_fields",
           "tweak_collision", "tweak_collection", "tweak_radius",
           "dynamics_stiffness", "dynamics_damping", "dynamics_gravity", "dynamics_fields",
           "dynamics_collision", "dynamics_collection", "dynamics_radius",
           "spline_control_count", *_SHAPE_SCALES)
_UNDO_TOKEN = "shot_rig_block_undo_token"
_undo_journal = {}
_edit_armatures = set()
_pending_token_cleanup = set()
_undo_before = None


def bone_block_editor_context(context, props):
    meta = props.meta_object if props is not None else None
    return (not _m_common.IS_UNDOING_SHOT_RIG and not _m_mechanics.generation_running()
            and meta is not None and context.active_object == meta
            and _m_common.id_data_is_editable(meta) and _m_common.id_data_is_editable(meta.data)
            and meta.mode in {"EDIT", "POSE"} and _m_storage.bone_rules_loaded_for_meta(props, meta))


def _rule_for_bone(props, bone):
    meta = props.meta_object
    uid = bone.get(_m_common.BONE_UID_KEY, "")
    owner_uid = meta.get(_m_common.META_UID_KEY, "")
    for rule in props.bone_rules:
        if (not rule.is_collection_block and rule.bone_name == bone.name
                and (not rule.owner_meta_uid or rule.owner_meta_uid == owner_uid)
                and (not uid or not rule.bone_uid or rule.bone_uid == uid)):
            return rule
    return None


def _available(rule, field):
    if field in _m_common.SNAP_REFERENCE_FIELDS:
        return (rule.snap_mapping and rule.ik and not rule.target
                and (field == "snap_parent" or (rule.fk and rule.snap_compensate)))
    if field in {"tweak_stiffness", "tweak_damping", "tweak_gravity", "tweak_fields", "tweak_collision",
                 "tweak_collection", "tweak_radius", "tweak_field_collection"}:
        return (rule.deform and rule.tweak and rule.tweak_dynamics
                and (field != "tweak_field_collection" or rule.tweak_fields > 0)
                and (field not in {"tweak_collection", "tweak_radius"} or rule.tweak_collision))
    if kind := _SHAPE_SCALES.get(field):
        return _m_blocks.bone_shape_scale_is_available(rule, kind)
    if field in {"bbone_segments", "subdivide"}:
        return rule.deform
    if field.startswith("dynamics_"):
        return (rule.fk and rule.damped_track and not rule.target
                and (field != "dynamics_field_collection" or rule.dynamics_fields > 0)
                and (field not in {"dynamics_collection", "dynamics_radius"} or rule.dynamics_collision))
    if field == "spline_control_count":
        return rule.spline_ik and not rule.target
    return _m_blocks.bone_block_flag_is_available(rule, field)


def draw_bone_block_editor(layout, rule, bone, field, **kwargs):
    layout.prop(rule if bone is None else bone, field if bone is None else _PREFIX + field, **kwargs)


def draw_snap_reference(layout, rule, bone, field, meta):
    layout.prop_search(rule if bone is None else bone, field if bone is None else _PREFIX + field,
                       meta.data, "edit_bones" if meta.mode == "EDIT" else "bones")


def draw_collision_collection(layout, rule, bone, field="dynamics_collection"):
    layout.prop_search(rule if bone is None else bone, field if bone is None else _PREFIX + field,
                       bpy.data, "collections", icon="OUTLINER_COLLECTION")


def bone_block_editor_target(context, props, rule):
    if not bone_block_editor_context(context, props):
        return None
    meta = props.meta_object
    bones = meta.data.edit_bones if meta.mode == "EDIT" else meta.data.bones
    bone = bones.get(rule.bone_name)
    return bone if bone and not bone.hide and _rule_for_bone(props, bone) == rule else None


def _edit_owner(bone):
    # Scope the token to its original armature/bone, including across Blender Undo.
    return bone.id_data.session_uid, bone.get(_m_common.BONE_UID_KEY) or bone.name


def _journal_values(bone):
    entry = _undo_journal.get(bone.get(_UNDO_TOKEN))
    return entry[1] if entry and entry[0] == _edit_owner(bone) else {}


def _record_edit_undo(bone, before, rule):
    after = {key: value for key, value in rule.items()
             if isinstance(value, (bool, int, float)) or key in _UNDO_STRINGS}
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    if not changed:
        return
    # Edit Mode undo records EditBone properties but not the Scene's Bone Blocks.
    # Blender records an opaque token on the actual edited bone. The scalar
    # values and callback side-effects live only in this session's journal.
    snapshot = _journal_values(bone).copy()
    for key in changed:
        snapshot[key] = (snapshot.get(key, (before.get(key),))[0], after.get(key))
    token = uuid4().hex
    _undo_journal[token] = (_edit_owner(bone), snapshot)
    bone[_UNDO_TOKEN] = token
    _edit_armatures.add(bone.id_data.session_uid)
    _pending_token_cleanup.add(bone.id_data.session_uid)


def _undo_edit_context():
    context = bpy.context
    props = getattr(context.scene, "shot_rig_props", None)
    meta = props.meta_object if props else None
    if (meta is not None and context.active_object == meta and meta.mode == "EDIT"
            and meta.data.session_uid in _edit_armatures and _m_storage.bone_rules_loaded_for_meta(props, meta)):
        return props, meta
    return None, None


def capture_bone_block_edit_undo():
    global _undo_before
    props, meta = _undo_edit_context()
    _undo_before = None if meta is None else (
        meta.session_uid, {_edit_owner(bone): _journal_values(bone) for bone in meta.data.edit_bones
                           if bone.get(_UNDO_TOKEN)})


def restore_bone_block_edit_undo():
    global _undo_before
    prior, _undo_before = _undo_before, None
    if prior is None:
        return
    props, meta = _undo_edit_context()
    if meta is None or prior[0] != meta.session_uid:
        return
    changed = False
    for bone in meta.data.edit_bones:
        old, new = prior[1].get(_edit_owner(bone), {}), _journal_values(bone)
        if new:
            _pending_token_cleanup.add(meta.data.session_uid)
        if old is new or (not old and not new):
            continue
        rule = _rule_for_bone(props, bone)
        if rule is None:
            continue
        for key in old.keys() | new.keys():
            before = old[key][1] if key in old else new[key][0]
            after = new[key][1] if key in new else old[key][0]
            if before == after or rule.get(key) != before:
                continue
            if after is None:
                if key in rule:
                    del rule[key]
            else:
                rule[key] = after
            changed = True
    if changed:
        # The edit-bone colors already come from Blender's undo step.
        _m_rules.sync_pole_target_search_items(props, meta)


def clear_bone_block_edit_tokens(meta):
    # EditBones become Bones when leaving Edit Mode. The ordinary undo stack
    # can still refer to the journal, but live Bones no longer need its tokens.
    if meta is None or meta.type != "ARMATURE" or meta.mode == "EDIT":
        return
    armature = meta.data
    if armature.session_uid in _pending_token_cleanup:
        for bone in armature.bones:
            if _UNDO_TOKEN in bone:
                del bone[_UNDO_TOKEN]
        _pending_token_cleanup.discard(armature.session_uid)


def _accessors(field, default):
    def resolve(bone):
        context = bpy.context
        props = getattr(context.scene, "shot_rig_props", None)
        if (bone_block_editor_context(context, props)
                and bone.id_data == props.meta_object.data):
            return _rule_for_bone(props, bone)
        return None

    def get(bone):
        rule = resolve(bone)
        return getattr(rule, field) if rule is not None else default

    def set(bone, value):
        rule = resolve(bone)
        if rule is not None and _available(rule, field) and getattr(rule, field) != value:
            before = ({key: val for key, val in rule.items()
                       if isinstance(val, (bool, int, float)) or key in _UNDO_STRINGS}
                      if isinstance(bone, bpy.types.EditBone) else None)
            # Assign the canonical RNA property so dependent block settings are updated.
            setattr(rule, field, value)
            if before is not None:
                _record_edit_undo(bone, before, rule)

    return get, set


def register_bone_block_editors():
    # Bone/EditBone are RNA types whose selected counterparts Blender can resolve.
    # The callbacks only proxy the current META's existing Bone Block properties;
    # they never store any duplicate Bone Block settings on bones.
    for owner in (bpy.types.Bone, bpy.types.EditBone):
        setattr(owner, _UNDO_TOKEN, bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"}))
    properties = _m_blocks.ShotRigBoneRule.bl_rna.properties
    factories = {"BOOLEAN": bpy.props.BoolProperty, "INT": bpy.props.IntProperty,
                 "FLOAT": bpy.props.FloatProperty, "STRING": bpy.props.StringProperty}
    for field in _FIELDS:
        rna = properties[field]
        getter, setter = _accessors(field, rna.default)
        kwargs = dict(name=rna.name, description=rna.description,
                      translation_context=rna.translation_context, default=rna.default,
                      options=set(), get=getter, set=setter)
        if rna.type in {"FLOAT", "INT"}:
            kwargs.update(min=rna.hard_min, max=rna.hard_max, soft_min=rna.soft_min,
                          soft_max=rna.soft_max, step=rna.step, subtype=rna.subtype)
        if rna.type == "FLOAT":
            kwargs.update(precision=rna.precision, unit=rna.unit)
        for owner in (bpy.types.Bone, bpy.types.EditBone):
            setattr(owner, _PREFIX + field, factories[rna.type](**kwargs))


def unregister_bone_block_editors():
    for owner in (bpy.types.Bone, bpy.types.EditBone):
        if hasattr(owner, _UNDO_TOKEN):
            delattr(owner, _UNDO_TOKEN)
        for field in _FIELDS:
            if hasattr(owner, _PREFIX + field):
                delattr(owner, _PREFIX + field)
    reset_bone_block_edit_journal()


def reset_bone_block_edit_journal():
    global _undo_before
    _undo_journal.clear()
    _edit_armatures.clear()
    _pending_token_cleanup.clear()
    _undo_before = None
