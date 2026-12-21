# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read-only world-space FK collision surfaces. No Blender IDs live in the cache."""

from collections import defaultdict
from dataclasses import dataclass
from math import ceil

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


SETTINGS = "shot_rig_fk_collisions"


def _downstream(rig, links, tweak_joints=()):
    """Trace generated output, including subdivisions and B-Bone handles."""
    edges = defaultdict(set)
    for bone in rig.pose.bones:
        if bone.parent:
            edges[bone.parent.name].add(bone.name)
        for con in bone.constraints:
            if getattr(con, "target", None) == rig:
                edges[getattr(con, "subtarget", "")].add(bone.name)
            if con.type == "ARMATURE":
                for target in con.targets:
                    if target.target == rig:
                        edges[target.subtarget].add(bone.name)
        for handle in (bone.bone.bbone_custom_handle_start, bone.bone.bbone_custom_handle_end):
            if handle:
                edges[handle.name].add(bone.name)
    driven = {link[1] for link in links}
    driven.update(tweak_joints)
    todo = list(driven)
    while todo:
        for name in edges.get(todo.pop(), ()):
            if name not in driven:
                driven.add(name)
                todo.append(name)
    return driven


def _feedback(obj, rig, driven):
    # A body skinned to the same rig is safe if no dynamic output drives it.
    for mod in obj.modifiers:
        if mod.type == 'ARMATURE' and mod.object == rig:
            if mod.use_bone_envelopes or (mod.use_vertex_groups and
                    any(group.name in driven for group in obj.vertex_groups)):
                return True
    if obj.parent == rig and obj.parent_type == 'BONE' and obj.parent_bone in driven:
        return True
    for con in obj.constraints:
        if getattr(con, "target", None) == rig and getattr(con, "subtarget", "") in driven:
            return True
    for owner in (obj, obj.data, getattr(obj.data, "shape_keys", None)):
        if not owner or not owner.animation_data:
            continue
        for driver in owner.animation_data.drivers:
            for var in driver.driver.variables:
                for target in var.targets:
                    if target.id == rig and (target.bone_target in driven or
                            target.data_path.startswith("pose.bones[")):
                        return True
    return False


@dataclass
class Surface:
    geometry: tuple
    tree: BVHTree
    offset: Vector
    minimum: Vector
    maximum: Vector
    rotation: object = None
    scale: float = 1.

    def overlaps(self, start, end, radius):
        return all(min(start[i], end[i]) <= self.maximum[i] + radius and
                   max(start[i], end[i]) >= self.minimum[i] - radius for i in range(3))

    def clearance_push(self, point, radius):
        """Return the outward world-space correction for a bend sample."""
        p = point - self.offset
        if self.rotation is not None:
            p = (self.rotation.transposed() @ p) / self.scale
        reach = radius / self.scale
        if not self.overlaps(p, p, reach):
            return None
        nearest, normal, _, distance = self.tree.find_nearest(p)
        if nearest is None:
            return None
        inside = (p - nearest).dot(normal) < 0.
        depth = (reach + distance if inside else reach - distance) * self.scale
        if depth <= 1e-6:
            return None
        if self.rotation is not None:
            normal = self.rotation @ normal
        return normal * depth


