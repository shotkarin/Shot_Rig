# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared identifiers, Blender session state, and low-level helpers."""

import fnmatch
import re
import textwrap
import zlib

bl_info = {
    "name": "Shot_Rig",
    "author": "shot_karin",
    "version": (0, 78, 5),
    "blender": (5, 2, 0),
    "location": "View3D > Sidebar > Shot_Rig",
    "description": (
        "Build rigs with dynamic FK and Tweak chains, retarget animation "
        "and export a separate Root and DEF skeleton to FBX"
    ),
    "category": "Rigging",
}

META_PREFIX = "META-"

RIG_PREFIX = "RIG-"

ORG_PREFIX = "ORG-"

DEF_PREFIX = "DEF-"

MCH_PREFIX = "MCH-"

MCH_STRETCH_PREFIX = "MCH-STRETCH-"  # Legacy driver bone names only.

MCH_IK_POSITION_PREFIX = "MCH-IKPOS-"

FK_PREFIX = "FK-"

IK_PREFIX = "IK-"

SPL_PREFIX = "SPL-"

CTRL_PREFIX = "CTRL-"
SNAP_REFERENCE_FIELDS = ("snap_parent", "snap_controller", "snap_source")
LEGACY_TGT_PREFIX = "TGT-"
SIMPLE_CONTROL_PREFIXES = (CTRL_PREFIX, LEGACY_TGT_PREFIX)

BBSH_PREFIX = "BBSH-"

BBEH_PREFIX = "BBEH-"

TWEAK_START_PREFIX = "TweakS-"

TWEAK_END_PREFIX = "TweakE-"

TWEAK_MERGED_PREFIX = "Tweak-"

ROOT_BONE_NAME = "Root"

EXPORT_MESH_CORRECTION_LABEL = "Automatic Mesh Correction"
APPLY_MODIFIERS_TIP = "Bake supported viewport modifiers into the export mesh and its Shape Keys, keeping Armature live"
PRESERVE_MODIFIERS_TIP = "Embed supported modifier settings in FBX for Shot_Rig import. Sculpt displacements are not included"
EXPORT_MESH_CORRECTION_TIP = (
    "Check each export mesh for deformation differences and bake Shape Keys only where needed. "
    "Does not add bones."
)
EXPORT_DEFORMATION_ADVICE = "Enable Automatic Mesh Correction in FBX export to preserve stretching or bending."
IK_STRETCH_TIP = f"Allow the IK chain to stretch to the target. {EXPORT_DEFORMATION_ADVICE}"

RIG_VISIBILITY_GROUPS = {
    "CONTROLS": ("Control", "Show or hide Root and control collections without switching the active chain system"),
    "DEF": ("Deform", "Show or hide DEF collections without changing mesh deformation"),
    "TWEAK": ("Tweak", "Show or hide Tweak controls"),
    "BB": ("BB", "Show or hide B-Bone handles"),
    "HIDDEN": ("Hidden", "Show or hide ORG, MCH and generated hidden collections"),
}

KINEMATIC_BONE_TYPES = frozenset({"FK", "IK", "SPL"})

CONTROL_VISIBILITY_TYPES = KINEMATIC_BONE_TYPES | {"CTRL", "TGT"}

INTERNAL_BONE_TYPES = frozenset({"ORG", "MCH"})

TWEAK_BB_VISIBILITY_TYPES = frozenset({"TWEAK", "BB"})

BONE_TYPE_VISIBILITY_KEY = "shot_rig_bone_type_visible_"

RETIRED_VISIBILITY_TYPES = INTERNAL_BONE_TYPES | CONTROL_VISIBILITY_TYPES | {"ROOT"}

PARENT_SWITCH_ROOT_SENTINEL = "__SHOT_RIG_ROOT__"

USER_CONTROL_COLLECTION_PREFIXES = frozenset({
    "FK",
    "IK",
    "SPL",
    "CTRL",
    "TGT",
    "TWEAK",
    "BB",
})

SIDEBAR_HOTKEY_LISTENER_ENABLED = False

SIDEBAR_HOTKEY_LISTENER_WINDOWS = set()

INLINE_RENAME_SESSION = {}

GENERATION_PROGRESS = {}

BONE_LIST_DRAW_CACHE = {}

STATISTICS_DRAW_CACHE = {}

