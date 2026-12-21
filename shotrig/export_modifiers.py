# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small, versioned FBX model property, never a dump of arbitrary RNA or ID properties."""

import json
import math

import bpy


PROPERTY = "ShotRigModifiersV1"
_COMMON = ("show_viewport", "show_render", "show_in_editmode", "show_on_cage")
_SUBDIV = ("uv_smooth", "quality", "boundary_smooth", "show_only_control_edges",
           "use_creases", "use_custom_normals", "levels", "render_levels")
_FIELDS = {
    "SUBSURF": _SUBDIV + ("subdivision_type", "use_limit_surface"),
    "MULTIRES": _SUBDIV + ("use_sculpt_base_mesh", "sculpt_levels", "total_levels"),
    "SMOOTH": ("use_x", "use_y", "use_z", "factor", "iterations", "vertex_group", "invert_vertex_group"),
    "MIRROR": ("use_axis", "use_bisect_axis", "use_bisect_flip_axis", "use_clip",
               "use_mirror_vertex_groups", "use_mirror_merge", "use_mirror_u", "use_mirror_v",
               "use_mirror_udim", "mirror_offset_u", "mirror_offset_v", "offset_u", "offset_v",
               "merge_threshold", "bisect_threshold"),
}


def remember(source, armature, copy, apply):
    records = []
    before = True
    for mod in source.modifiers:
        if mod == armature:
            before = False
        if mod.type not in _FIELDS:
            continue
        values = {}
        for key in _COMMON + _FIELDS[mod.type]:
            if hasattr(mod, key):
                value = getattr(mod, key)
                values[key] = value if isinstance(value, (str, float, int)) else list(value)
        records.append(dict(name=mod.name, type=mod.type, before=before, values=values,
                            baked=mod.show_viewport and (apply or mod.type == "MIRROR")))
    if PROPERTY in copy:
        del copy[PROPERTY]
    if records:
        copy[PROPERTY] = json.dumps(records, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def model_writer(writer):
    """Attach the one opt-in property without enabling FBX export of private rig data."""
    def write(root, obj, scene_data):
        writer.fbx_data_object_elements(root, obj, scene_data)
        if obj.is_bone or obj.type != "MESH":
            return
        payload = obj.bdata.get(PROPERTY)
        if isinstance(payload, str):
            props = next(e for e in root.elems[-1].elems if e.id == b"Properties70")
            writer.elem_props_set(props, "p_string", PROPERTY.encode(), payload, custom=True)
    return write


def _validate(records):
    if not isinstance(records, list) or len(records) > 32:
        raise ValueError
    for rec in records:
        if (not isinstance(rec, dict) or not isinstance(rec.get("name"), str)
                or not isinstance(rec.get("before"), bool) or not isinstance(rec.get("baked"), bool)
                or not isinstance(rec.get("values"), dict) or rec.get("type") not in _FIELDS):
            raise ValueError
        # A live Mirror is never emitted: it would duplicate already bound
        # geometry, potentially many times for malformed third-party files.
        if rec["type"] == "MIRROR" and rec["values"].get("show_viewport") and not rec["baked"]:
            raise ValueError
        for key, value in rec["values"].items():
            if key not in _COMMON + _FIELDS[rec["type"]]:
                raise ValueError
            if key.endswith("axis"):
                if not isinstance(value, list) or len(value) != 3 or not all(type(v) is bool for v in value):
                    raise ValueError
            elif not isinstance(value, (str, int, float)) or (isinstance(value, float) and not math.isfinite(value)):
                raise ValueError
            if key in {"levels", "sculpt_levels", "render_levels", "total_levels", "iterations"}:
                if type(value) is not int or not 0 <= value <= (100 if key == "iterations" else 12):
                    raise ValueError


def restore(context, mesh):
    """Treat imported data as untrusted. Never load files, drivers or object references."""
    payload = mesh.get(PROPERTY)
    if payload is None:
        return []
    created = []
    warnings = []
    try:
        if not isinstance(payload, str) or len(payload) > 65536:
            raise ValueError
        records = json.loads(payload)
        _validate(records)
        before_index = 0
        viewport_faces = render_faces = max(len(mesh.data.polygons), (len(mesh.data.loops) + 3) // 4, 1)
        for rec in records:
            kind, values = rec["type"], rec["values"]
            mod = mesh.modifiers.new(rec["name"], kind)
            if not mod:
                raise ValueError
            created.append(mod)
            mod.show_viewport = mod.show_render = False
            if rec["before"]:
                mesh.modifiers.move(len(mesh.modifiers) - 1, before_index)
                before_index += 1
            for key, value in values.items():
                if key not in {"show_viewport", "show_render", "levels", "render_levels", "sculpt_levels", "total_levels"}:
                    setattr(mod, key, value)
            if kind in {"MULTIRES", "SUBSURF"}:
                # Render-only modifiers must not consume the viewport budget.
                view = values.get("levels", 0)
                render = values.get("render_levels", 0)
                view_limit = _safe_level(view, viewport_faces)
                render_limit = _safe_level(render, render_faces)
                if kind == "MULTIRES":
                    # No sculpt grids travel in FBX. Build only bounded display
                    # levels; retain the full original values in the property.
                    warnings.append("Multires: display levels only, no sculpt data")
                    if not rec["baked"]:
                        with context.temp_override(object=mesh, active_object=mesh):
                            for _ in range(max(view_limit, render_limit)):
                                if "FINISHED" not in bpy.ops.object.multires_subdivide(modifier=mod.name):
                                    break
                    view_limit = min(view_limit, mod.total_levels)
                    render_limit = min(render_limit, mod.total_levels)
                    mod.sculpt_levels = min(mod.total_levels, values.get("sculpt_levels", 0))
                if (view_limit < view or render_limit < render) and not rec["baked"]:
                    warnings.append("Subdivision level limited on import")
                mod.levels = view_limit
                mod.render_levels = render_limit
                if not rec["baked"] and values.get("show_viewport"):
                    viewport_faces *= 4**view_limit
                if not rec["baked"] and values.get("show_render"):
                    render_faces *= 4**render_limit
            if not rec["baked"] and kind != "MIRROR":
                mod.show_viewport = values.get("show_viewport", False)
                mod.show_render = values.get("show_render", False)
    except (ValueError, KeyError, TypeError, RuntimeError, OverflowError, RecursionError, AttributeError):
        for mod in reversed(created):
            mesh.modifiers.remove(mod)
        return ["Invalid or unsupported modifier settings"]
    return warnings


def _safe_level(level, faces):
    level = min(level, 4)
    while level and faces * 4**level > 500_000:
        level -= 1
    return level