def _surface(evaluated, cached, graph):
    mesh = evaluated.data
    if not mesh or not mesh.polygons:
        return None
    # Bulk reads include armature modifiers, shape keys and topology changes.
    # Keep translation out of the BVH: moving a rigid proxy can reuse the tree.
    points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    triangles = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.vertices.foreach_get("co", points)
    mesh.loop_triangles.foreach_get("vertices", triangles)
    transform = evaluated.matrix_world
    basis = transform.to_3x3()
    scales = basis.to_scale()
    uniform = (basis.is_orthogonal_axis_vectors and min(scales) > 1e-8
               and max(scales) - min(scales) <= max(scales) * 1e-6 and not basis.is_negative)
    rotation = basis.normalized() if uniform else None
    matrix = np.asarray(basis, dtype=np.float32)
    signature = hash(points.tobytes()), hash(triangles.tobytes()), None if uniform else matrix.tobytes()
    if cached and signature == cached.geometry:
        cached.offset = transform.translation.copy()
        if uniform:
            cached.rotation, cached.scale = rotation, scales.x
        return cached
    points = points.reshape(-1, 3)
    if not len(triangles) or not np.isfinite(points).all():
        return None
    if uniform:
        # Native construction avoids converting every vertex to a Python list.
        tree = BVHTree.FromObject(evaluated.original, graph)
    else:
        # Non-uniform scale or shear changes the nearest point metric. Bake
        # the linear transform into this BVH, leaving the Blender mesh intact.
        points = points @ matrix.T
        faces = triangles.reshape(-1, 3)
        if transform.is_negative:
            faces = faces[:, ::-1]
        tree = BVHTree.FromPolygons(points.tolist(), faces.tolist(), all_triangles=True)
    return Surface(signature, tree, transform.translation.copy(),
                   Vector(points.min(axis=0)), Vector(points.max(axis=0)), rotation,
                   scales.x if uniform else 1.)


class CollisionWorld:
    """One evaluated mesh per rig and surface, shared across all Bone Blocks."""

    def __init__(self, rig, links, settings, tweak_joints=()):
        self.settings = settings
        self.driven = _downstream(rig, links, tweak_joints)
        self.cache = {}
        self.groups = {}
        self.signature = ()
        self.members = set()
        self.automatic = any(not name for name, _ in settings.values())

    @staticmethod
    def enabled(obj):
        return (obj.type == "MESH" and any(m.type == "COLLISION" and m.show_viewport for m in obj.modifiers)
                and obj.collision is not None and obj.collision.use)

    def candidates(self, graph, name):
        if name:
            collection = bpy.data.collections.get(name)
            if collection:
                yield from collection.all_objects
            return  # A missing named collection is not the automatic mode.
        # frame_set can consume modifier edits before the depsgraph update
        # handler sees them. Recheck flags, but only build BVHs for matches.
        for obj in graph.view_layer.objects:
            if self.enabled(obj):
                yield obj.original

    def update(self, graph, rig):
        groups = {}
        cache = {}
        signature = []
        members = set()
        for collection_name, _ in self.settings.values():
            if collection_name in groups:
                continue
            surfaces = groups[collection_name] = []
            for obj in self.candidates(graph, collection_name):
                if obj.type != "MESH":
                    continue
                uid = obj.session_uid
                members.add(uid)
                if uid not in cache:
                    if obj.name not in graph.view_layer.objects or _feedback(obj, rig, self.driven):
                        continue
                    evaluated = obj.evaluated_get(graph)
                    if not evaluated.is_evaluated:
                        continue
                    cache[uid] = _surface(evaluated, self.cache.get(uid), graph)
                surface = cache[uid]
                if surface:
                    surfaces.append(surface)
                    signature.append((collection_name, uid, surface.geometry, tuple(surface.offset),
                                      surface.scale, tuple(map(tuple, surface.rotation)) if surface.rotation else ()))
        self.cache, self.groups = cache, groups
        self.signature, self.members = tuple(signature), members

    def project(self, key, head, tip, previous, radius=None):
        name, default = self.settings[key]
        return project_link(self.groups.get(name, ()), head, tip, default if radius is None else radius, previous)


def radius_key(key):
    return key.replace("_influence_", "_radius_", 1)


def local_radius(bone, key):
    # Missing on pre-0.69.2 controls: use the stored chain preset until refresh.
    return bone.get(radius_key(key)) if isinstance(key, str) else None