META_COLLECTION_SYNC_CACHE = {}

SHAPE_ENUM_BATCH_CACHE = None

FAST_RIG_CACHE_KEY = "shot_rig_fast_refresh_v2"
FK_STRETCH_OFFSET_KEY = "shot_rig_fk_stretch_offset"

FAST_SHAPE_BINDING_KEY = "shot_rig_shape_recipe"

FAST_CONSTRAINT_BINDINGS_KEY = "shot_rig_constraint_recipes"

VISIBILITY_LAYOUT_VERSION_KEY = "shot_rig_system_layout_version"

VISIBILITY_LAYOUT_VERSION = 1

CONSTRAINT_ACTION_COPY_KEY = "shot_rig_constraint_action_copy"

# Preserve legacy folder metadata, but expose flat mapping lists until their
# collection UX is intentionally reintroduced. Bone Blocks are unaffected.
MAPPING_COLLECTIONS_ENABLED = False
BONE_SHAPE_LABELS = (("fk", "FK"), ("ik", "IK"), ("spl", "SPL"), ("tweak", "Tweak"), ("bb", "BB"), ("tgt", "CTRL"))

SIDEBAR_SHORTCUT_LABELS = {
    "DESELECT_BLOCKS": "Alt+A",
    "ADD": "B",
    "ADD_COPIED": "Ctrl+B",
    "COLLECTION_ADD": "C",
    "DISSOLVE": "Ctrl+X",
    "REMOVE": "X",
    "COPY": "Ctrl+C",
    "PASTE_MIRROR": "Ctrl+V",
    "SWITCH": "S",
}

def sidebar_shortcut_description(description, action):
    """Append the scoped sidebar shortcut in Blender's tooltip style."""
    shortcut = SIDEBAR_SHORTCUT_LABELS.get(action, "")
    description = description.rstrip(".") + "."
    return f"{description}\nShortcut: {shortcut}" if shortcut else description

REMOVE_BLOCK_TIP = sidebar_shortcut_description(
    "Remove the selected block. Removing a Collection Block also removes its contents", "REMOVE")

DISSOLVE_BLOCK_TIP = sidebar_shortcut_description(
    "Remove only the selected collection and move its contents up one level", "DISSOLVE")

ADD_COLLECTION_TIP = sidebar_shortcut_description(
    "Add a Collection Block to the current collection, or at the top level if none is selected", "COLLECTION_ADD")

MOVE_BLOCK_BUTTONS = {
    "UP": ("Move Up", "Move the selected block up within its current level.", "Ctrl+Up Arrow"),
    "DOWN": ("Move Down", "Move the selected block down within its current level.", "Ctrl+Down Arrow"),
    "LEFT": ("Move Out of Collection", "Move the selected block up one level, after its parent collection.", "Ctrl+Left Arrow"),
    "RIGHT": ("Move Into Collection", "Move the selected block into the collection immediately above it.", "Ctrl+Right Arrow"),
}

def move_block_tooltip(direction, mapped=False):
    _, description, key = MOVE_BLOCK_BUTTONS[direction]
    return description if mapped else f"{description}\nShortcut: {key}"

BBONE_SIZE_META = 0.004
BBONE_RIG_DISPLAY_FACTOR = 0.1
BBONE_SIZE_ROOT = 0.004 * BBONE_RIG_DISPLAY_FACTOR
BBONE_SIZE_DEF = 0.004 * BBONE_RIG_DISPLAY_FACTOR

BBONE_SIZE_MCH = 0.006 * BBONE_RIG_DISPLAY_FACTOR

BBONE_SIZE_ORG = 0.008 * BBONE_RIG_DISPLAY_FACTOR

BBONE_SIZE_FK = 0.010 * BBONE_RIG_DISPLAY_FACTOR

BBONE_SIZE_IK = 0.011 * BBONE_RIG_DISPLAY_FACTOR

BBONE_SIZE_BB = 0.012 * BBONE_RIG_DISPLAY_FACTOR

BBONE_SIZE_TWEAK = 0.014 * BBONE_RIG_DISPLAY_FACTOR

BBONE_SIZE_TGT = 0.013 * BBONE_RIG_DISPLAY_FACTOR

ROOT_BONE_LENGTH_FALLBACK = 1.0

ROOT_BONE_LENGTH_FACTOR = 1.25

POINT_KEY_PRECISION = 5

