# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sample evaluated Blender effectors without creating dependency graph links."""

from dataclasses import dataclass
import json
from math import atan2, degrees

import bpy
import numpy as np
from mathutils import Vector, noise

from . import collisions


FILTERS = "shot_rig_field_filters"
TYPES = {"WIND", "FORCE", "VORTEX", "TURBULENCE", "MAGNET", "CHARGE", "LENNARDJ",
         "HARMONIC", "DRAG", "TEXTURE", "GUIDE", "FLUID_FLOW"}


def _guide(obj):
    if obj.type != "CURVE":
        return ()
    mesh = obj.to_mesh()
    try:
        points = [obj.matrix_world @ v.co for v in mesh.vertices]
        return tuple((points[a], points[b] - points[a]) for a, b in
                     (edge.vertices[:] for edge in mesh.edges) if points[a] != points[b])
    finally:
        obj.to_mesh_clear()


def _along_curve(segments, point, reach):
    best, result = float("inf"), Vector()
    for start, edge in segments:
        t = (point - start).dot(edge) / edge.length_squared
        offset = start + edge * min(1., max(0., t)) - point
        if offset.length_squared < best:
            best = offset.length_squared
            result = edge.normalized() + offset / max(.001, reach, offset.length)
    return result


def _texture(name, mode, coords, step):
    tex = bpy.data.textures.get(name)
    if not tex:
        return Vector()
    if mode == "RGB":
        return Vector(tex.evaluate(coords)[:3]) * 2. - Vector((1., 1., 1.))
    diff = []
    for i in range(3):
        delta = Vector()
        delta[i] = step
        diff.append((tex.evaluate(coords + delta) - tex.evaluate(coords - delta)) / (2. * step))
    if mode == "GRADIENT":
        return Vector(tuple(d[3] for d in diff))
    x, y, z = diff
    return Vector((y.z - z.y, z.x - x.z, x.y - y.x))


def _flow_grid(domain, density):
    mod = next((m for m in domain.modifiers if m.type == "FLUID" and m.fluid_type == "DOMAIN"), None)
    settings = mod.domain_settings if mod else None
    if not settings or settings.domain_type != "GAS" or settings.use_adaptive_domain:
        return None
    dims = tuple(settings.domain_resolution)
    count = dims[0] * dims[1] * dims[2]
    if not count:
        return None
    # Keep one evaluated grid per domain, never put it in playback history.
    grid = settings.velocity_grid
    if len(grid) != 3 * count:
        return None
    velocity = np.empty(3 * count, dtype=np.float32)
    grid.foreach_get(velocity)
    data = velocity.reshape(count, 3)
    if density:
        values = settings.density_grid
        if len(values) != count:
            return None
        data *= np.asarray(values, dtype=np.float32)[:, None]
    low, high = Vector(domain.bound_box[0]), Vector(domain.bound_box[6])
    world = domain.matrix_world
    return data, dims, low, high - low, world.inverted_safe(), world.to_quaternion()


def _flow(grid, point):
    if grid is None:
        return Vector()
    data, dims, low, span, inverse, rotation = grid
    pos = inverse @ point - low
    if any(not 0. <= p < s for p, s in zip(pos, span)):
        return Vector()
    x, y, z = (min(n - 1, int(n * p / s)) for p, n, s in zip(pos, dims, span))
    return rotation @ Vector(data[x + dims[0] * (y + dims[1] * z)])


def _falloff(distance, limits):
    minimum, maximum, power = limits
    if maximum is not None and distance > maximum:
        return 0.
    return (1. + max(0., distance - minimum)) ** -power