def _contact(surface, head, axis, length, radius, epsilon):
    """Find a separating plane along the shaft, including very thin crossings."""
    origin = head - surface.offset
    if surface.rotation is not None:
        inverse = surface.rotation.transposed()
        origin = (inverse @ origin) / surface.scale
        axis = inverse @ axis
        length /= surface.scale
        radius /= surface.scale
        epsilon /= surface.scale
    if not surface.overlaps(origin, origin + axis * length, radius):
        return None
    tree = surface.tree
    hit, face, _, distance = tree.ray_cast(origin, axis, length)
    best = None
    if hit is not None and distance > epsilon:
        # A thin sheet can fall entirely between two distance probes.
        if face.dot(axis) > 0.:
            face = -face
        best = (radius + epsilon, face, distance)
    count = min(32, max(4, ceil(length / max(radius, length / 32.))))
    stride = length / count
    smallest = radius + .5 * stride
    near = None
    for i in range(count, 0, -1):
        s = length * i / count
        position = origin + axis * s
        nearest, normal, _, gap = tree.find_nearest(position)
        if nearest is None:
            continue
        delta = position - nearest
        if hit is None and gap < smallest:
            smallest = gap
            near = s, delta.dot(axis)
        # Before the first crossing the link is outside. Beyond it, use
        # signed distance only on the entry side of the solid.
        inside = hit is not None and s >= distance and delta.dot(normal) < 0.
        if inside and normal.dot(axis) > 0.:
            continue
        depth = radius + gap if inside else radius - gap
        if depth <= epsilon or (best and depth / s <= best[0] / best[2]):
            continue
        if gap > epsilon:
            normal = delta * ((-1. if inside else 1.) / gap)
        best = depth, normal, s
    # A curved surface can graze the link between samples. Refine the
    # closest approach until the separation vector is normal to the shaft.
    if near and (near[0] < length or near[1] > epsilon) and abs(near[1]) > epsilon:
        lo, hi = max(0., near[0] - stride), min(length, near[0] + stride)
        for _ in range(9):
            s = (lo + hi) * .5
            position = origin + axis * s
            nearest, normal, _, gap = tree.find_nearest(position)
            delta = position - nearest
            depth = radius - gap
            if depth > epsilon and (not best or depth / s > best[0] / best[2]):
                best = (depth, delta / gap if gap > epsilon else normal, s)
            slope = delta.dot(axis)
            if abs(slope) < epsilon:
                break
            if slope > 0.:
                hi = s
            else:
                lo = s
    if best and surface.rotation is not None:
        depth, normal, s = best
        return depth * surface.scale, surface.rotation @ normal, s * surface.scale
    return best


def project_link(surfaces, head, tip, radius, previous=None):
    """Rotate a fixed-length segment about its anchor. Never translate its root."""
    length = (tip - head).length
    if not surfaces or length < 1e-7:
        return tip, None
    epsilon = max(1e-7, length * 1e-6)
    radius = max(radius, 2. * epsilon)
    axis = (tip - head) / length
    last_normal = None
    for _ in range(10):
        correction = None
        for surface in surfaces:
            contact = _contact(surface, head, axis, length, radius, epsilon)
            if contact and (not correction or contact[0] / contact[2] > correction[0] / correction[2]):
                correction = contact
        if not correction:
            break
        depth, normal, distance = correction
        dot = axis.dot(normal)
        tangent = axis - normal * dot
        if tangent.length_squared < 1e-10:
            # At a head-on impact prefer the previous side to avoid flipping.
            if previous is not None:
                delta = previous - head
                tangent = delta - normal * delta.dot(normal)
            if tangent.length_squared < 1e-10:
                tangent = normal.orthogonal()
        wanted = min(1., max(-1., dot + (depth + epsilon) / distance))
        axis = normal * wanted + tangent.normalized() * (max(0., 1. - wanted * wanted) ** .5)
        axis.normalize()
        last_normal = normal
    return (head + axis * length, last_normal) if last_normal is not None else (tip, None)