BONE_UID_KEY = "shot_rig_uid"

META_UID_KEY = "shot_rig_meta_uid"

META_LAST_WORK_MODE_KEY = "shot_rig_last_work_mode"

BLOCK_COPY_EXCLUDED_PROPERTIES = {
    "snap_migrated", "snap_shared_rotation",
    "block_color", "generated_ui_collection_color", "generated_ui_group_dissolved",
    "generated_ui_parent_uid", "generated_ui_group_parent_uid", "generated_ui_group_order",
    "generated_ui_built_collection_title", "generated_ui_group_name_is_custom",
    "switch_parent_ui_parent_uid", "custom_properties_ui_parent_uid",
    "list_block_name",
    "is_collection_block", "collection_uid", "parent_collection_uid",
    "collection_title", "collection_expanded", "local_enabled", "collection_tree_migrated",
    "rna_type",
    "owner_meta_uid",
    "bone_name",
    "bone_uid",
    "ik_pole_uid",
    "snap_parent_uid", "snap_controller_uid", "snap_source_uid",
    "ik_pole_reference",
    "switch_parent_primary_uid",
    "ik_fk_blend",
    "rig_chain_inherited_name",
    "rig_chain_property_name",
    "target_hide",
    "deform_state_valid",
    "deform_bb_handles_state",
    "smooth_bb_angle",
    "deform_bbone_segments_state",
    "deform_subdivide_state",
    "subdivide_weights_threshold_active",
    "bb_handles_threshold_active",
    "target_state_valid",
    "target_fk_state",
    "target_ik_state",
    "target_spline_state",
    "switch_parent_ui_inherited_name",
    "connector_deform_state",
    "connector_deform_state_valid",
    "connector_fk_state",
    "connector_ik_state",
    "switch_parent_original_display",
    "switch_parent_root_display",
    "custom_properties_ui_available",
    "runtime_ik_chain",
    "runtime_follow_chain",
}

BLOCK_COPY_DEPENDENCY_STATE_PROPERTIES = {
    "deform_state_valid",
    "deform_bb_handles_state",
    "deform_bbone_segments_state",
    "deform_subdivide_state",
    "subdivide_weights_threshold_active",
    "bb_handles_threshold_active",
    "target_state_valid",
    "target_fk_state",
    "target_ik_state",
    "target_spline_state",
    "connector_deform_state",
    "connector_deform_state_valid",
    "connector_fk_state",
    "connector_ik_state",
}

MIRRORED_BLOCK_NAME_PROPERTIES = {
    "snap_parent", "snap_controller", "snap_source",
    "block_label",
    "rig_chain_name",
    "collection_group",
    "subcollection_group",
    "ik_pole_bone",
    "switch_parent_primary_name",
}

MIRROR_COMPARISON_EXCLUDED_PROPERTIES = {
    "rig_chain_property_name",
    "block_color", "generated_ui_collection_color", "generated_ui_group_dissolved",
    "generated_ui_parent_uid", "generated_ui_group_parent_uid", "generated_ui_group_order",
    "switch_parent_ui_parent_uid", "custom_properties_ui_parent_uid",
    # These values only describe how an individual row is presented in the
    # add-on UI. They may legitimately differ after selecting, expanding or
    # reordering blocks and must not affect functional mirror detection.
    "collapsed",
    "shapes_collapsed",
    "generated_ui_order",
    "generated_ui_hidden",
    "generated_ui_group_name",
    "generated_ui_group_hidden",
    "custom_properties_ui_order",
    "custom_properties_ui_hidden",
    "custom_properties_ui_available",
    "switch_parent_ui_order",
    "switch_parent_ui_hidden",
    "fk_shape_transforms_collapsed",
    "ik_shape_transforms_collapsed",
    "spl_shape_transforms_collapsed",
    "tweak_shape_transforms_collapsed",
    "bb_shape_transforms_collapsed",
    "tgt_shape_transforms_collapsed",
}

BONE_RULE_CLIPBOARD = {
    "values": None,
    "dependency_state": None,
    "source_bone": "",
    "source_meta": "",
    "source_pair_uid": "",
    "chain_name_is_inherited": False,
}

BONE_RULE_SET_CLIPBOARD = {
    "blocks": None,
    "source_meta": "",
}

