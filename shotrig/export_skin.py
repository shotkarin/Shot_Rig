# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Prepare private mesh copies for a baked Shot_Rig export skeleton."""

from dataclasses import dataclass
from hashlib import blake2s

import bpy
import numpy as np

from . import animation, export_modifiers


SOURCE_KEYS = "shot_rig_source_key_count"
LINEARIZED = "shot_rig_source_preserve_volume"


@dataclass(frozen=True)
class PreparedSkin:
    source: object
    copy: object
    modifier: object
    mirror_bindings: tuple
    shape_samples: list
    applied: bool = False


def _animated_path(obj):
    """A mesh can have empty AnimData or even an assigned skeleton Action."""
    data = obj.animation_data
    if not data:
        return None

    def curves():
        yield from data.drivers
        yield from animation.iter_action_fcurves(data.action, data.action_slot)
        if data.use_nla:
            for track in data.nla_tracks:
                if track.mute:
                    continue
                for strip in track.strips:
                    if not strip.mute:
                        yield from animation.iter_action_fcurves(strip.action, strip.action_slot)

    for curve in curves():
        path = curve.data_path
        if (curve.mute or (curve.group and curve.group.mute)
                or not (curve.keyframe_points or curve.sampled_points or curve.driver or curve.modifiers)):
            continue
        if path.startswith(("pose.bones[", '["')) or path in {"hide_render", "hide_viewport", "hide_select"}:
            continue
        try:
            obj.path_resolve(path)
        except ValueError:
            continue
        return path
    return None


def mesh_rejection(obj, rig, mod, apply_modifiers=False):
    keys = obj.data.shape_keys
    if keys and not keys.use_relative:
        return "Absolute Shape Keys are not supported"
    if obj.constraints:
        return f"Object constraint: {obj.constraints[0].name}"
    path = _animated_path(obj)
    if path:
        return f"Object animation: {path}"
    if obj.parent is not None and (obj.parent != rig or obj.parent_type != "OBJECT"):
        return "Parent must be the RIG object or empty"
    if not mod.use_vertex_groups:
        return "Vertex Groups disabled"
    if mod.use_bone_envelopes:
        return "Bone Envelopes enabled"
    if mod.vertex_group:
        return f"Armature mask: {mod.vertex_group}"
    before_armature = True
    has_mirror = any(m.type == "MIRROR" and m.show_viewport for m in obj.modifiers)
    for modifier in obj.modifiers:
        if modifier == mod:
            before_armature = False
        elif not modifier.show_viewport:
            continue
        elif modifier.type in {"SUBSURF", "MULTIRES", "SMOOTH"}:
            if before_armature and not apply_modifiers and has_mirror:
                return f"Enable Apply Modifiers for: {modifier.name}"
            if getattr(modifier, "use_adaptive_subdivision", False):
                return f"Unsupported modifier: {modifier.name} (adaptive subdivision)"
        elif not (before_armature and modifier.type == "MIRROR"):
            return f"Unsupported modifier: {modifier.name} ({modifier.type})"
    return None


def _drive(block, channel, owner, path):
    driver = block.driver_add(channel).driver
    driver.type = 'AVERAGE'
    var = driver.variables.new()
    var.type = "SINGLE_PROP"
    var.targets[0].id_type = owner.id_type
    var.targets[0].id = owner
    var.targets[0].data_path = path


def _topology(data):
    corners = np.empty(len(data.loops), dtype=np.int32)
    data.loops.foreach_get("vertex_index", corners)
    return len(data.vertices), len(data.edges), len(data.polygons), corners.tobytes()