@dataclass(frozen=True)
class Field:
    kind: str
    origin: Vector
    axis: Vector
    strength: float
    shape: str
    region: str
    side: str
    limits: tuple
    radial: tuple
    size: float
    seed: int
    time: float
    global_coords: bool
    options: tuple

    @classmethod
    def read(cls, obj, seconds):
        f = obj.field
        axis = obj.matrix_world.to_3x3().col[2].normalized()
        strength = f.strength
        options = ()
        if f.type == "DRAG":
            strength = 1.
            options = (f.linear_drag, f.quadratic_drag)
        elif f.type == "HARMONIC":
            options = (f.rest_length, f.harmonic_damping)
        elif f.type == "LENNARDJ":
            options = (max(.001, obj.empty_display_size),)
        elif f.type == "GUIDE":
            options = (_guide(obj), f.guide_minimum)
        elif f.type == "TEXTURE":
            options = (f.texture.name if f.texture else "", f.texture_mode, max(.001, f.texture_nabla),
                       obj.matrix_world.inverted_safe() if f.use_object_coords else None)
        elif f.type == "FLUID_FLOW":
            options = (f.source_object.name if f.source_object else "", f.use_smoke_density)
        if f.noise:
            strength += f.noise * noise.noise(Vector((f.seed, seconds * 3., .37)))
        return cls(f.type, obj.matrix_world.translation.copy(), axis, strength, f.shape,
                   f.falloff_type, f.z_direction,
                   (f.distance_min if f.use_min_distance else 0.,
                    f.distance_max if f.use_max_distance else None, f.falloff_power),
                   (f.radial_min if f.use_radial_min else 0.,
                    f.radial_max if f.use_radial_max else None, f.radial_falloff),
                   f.size, f.seed, seconds if f.type in {"TURBULENCE", "FLUID_FLOW", "TEXTURE"} else 0.,
                   f.use_global_coords, options)

    def sample(self, point, speed, grids):
        delta = point - self.origin
        height = delta.dot(self.axis)
        if (self.side == "POSITIVE" and height < 0.) or (self.side == "NEGATIVE" and height > 0.):
            return Vector(), 0.
        radial = delta - self.axis * height
        if self.region == "SPHERE":
            weight = _falloff(delta.length, self.limits)
        else:
            radius = radial.length
            if self.region == "CONE":
                radius = degrees(atan2(radius, abs(height)))
            weight = _falloff(abs(height), self.limits) * _falloff(radius, self.radial)
        if not weight:
            return Vector(), 0.
        resistance = 0.
        if self.kind == "WIND":
            direction = self.axis
        elif self.kind == "VORTEX":
            direction = self.axis.cross(radial).normalized()
        elif self.kind in {"FORCE", "CHARGE"}:
            if self.shape == "LINE":
                delta = radial
            elif self.shape == "PLANE":
                delta = self.axis * height
            direction = delta.normalized()
            if self.kind == "CHARGE":
                # The chain is a unit positive test charge, not another emitter.
                direction /= max(.1, delta.length_squared)
        elif self.kind == "MAGNET":
            direction = speed.cross(self.axis) * .1
        elif self.kind == "DRAG":
            linear, quadratic = self.options
            return Vector(), weight * max(0., linear + quadratic * speed.length)
        elif self.kind == "HARMONIC":
            rest, damping = self.options
            direction = delta.normalized() * (rest - delta.length)
            resistance = weight * damping
        elif self.kind == "LENNARDJ":
            # Use display radius for the equilibrium distance; cap the repulsive core.
            ratio = min(2., self.options[0] / max(.001, delta.length))
            direction = delta.normalized() * min(8., (ratio**13 - ratio**7))
        elif self.kind == "GUIDE":
            direction = _along_curve(self.options[0], point, self.options[1])
        elif self.kind == "TEXTURE":
            name, mode, step, inverse = self.options
            direction = _texture(name, mode, inverse @ point if inverse else point, step)
        elif self.kind == "FLUID_FLOW":
            direction = _flow(grids.get(self.options), point)
        else:
            # Continuous in time, no random state or wall clock during playback/bake.
            coords = (point if self.global_coords else delta) / (self.size or 1.)
            coords += Vector((self.seed * .71, self.time, .31))
            direction = Vector((noise.noise(coords), noise.noise(coords + Vector((23., 7., 1.))),
                                noise.noise(coords + Vector((5., 43., 3.)))))
        return direction * (weight * self.strength), resistance


class FieldWorld:
    """Keep only names and numeric snapshots. Index once, then track object updates."""

    def __init__(self, rig, links, joints, keys):
        self.driven = collisions._downstream(rig, links, joints)
        self.names = {}
        self.layer = None
        self.samples = ()
        filters = json.loads(rig.get(FILTERS, "{}"))
        self.filters = {key: filters.get(key, "") for key in keys}
        self.unrestricted = "" in self.filters.values()
        self.groups = {}
        self.grids = {}
        self.signature = ()

    def track(self, obj):
        if obj.field and obj.field.type in TYPES:
            self.names[obj.session_uid] = obj.name
            return True
        return self.names.pop(obj.session_uid, None) is not None

    def update(self, graph, rig, seconds):
        layer = graph.view_layer
        if self.layer != layer.as_pointer():
            self.layer = layer.as_pointer()
            self.names.clear()
            for obj in layer.objects:
                self.track(obj)
        fields = []
        groups = {}
        for name in sorted(set(self.filters.values()) - {""}):
            group = bpy.data.collections.get(name)
            groups[name] = {o.session_uid for o in group.all_objects} if group else set()
        self.grids.clear()
        members = []
        for uid, name in self.names.items():
            if not self.unrestricted and not any(uid in group for group in groups.values()):
                continue
            obj = layer.objects.get(name)
            if not obj or obj.session_uid != uid or obj == rig:
                continue
            if collisions._feedback(obj, rig, self.driven):
                continue
            source = obj.evaluated_get(graph)
            f = source.field
            if (source.is_evaluated and f and f.type in TYPES and f.apply_to_location
                    and (f.strength or f.noise or f.type == "DRAG")):
                field = Field.read(source, seconds)
                if f.type == "FLUID_FLOW" and field.options not in self.grids:
                    domain = layer.objects.get(field.options[0])
                    if domain and not collisions._feedback(domain, rig, self.driven):
                        self.grids[field.options] = _flow_grid(domain.evaluated_get(graph), field.options[1])
                fields.append(field)
                members.append(uid)
        self.samples = tuple(fields)
        self.groups = {name: tuple(f for uid, f in zip(members, fields) if uid in ids)
                       for name, ids in groups.items()}
        self.signature = self.samples, tuple(self.groups.items())

    def response(self, key, point, weight, speed):
        # Strength 10 at full response is one unit of the solver's relative gravity.
        bias, resistance = Vector(), 0.
        for field in self.groups.get(self.filters.get(key), self.samples):
            force, damping = field.sample(point, speed, self.grids)
            bias += force
            resistance += damping
        return bias * (.1 * weight), resistance * weight