RETARGET_RULE_CLIPBOARD = {
    "values": None,
    "bake_channels": None,
    "source_owner": "",
    "source_target_bone": "",
}

RETARGET_RULE_SET_CLIPBOARD = {"blocks": None}

ORIENTATION_RULE_CLIPBOARD = {"values": None, "source_bone": ""}

ORIENTATION_RULE_SET_CLIPBOARD = {"blocks": None}

IS_SYNCING_RETARGET_RULE = False

IS_SYNCING_RETARGET_SELECTION = False

IS_SYNCING_ORIENTATION_SELECTION = False

IS_SYNCING_SHARED_TARGET = False

ACTIVE_FK_IK_BAKE_CHANNELS = None

RETARGET_CONSTRAINT_ITEMS = (
    ("COPY_LOCATION", "Copy Location", "Transfer the position of the source bone."),
    ("COPY_ROTATION", "Copy Rotation", "Transfer the orientation of the source bone."),
    ("COPY_SCALE", "Copy Scale", "Transfer the scale of the source bone."),
    ("COPY_TRANSFORMS", "Copy Transform", "Transfer position, orientation, and scale together."),
    ("TRANSFORM", "Transformation", "Map a source transform range to an output transform range."),
)

RETARGET_SPACE_ITEMS = (
    ("WORLD", "World Space", "Use the scene's global coordinate system."),
    ("POSE", "Pose Space", "Use the armature object's coordinate system."),
    ("LOCAL_WITH_PARENT", "Local With Parent", "Use the bone's local coordinates, including the effect of its parent."),
    ("LOCAL", "Local Space", "Use the bone's local coordinates without the parent's pose."),
)

RETARGET_TARGET_SPACE_ITEMS = RETARGET_SPACE_ITEMS + (
    (
        "LOCAL_OWNER_ORIENT",
        "Local Space (Owner Orientation)",
        "Evaluate the target in a local space aligned to the owner bone",
    ),
)

RETARGET_AXIS_ITEMS = (
    ("X", "X", ""),
    ("Y", "Y", ""),
    ("Z", "Z", ""),
)

WGT_COLLECTION_NAME = "WGT's"

WIDGET_LIBRARY_FILENAME = "widgets.blend"

DEFAULT_CUSTOM_SHAPE_WIRE_WIDTH = 2.0
POINT_WIDGET_SEGMENT_SCALE = 0.15

BB_GUIDE_CONSTRAINT_PREFIX = "BB Auto "
FK_AIM_CONSTRAINT = "FK Damped Track"
FK_DYNAMICS_CONSTRAINT = "FK Dynamics"
FK_CONTACT_CONSTRAINT = "FK Dynamics Curve Contact"
TWEAK_DYNAMICS_CONSTRAINT = "Tweak Dynamics"
TWEAK_TANGENT_CONSTRAINT = "Tweak Dynamics Tangent"
SUBDIVIDE_BB_SCALE_CONSTRAINT = "Subdivide BB Scale"

SHOT_RIG_MANAGED_CONSTRAINT_NAMES = {
    FK_AIM_CONSTRAINT,
    FK_DYNAMICS_CONSTRAINT,
    FK_CONTACT_CONSTRAINT,
    TWEAK_DYNAMICS_CONSTRAINT,
    TWEAK_TANGENT_CONSTRAINT,
    "Tweak Interpolation Start",
    "Tweak Interpolation End",
    "Tweak Interpolation Location Start",
    "Tweak Interpolation Location End",
    "Tweak Interpolation Scale Start",
    "Tweak Interpolation Scale End",
    "Tweak Interpolation Aim",
    "Tweak Aim Rotation",
    "Tweak Curve Sample",
    SUBDIVIDE_BB_SCALE_CONSTRAINT,
    "FK Copy Transforms",
    "FK Joint Offset",
    "No Stretch Connection",
    "IK Copy Transforms",
    "IK Rotation Blend",
    "IK Follow Copy Transforms",
    "SPL Copy Transforms",
    "SPL Follow Copy Transforms",
    "ORG Copy Transforms",
    "Target Copy Transforms",
    "Switch Parent",
    "IK Target Damped Track",
    "IK Parent Copy Rotation",
    "Stretch IK",  # Recognize the managed constraint on older rigs.
    "IK Target Copy Transforms",
    "Root Copy Scale",
}