def freeze_bind_modifiers(context, mesh, armature, source, apply_modifiers=False):
    """Evaluate the selected stack in bind space. Never bake an animated pose."""
    index = tuple(mesh.modifiers).index(armature)
    if not apply_modifiers and not any(m.type == "MIRROR" and m.show_viewport for m in mesh.modifiers):
        return
    prefix = [m for i, m in enumerate(mesh.modifiers)
              if i < index or (apply_modifiers and i > index and m.show_viewport)]
    if not any(mod.show_viewport for mod in prefix):
        for mod in prefix:
            mesh.modifiers.remove(mod)
        return
    suffix = [(mod, mod.show_viewport) for mod in mesh.modifiers if mod not in prefix]
    for mod, _ in suffix:
        mod.show_viewport = False
    keys = mesh.data.shape_keys
    if keys:
        # Evaluate the bind pose and each relative delta separately. A merged
        # seam or bisect can change topology; never pair vertices by guesswork.
        keys.animation_data_clear()
        flatten_shape_masks(mesh, keys, force=True)
        for block in keys.key_blocks[1:]:
            block.mute = False
            block.slider_min = min(block.slider_min, 0.)
            block.slider_max = max(block.slider_max, 1.)
            block.value = 0.
    context.view_layer.update()
    dg = context.evaluated_depsgraph_get()
    baked = bpy.data.meshes.new_from_object(mesh.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    shapes = []
    if keys:
        topology = _topology(baked)
        for block in keys.key_blocks[1:]:
            block.value = 1.
            context.view_layer.update()
            data = mesh.evaluated_get(dg).data
            if _topology(data) != topology:
                bpy.data.meshes.remove(baked)
                return f"Modifier stack changes topology for Shape Key: {block.name}"
            coords = np.empty(len(data.vertices) * 3, dtype=np.float32)
            data.vertices.foreach_get("co", coords)
            shapes.append(coords)
            block.value = 0.
    previous = mesh.data
    mesh.data = baked
    if not previous.users:
        bpy.data.meshes.remove(previous)
    for mod in prefix:
        mesh.modifiers.remove(mod)
    for mod, visible in suffix:
        mod.show_viewport = visible
    if shapes:
        original = source.data.shape_keys
        mesh.shape_key_add(name=original.reference_key.name, from_mix=False)
        for src, coords in zip(original.key_blocks[1:], shapes):
            block = mesh.shape_key_add(name=src.name, from_mix=False)
            block.data.foreach_set("co", coords)
            block.slider_min, block.slider_max = src.slider_min, src.slider_max
            # Temporary links for the reference pass; bind_shapes replaces
            # them with the export clip curves before returning the copy.
            for channel in ("value", "mute"):
                _drive(block, channel, original, src.path_from_id(channel))


def prepare_meshes(context, rig, collection, bones, apply_modifiers=False):
    inputs = []
    skipped = []
    for obj in context.scene.objects:
        if obj.type != "MESH":
            continue
        armatures = [mod for mod in obj.modifiers if mod.type == "ARMATURE"]
        bound = [mod for mod in armatures if mod.object == rig]
        if not bound:
            continue
        mod = next((mod for mod in bound if mod.show_viewport), None)
        if obj.name not in context.view_layer.objects:
            skipped.append((obj.name, "Excluded from the current View Layer"))
        elif not mod:
            skipped.append((obj.name, "Armature disabled in viewport"))
        elif sum(m.show_viewport for m in armatures) != 1:
            skipped.append((obj.name, "Multiple active Armature modifiers"))
        elif reason := mesh_rejection(obj, rig, mod, apply_modifiers):
            skipped.append((obj.name, reason))
        else:
            inputs.append((obj, mod))
    excluded = {bone.name for bone in rig.data.bones if bone.use_deform and bone.name not in bones}
    result = []
    for obj, armature in inputs:
        copy = obj.copy()
        copy.animation_data_clear()
        copy.name = f"EXPORT-{obj.name}"
        copy.data = obj.data.copy()
        copy.hide_viewport = False
        copy.hide_select = False
        copy.show_only_shape_key = False
        collection.objects.link(copy)
        context.view_layer.update()
        copy.hide_set(False)
        mod = copy.modifiers[armature.name]
        mod.use_multi_modifier = False
        export_modifiers.remember(obj, armature, copy, apply_modifiers)
        if reason := freeze_bind_modifiers(context, copy, mod, obj, apply_modifiers):
            skipped.append((obj.name, reason))
            discard_mesh(copy)
            continue
        dg = context.evaluated_depsgraph_get()
        mesh_world = obj.evaluated_get(dg).matrix_world
        mirror_bindings = []
        for before in obj.modifiers:
            if before == armature:
                break
            if before.show_viewport and before.type == "MIRROR" and before.mirror_object:
                anchor = before.mirror_object
                mirror_bindings.append((anchor, mesh_world.inverted() @ anchor.evaluated_get(dg).matrix_world))
        excluded_groups = {group.index for group in copy.vertex_groups if group.name in excluded}
        if excluded_groups and any(g.group in excluded_groups and g.weight > 0.0
                                   for v in copy.data.vertices for g in v.groups):
            skipped.append((obj.name, "Weighted deform bones outside the export skeleton"))
            discard_mesh(copy)
            continue
        result.append(PreparedSkin(obj, copy, mod, tuple(mirror_bindings), [], apply_modifiers))
    return result, skipped


def moving_mirror_bindings(meshes, depsgraph, tolerance):
    for item in meshes:
        if not item.mirror_bindings:
            continue
        mesh_inverse = item.source.evaluated_get(depsgraph).matrix_world.inverted()
        for anchor, original in item.mirror_bindings:
            current = mesh_inverse @ anchor.evaluated_get(depsgraph).matrix_world
            if any(abs(a - b) > tolerance for row_a, row_b in zip(original, current) for a, b in zip(row_a, row_b)):
                yield item.source.name
                break


def discard_mesh(mesh):
    data = mesh.data
    bpy.data.objects.remove(mesh, do_unlink=True)
    if not data.users:
        bpy.data.meshes.remove(data)


def sample_shapes(meshes, depsgraph):
    for item in meshes:
        keys = item.source.data.shape_keys
        if keys:
            blocks = keys.evaluated_get(depsgraph).key_blocks
            item.shape_samples.append([0. if b.mute else b.value for b in blocks[1:]])


def flatten_shape_masks(mesh, keys, *, force=False):
    """FBX morphs have deltas but no Blender vertex group mask."""
    blocks = keys.key_blocks[1:]
    if not any(b.vertex_group or (force and b.relative_key != keys.reference_key) for b in blocks):
        return
    base = np.empty((len(mesh.data.vertices), 3), dtype=np.float32)
    keys.reference_key.data.foreach_get("co", base.ravel())
    deltas = []
    for block in blocks:
        coords, ref = np.empty_like(base), np.empty_like(base)
        block.data.foreach_get("co", coords.ravel())
        block.relative_key.data.foreach_get("co", ref.ravel())
        delta = coords - ref
        group = mesh.vertex_groups.get(block.vertex_group) if block.vertex_group else None
        if group:
            mask = np.zeros(len(base), dtype=np.float32)
            for v in mesh.data.vertices:
                mask[v.index] = next((g.weight for g in v.groups if g.group == group.index), 0.)
            delta *= mask[:, None]
        deltas.append(delta)
    for block, delta in zip(blocks, deltas):
        block.vertex_group = ""
        block.relative_key = keys.reference_key
        block.data.foreach_set("co", (base + delta).ravel())


def bind_shapes(item, output, frames):
    """Keep one morph per authored key. Each skeleton Action drives its own mix."""
    keys = item.copy.data.shape_keys
    if not keys:
        return
    keys.animation_data_clear()
    flatten_shape_masks(item.copy, keys)
    item.copy[SOURCE_KEYS] = len(keys.key_blocks) - 1
    action = output.animation_data.action
    for block, samples in zip(keys.key_blocks[1:], zip(*item.shape_samples), strict=True):
        # Stable across Add Animation to EXPORT and independent of Blender's .001 suffixes.
        identity = (item.source.name + "\0" + block.name).encode()
        prop = "shot_rig_morph_" + blake2s(identity, digest_size=12).hexdigest()
        output[prop] = float(samples[0])
        path = f'["{prop}"]'
        curve = action.fcurve_ensure_for_datablock(output, path, group_name="Shape Keys")
        points = curve.keyframe_points
        points.add(len(frames))
        points.foreach_set("co", np.column_stack((frames, samples)).astype(np.float32).ravel())
        for point in points:
            point.interpolation = "LINEAR"
        curve.update()
        block.mute = False
        _drive(block, "value", output, path)


def bind_prepared_meshes(meshes, output, moving_mirrors, skipped, frames):
    bound = []
    for item in meshes:
        source, mesh = item.source, item.copy
        if source.name in moving_mirrors:
            skipped.append((source.name, "Mirror reference moves relative to mesh"))
            discard_mesh(mesh)
            continue
        if source.parent is not None:
            mesh.parent = output
        item.modifier.object = output
        # Capture Preserve Volume on the reference copy, then fit corrections
        # against the linear skin that FBX actually transfers.
        if item.modifier.use_deform_preserve_volume:
            mesh[LINEARIZED] = True
            item.modifier.use_deform_preserve_volume = False
        bind_shapes(item, output, frames)
        bound.append(item)
    return bound
