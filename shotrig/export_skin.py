# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Prepare private mesh copies for a baked Shot_Rig export skeleton."""

from dataclasses import dataclass

import bpy


@dataclass(frozen=True)
class PreparedSkin:
    source: object
    copy: object
    modifier: object
    mirror_bindings: tuple


def supported_export_mesh(obj, rig, mod):
    if obj.data.shape_keys or obj.animation_data or obj.constraints:
        return False
    if obj.parent is not None and (obj.parent != rig or obj.parent_type != "OBJECT"):
        return False
    if (not mod.use_vertex_groups or mod.use_bone_envelopes or mod.use_deform_preserve_volume
            or mod.use_multi_modifier or mod.vertex_group):
        return False
    before_armature = True
    for modifier in obj.modifiers:
        if modifier == mod:
            before_armature = False
        elif modifier.show_viewport and (modifier.type not in ({"MIRROR"} if before_armature else {"SUBSURF"})):
            return False
    return True


def freeze_bind_modifiers(context, mesh, armature):
    """Apply pre-skin topology (Mirror) without modifying the source mesh."""
    index = tuple(mesh.modifiers).index(armature)
    if index == 0:
        return
    prefix = list(mesh.modifiers)[:index]
    suffix = [(mod, mod.show_viewport) for mod in list(mesh.modifiers)[index:]]
    for mod, _ in suffix:
        mod.show_viewport = False
    context.view_layer.update()
    dg = context.evaluated_depsgraph_get()
    baked = bpy.data.meshes.new_from_object(mesh.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    previous = mesh.data
    mesh.data = baked
    if not previous.users:
        bpy.data.meshes.remove(previous)
    for mod in prefix:
        mesh.modifiers.remove(mod)
    for mod, visible in suffix:
        mod.show_viewport = visible


def prepare_meshes(context, rig, collection, bones):
    inputs = []
    for obj in context.view_layer.objects:
        if obj.type != "MESH":
            continue
        armatures = [mod for mod in obj.modifiers if mod.type == "ARMATURE" and mod.show_viewport]
        bound = next((mod for mod in armatures if mod.object == rig), None)
        if bound is not None:
            inputs.append((obj, bound, len(armatures) == 1))
    excluded = {bone.name for bone in rig.data.bones if bone.use_deform and bone.name not in bones}
    skipped = []
    result = []
    for obj, armature, single_armature in inputs:
        if not single_armature or not supported_export_mesh(obj, rig, armature):
            skipped.append(obj.name)
            continue
        copy = obj.copy()
        copy.name = f"EXPORT-{obj.name}"
        copy.data = obj.data.copy()
        copy.hide_viewport = False
        copy.hide_select = False
        collection.objects.link(copy)
        context.view_layer.update()
        copy.hide_set(False)
        mod = copy.modifiers[armature.name]
        freeze_bind_modifiers(context, copy, mod)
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
            skipped.append(obj.name)
            discard_mesh(copy)
            continue
        result.append(PreparedSkin(obj, copy, mod, tuple(mirror_bindings)))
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


def bind_prepared_meshes(meshes, output, moving_mirrors, skipped):
    bound = []
    for item in meshes:
        source, mesh = item.source, item.copy
        if source.name in moving_mirrors:
            skipped.append(source.name)
            discard_mesh(mesh)
            continue
        if source.parent is not None:
            mesh.parent = output
        item.modifier.object = output
        bound.append(item)
    return bound