DEFAULT_SHAPE_SETTINGS = {
    "fk": ("WGT-Circle", "THEME01"),
    "ik": ("WGT-Circle", "THEME03"),
    "spl": ("WGT-SimpleSphere", "THEME07"),
    "tweak": ("WGT-SimpleSphere", "THEME04"),
    "bb": ("WGT-Pyramid", "THEME11"),
    "tgt": ("WGT-SimpleSphere", "THEME09"),
}

IS_SYNCING_RULE_NAMES = False

IS_SYNCING_ACTIVE_RULE = False

RULE_NAME_SYNC_INTERVAL = 0.50

IK_FK_VISIBILITY_INTERVAL = 0.20

GENERATED_SUBCOLLECTION_INDENT_FACTOR = 0.03

MSGBUS_OWNER = object()

PENDING_STRETCH_UPDATES = {}

IS_UPDATING_RULE_DEPENDENCIES = False

RULE_SYNC_SIGNATURES = {}

IK_FK_VISIBILITY_CACHE = {}

BONE_VISIBILITY_COLLECTIONS_KEY = "shot_rig_visibility_collections"

ENUM_STRING_CACHE = {}

RULE_STORAGE_KEY = "shot_rig_bone_rules"

RIG_RUNTIME_RULE_STORAGE_KEY = "shot_rig_runtime_bone_rules"

RIG_DRIVER_BONE_MAP_KEY = "shot_rig_driver_bone_map"

RIG_DRIVER_BONE_ALIAS_MAP_KEY = "shot_rig_driver_bone_alias_map"

RIG_META_POSE_DRIVER_PATHS_KEY = "shot_rig_meta_pose_driver_paths"

RIG_META_CUSTOM_PROPERTY_MAP_KEY = "shot_rig_meta_custom_property_map"

RIG_META_CONSTRAINT_MAP_KEY = "shot_rig_meta_constraint_map"

RIG_UNRESOLVED_DRIVER_TARGETS_KEY = "shot_rig_unresolved_driver_targets"

TECHNICAL_POSE_PROPERTY_NAMES = frozenset({
    "lockInfluenceWeights",
    "original_name",
    "rigify_parameters",
    "rigify_type",
})

TECHNICAL_POSE_PROPERTY_PREFIXES = (
    "rigify_",
)

RIG_DEFORM_SEGMENT_MAP_KEY = "shot_rig_deform_segment_map"

RIG_ORG_SEGMENT_MAP_KEY = "shot_rig_org_segment_map"

RIG_META_RECOVERY_BACKUP_KEY = "shot_rig_meta_recovery_backup"

META_RECOVERY_BACKUP_MARKER_KEY = "shot_rig_is_meta_recovery_backup"

MESH_SUBDIVIDE_WEIGHT_GROUPS_KEY = "shot_rig_subdivide_weight_groups"

MESH_VERTEX_GROUP_BINDINGS_KEY = "shot_rig_vertex_group_bindings"

RULE_STORAGE_BACKUP_KEY = "shot_rig_bone_rules_backup"

RULE_STORAGE_EMPTY_CONFIRMED_KEY = "shot_rig_bone_rules_empty_confirmed"

RULE_STORAGE_VERSION = 2

PAIR_UID_KEY = "shot_rig_pair_uid"

IS_SWITCHING_RIG_CONTEXT = False

IS_UNDOING_SHOT_RIG = False

RULE_STORAGE_SIGNATURES = {}
RULE_STORAGE_INPUTS = {}

RULE_STORAGE_INTERVAL = 2.0

LOADED_META_OBJECTS = {}

MISSING_PAIR_STATUS_CACHE = {}

SIDEBAR_SHORTCUT_SCOPE_BY_WINDOW = {}

def id_data_is_library_linked(id_data):
    if id_data is None:
        return False
    try:
        return bool(id_data.library) and not bool(id_data.override_library)
    except (AttributeError, ReferenceError):
        return False

def id_data_is_editable(id_data):
    return id_data is not None and not id_data_is_library_linked(id_data)

def id_property_path(key):
    escaped = str(key).replace("\\", "\\\\").replace('"', '\\"')
    return f'["{escaped}"]'

def mark_id_property_overridable(id_data, key):
    if id_data is None:
        return False
    try:
        id_data.property_overridable_library_set(id_property_path(key), True)
        return True
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return False

def set_id_property(id_data, key, value, overridable=True):
    if not id_data_is_editable(id_data):
        return False
    try:
        id_data[key] = value
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return False
    if overridable:
        mark_id_property_overridable(id_data, key)
    return True

def clamp_factor(value, default=0.0):
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = default
    return max(0.0, min(1.0, value))

def set_factor_id_property(id_data, key, value, overridable=True):
    if not set_id_property(id_data, key, clamp_factor(value), overridable=overridable):
        return False
    try:
        id_data.id_properties_ui(key).update(
            min=0.0,
            max=1.0,
            soft_min=0.0,
            soft_max=1.0,
            precision=3,
            **({"description": "Blend between the enabled kinematics systems for this chain."}
               if key.startswith("shot_rig_ik_fk_") else
               {"description": "Blend the IK end bone toward the target's rotation."}
               if key.startswith("shot_rig_ik_rotation_") else {}),
        )
    except (AttributeError, TypeError, RuntimeError):
        pass
    return True

def mark_shot_rig_id_properties_overridable(id_data):
    if id_data is None:
        return
    try:
        keys = tuple(id_data.keys())
    except (AttributeError, TypeError, ReferenceError):
        return
    for key in keys:
        if str(key).startswith("shot_rig_"):
            mark_id_property_overridable(id_data, key)

def delete_id_property(id_data, key):
    if not id_data_is_editable(id_data):
        return False
    try:
        if key in id_data:
            del id_data[key]
            return True
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return False
    return False

def set_bone_id_property(bone, key, value, overridable=True):
    owner_data = getattr(bone, "id_data", None)
    if not id_data_is_editable(owner_data):
        return False
    try:
        bone[key] = value
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return False
    if overridable:
        mark_id_property_overridable(bone, key)
    return True

RULE_STORAGE_CACHE = {}

META_UID_VALIDATION_CACHE = {}

RIG_CONTEXT_SYNC_INTERVAL = 0.50

def ik_parent_bone_name(source_name):
    return generated_bone_name(IK_PREFIX, source_name, "_Parent")

def ik_target_bone_name(source_name):
    return generated_bone_name(IK_PREFIX, source_name, "_Target")

def ik_pole_bone_name(source_name):
    return generated_bone_name(CTRL_PREFIX, source_name, "_PoleTarget")

def is_automatic_pole_name(name):
    return bool(re.search(r"_PoleTarget(?:[._\-\s][LlRr])?(?:\.\d{3,})?$", name))

def spline_curve_object_name(rig_name, source_name):
    return f"{rig_name}_SPL_{source_name}"

def spline_control_bone_name(source_name, index, count):
    return generated_segment_bone_name(SPL_PREFIX, source_name, index, count)

def automatic_ik_pole_bone_name(source_name, block_label=""):
    return generated_bone_name(
        CTRL_PREFIX,
        (block_label or "").strip() or source_name,
        "_PoleTarget",
    )

def armature_object_poll(_self, obj):
    return obj is not None and obj.type == "ARMATURE"

SIDE_SUFFIX_PATTERN = re.compile(
    r"^(.*?)([._\-\s])([LlRr])$"
)

SIDE_WORD_PATTERN = re.compile(
    r"^(.*?)([._\-\s]?)(left|right)$",
    re.IGNORECASE,
)

EMBEDDED_SIDE_TOKEN_PATTERN = re.compile(r"Left|Right|LEFT|RIGHT")

def embedded_side_token(name):
    match = EMBEDDED_SIDE_TOKEN_PATTERN.search(name or "")
    if not match:
        return ""
    return "L" if match.group(0).upper() == "LEFT" else "R"

def flip_embedded_side_tokens(name):
    def replace(match):
        token = match.group(0)
        if token == "Left":
            return "Right"
        if token == "Right":
            return "Left"
        return "RIGHT" if token == "LEFT" else "LEFT"

    return EMBEDDED_SIDE_TOKEN_PATTERN.sub(replace, name or "")

def bone_name_side(name):
    match = SIDE_SUFFIX_PATTERN.match(name or "")
    if match:
        return match.group(3).upper()
    match = SIDE_WORD_PATTERN.match(name or "")
    if match:
        return "L" if match.group(3).lower() == "left" else "R"
    return embedded_side_token(name)

def flip_side_name(name):
    match = SIDE_SUFFIX_PATTERN.match(name or "")
    if match:
        side = match.group(3)
        flipped = "R" if side.upper() == "L" else "L"
        if side.islower():
            flipped = flipped.lower()
        return f"{match.group(1)}{match.group(2)}{flipped}"

    match = SIDE_WORD_PATTERN.match(name or "")
    if match:
        word = match.group(3)
        flipped = "right" if word.lower() == "left" else "left"
        if word.isupper():
            flipped = flipped.upper()
        elif word[0].isupper():
            flipped = flipped.capitalize()
        return f"{match.group(1)}{match.group(2)}{flipped}"
    return flip_embedded_side_tokens(name)

def split_side_suffix(name):
    match = SIDE_SUFFIX_PATTERN.match(name or "")
    if match:
        return match.group(1), f"{match.group(2)}{match.group(3)}"

    match = SIDE_WORD_PATTERN.match(name or "")
    if match:
        return match.group(1), f"{match.group(2)}{match.group(3)}"

    return name or "", ""

def generated_bone_name(prefix, source_name, suffix=""):
    base_name, side_suffix = split_side_suffix(source_name)
    return f"{prefix}{base_name}{suffix}{side_suffix}"

def generated_segment_bone_name(prefix, source_name, index, count):
    suffix = f".{index + 1:03d}" if count > 1 else ""
    return generated_bone_name(prefix, source_name, suffix)

def switched_control_bone_name(prefix, source_name, switch_direction=False):
    """Name a user control whose rest direction was reversed."""
    return generated_bone_name(
        prefix,
        source_name,
        "_SD" if switch_direction else "",
    )

def existing_control_bone_name(rig_obj, prefix, source_name):
    """Resolve current and pre-0.45 control names without breaking old rigs."""
    standard_name = generated_bone_name(prefix, source_name)
    if (
        prefix == FK_PREFIX
        and rig_obj
        and switched_control_bone_name(MCH_PREFIX, source_name, True)
        in rig_obj.pose.bones
    ):
        return standard_name
    switched_name = switched_control_bone_name(prefix, source_name, True)
    if rig_obj and switched_name in rig_obj.pose.bones:
        return switched_name
    return standard_name

def source_name_from_generated(generated_name, prefix, suffixes=()):
    if not generated_name.startswith(prefix):
        return ""
    body = generated_name[len(prefix):]
    base_name, side_suffix = split_side_suffix(body)
    for suffix in suffixes:
        if base_name.endswith(suffix):
            return f"{base_name[:-len(suffix)]}{side_suffix}"
    return f"{base_name}{side_suffix}"

def mirror_side_text(name):
    flipped = flip_side_name(name)
    if flipped != name:
        return flipped

    def replace_suffix(match):
        side = match.group(2)
        replacement = "R" if side.upper() == "L" else "L"
        if side.islower():
            replacement = replacement.lower()
        return f"{match.group(1)}{replacement}"

    mirrored = re.sub(
        r"([._\-\s])([LlRr])(?=($|[._\-\s]))",
        replace_suffix,
        name or "",
    )
    mirrored = re.sub(
        r"\b(left|right)\b",
        lambda match: (
            "Right"
            if match.group(1) == "Left"
            else "Left"
            if match.group(1) == "Right"
            else "RIGHT"
            if match.group(1) == "LEFT"
            else "LEFT"
            if match.group(1) == "RIGHT"
            else "right"
            if match.group(1) == "left"
            else "left"
        ),
        mirrored,
        flags=re.IGNORECASE,
    )
    return mirrored

def serialize_switch_parent_options(rule):
    return [
        {
            "bone_name": str(item.bone_name or ""),
            "bone_uid": str(item.bone_uid or ""),
        }
        for item in getattr(rule, "switch_parents", ())
    ]

def get_props(context):
    return context.scene.shot_rig_props


def list_name_matcher(ui_list):
    """Blender-style substring/glob search. Invert the whole row, not each field."""
    pattern = ui_list.filter_name
    if not pattern:
        return None
    match = re.compile(fnmatch.translate("*" + pattern + "*"), re.IGNORECASE).match
    invert = ui_list.use_filter_invert
    return lambda *names: any(name and match(name) for name in names) != invert


def baked_action_name(name):
    base = re.sub(r" - Baked(?:\.\d+)?$", "", name)
    return base.encode("utf-8")[:51].decode("utf-8", "ignore") + " - Baked"


def format_actionable_status(message, is_error=False):
    lines = [line.strip() for line in str(message or "").splitlines() if line.strip()]
    if not lines:
        return ""
    first = lines[0]
    if first.startswith("ERROR:"):
        first = first[len("ERROR:"):].strip()
        is_error = True
    if not first.startswith(("Result:", "Problem:")):
        first = f"{'Problem' if is_error else 'Result'}: {first}"
    result, details, tips = [first], [], []
    generic_tips = {
        "No action required.",
        "Review the named bone or Bone Block, correct its settings, and repeat the operation.",
    }
    for line in lines[1:]:
        prefix, separator, value = line.partition(": ")
        if separator and prefix in {"Action", "Solution", "Tip"}:
            if value not in generic_tips and value not in tips:
                tips.append(value)
            continue
        if separator and prefix in {"Context", "Description"}:
            if value == "Current Shot_Rig operation.":
                continue
            line = f"Context: {value}"
        if line.startswith(("Context:", "Details:", "WARNING:", "ERROR:", "Result:", "Problem:")):
            if details:
                result.append("Details: " + " | ".join(details))
                details.clear()
            result.append(line)
        else:
            details.append(line)
    if details:
        result.append("Details: " + " | ".join(details))
    result.extend(f"Action: {tip}" for tip in tips)
    return "\n".join(result)

def localized_info_status(message):
    return _m_localization.report(format_actionable_status(message))

def set_status(context, message, is_error=False, severity=None):
    props = get_props(context)
    props.status_message = format_actionable_status(message, is_error)
    props.status_is_error = is_error
    props.status_severity = severity or ("ERROR" if is_error else "INFO")
    if props.status_severity in {"ERROR", "WARNING"}:
        props.messages_collapsed = False

def info_disclosure_icon(collapsed):
    return "RIGHTARROW" if collapsed else "DOWNARROW_HLT"


def ui_text_wrap_width(context, width_fraction=1.0):
    region_width = max(240, int(getattr(context.region, "width", 320)))
    ui_scale = max(
        0.5,
        float(getattr(context.preferences.system, "ui_scale", 1.0)),
    )
    available_pixels = region_width * max(0.1, width_fraction)
    return max(12, min(120, int(available_pixels / (8.5 * ui_scale))))

def status_paragraph_severity(paragraph, default="INFO"):
    normalized = str(paragraph or "").upper()
    if (
        default == "ERROR"
        or normalized.startswith(("PROBLEM:", "ERROR:"))
        or " ERROR:" in normalized
    ):
        return "ERROR"
    if (
        default == "WARNING"
        or normalized.startswith("WARNING:")
        or " WARNING:" in normalized
    ):
        return "WARNING"
    return "INFO"

def draw_wrapped_ui_text(
    layout,
    context,
    value,
    width_fraction=1.0,
    severity="INFO",
    translation="reports",
    info_status=False,
):
    width = ui_text_wrap_width(context, width_fraction)
    if info_status:
        value = format_actionable_status(value, severity == "ERROR")
    paragraphs = str(value or "").splitlines() or [""]
    for paragraph in paragraphs:
        paragraph_severity = status_paragraph_severity(
            paragraph,
            severity,
        )
        display_text = (_m_localization.report(paragraph) if translation == "reports"
                        else _m_localization.interface(paragraph))
        wrapped = textwrap.wrap(
            display_text,
            width=width,
            break_long_words=True,
            break_on_hyphens=False,
            replace_whitespace=False,
        ) or [""]
        for line_index, line in enumerate(wrapped):
            row = layout.row(align=True)
            row.alert = paragraph_severity == "ERROR"
            icon = "NONE"
            if line_index == 0:
                icon = {
                    "ERROR": "STATUS_ERROR",
                    "WARNING": "STATUS_WARNING",
                }.get(paragraph_severity, "NONE")
            row.label(text=line, icon=icon, translate=False)

def cached_enum_string(value):
    value = str(value)
    return ENUM_STRING_CACHE.setdefault(value, value)

def stable_enum_value(namespace, identifier):
    if identifier == "__NONE__":
        return 0
    value = zlib.crc32(
        f"{namespace}:{identifier}".encode("utf-8")
    ) & 0x7FFFFFFF
    return value or 1


from . import localization as _m_localization


