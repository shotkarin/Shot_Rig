# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Secondary motion along actual Tweak joints, independent of FK simulation."""

import json
from graphlib import CycleError, TopologicalSorter
from math import atan2, ceil, exp, pi
from typing import NamedTuple
from mathutils import Quaternion, Vector

from . import collisions, common, curve_contacts


CONFIG = "shot_rig_tweak_dynamics"
PREFIX = "shot_rig_tweak_influence_"
NAME = common.TWEAK_DYNAMICS_CONSTRAINT
TANGENT = common.TWEAK_TANGENT_CONSTRAINT
ROTATION_CHANNELS = ("to_min_x_rot", "to_min_y_rot", "to_min_z_rot", "influence")
POSITION_CHANNELS = ("to_min_x", "to_min_y", "to_min_z")


class ChainInputs(NamedTuple):
    basis: int
    weights: tuple
    local: tuple
    switches: tuple


def _write(con, channels, values):
    # Even assigning the current RNA value tags the entire armature for update.
    for channel, value in zip(channels, values):
        if getattr(con, channel) != value:
            setattr(con, channel, value)
    if con.influence != 1.:
        con.influence = 1.


def enabled(rule):
    return getattr(rule, "tweak_dynamics", False) and rule.tweak


def key(rule):
    return PREFIX + (rule.bone_uid or rule.bone_name)


def advance(points, previous, dt, stiffness, damping, gravity, influence, fields=None, response=0., uid=None,
            factors=None):
    """Integrate world tangents, then reconstruct a chain of exact input lengths.

    Response varies with arc length, not subdivision count. Angular springs
    can pass through a 180 degree turn without collapsing a segment to zero.
    """
    axes = [b - a for a, b in zip(points, points[1:])]
    total = max(sum(axis.length for axis in axes), 1e-7)
    travel = (points[0] - previous[0]) / total if previous else Vector()
    steps = max(1, ceil(dt * 120.))
    h = dt / steps
    result = [points[0]]
    particles = []
    moving = False
    distance = 0.
    for i, axis in enumerate(axes):
        length = axis.length
        distance += length
        fraction = distance / total
        rest = axis.normalized() if length > 1e-8 else Vector((0, 0, -1))
        frequency = (14. + 32. * stiffness) / (1. + 2.4 * fraction)
        # A downward bias larger than a vertical link would flip it by 180°
        # at a single joint. Project gravity onto its tangent plane instead.
        down = Vector((0., 0., -gravity * 90. / frequency**2))
        resistance = 0.
        if response and fields and fields.samples:
            speed = Vector()
            if previous:
                direction, angular = previous[1][i]
                speed = angular.cross(direction)
            bias, resistance = fields.response(uid, points[i] + axis * .5, response, speed)
            down += bias * (90. / frequency**2)
        goal = (rest + down - rest * rest.dot(down)).normalized()
        direction, velocity = previous[1][i] if previous else (goal, Vector())
        if previous:
            # Moving the anchor leaves the tip behind even with no rotation.
            offset = direction - travel * (1.6 * fraction)
            if offset.length > 1e-6:
                direction = offset.normalized()
            drag = exp(-((0.4 + 2.3 * damping) * frequency + resistance) * h)
            for _ in range(steps):
                cross = direction.cross(goal)
                sine = cross.length
                cosine = direction.dot(goal)
                if sine > 1e-7:
                    cross *= atan2(sine, cosine) / sine
                elif cosine < 0:
                    cross = direction.orthogonal().normalized() * pi
                velocity = (velocity + cross * (frequency**2 * h)) * drag
                angle = velocity.length * h
                if angle > 1e-9:
                    direction = (Quaternion(velocity, angle) @ direction).normalized()
            if (direction - goal).length < .0001 and velocity.length < .001:
                direction, velocity = goal, Vector()
            else:
                moving = True
        particles.append((direction, velocity))
        weight = influence * factors[i] if factors is not None else influence
        if weight < 1:
            rotation = rest.rotation_difference(direction)
            direction = Quaternion().slerp(rotation, weight) @ rest
        result.append(result[-1] + direction * length)
    return result, (points[0], particles), moving


def _paths(edges):
    """Split at forks. Never let two paths drive the same joint."""
    children, parents = {}, {}
    for a, b in edges:
        children.setdefault(a, []).append(b)
        parents.setdefault(b, []).append(a)
    for a, b in edges:
        if len(parents.get(a, ())) == 1 and len(children[a]) == 1:
            continue
        path = [a]
        while len(parents[b]) == 1 and b not in path:
            path.append(b)
            if len(children.get(b, ())) != 1:
                break
            b = children[b][0]
        if len(path) > 1:
            yield path


def configure(rig, rule_map):
    sources = {n: r for n, r in rule_map.items() if enabled(r)}
    if not sources and CONFIG not in rig:
        return False
    edges, presets, handles = {}, {}, set()
    driven_tips = set()
    for source, deform, start, end in curve_contacts.tweak_segments(rig, sources):
        rule = sources[source]
        if deform and rule.smooth_bb_angle and deform.bone.bbone_segments > 1:
            handles.update(h.name for h in (deform.bone.bbone_custom_handle_start,
                                            deform.bone.bbone_custom_handle_end) if h)
        if rule.switch_direction:
            start, end = end, start
        # A connector can end at another chain's moving tip. Preserve the
        # skinned chain (enumerated first) instead of solving the joint twice.
        if not deform and end.name in driven_tips:
            continue
        driven_tips.add(end.name)
        uid = key(rule)
        edges.setdefault(uid, []).append((start.name, end.name))
        presets[uid] = (rule.tweak_stiffness, rule.tweak_damping, rule.tweak_gravity, rule.tweak_fields)
    paths = [(uid, path, *presets[uid]) for uid, group in edges.items() for path in _paths(group)]
    # A branch or adjacent block may start on a point solved by a different
    # path. Use the corrected anchor even if the bones were reordered.
    owners = {n: i for i, row in enumerate(paths) for n in row[1][1:]}
    order = TopologicalSorter({i: [owners[row[1][0]]] if row[1][0] in owners else []
                               for i, row in enumerate(paths)})
    try:
        order.prepare()
    except CycleError:
        # A closed loop has no fixed base. Process only independent chains.
        pass
    indices = []
    while order.is_active():
        ready = order.get_ready()
        indices.extend(ready)
        order.done(*ready)
    paths = [paths[i] for i in indices]
    driven = {n for _, path, *_ in paths for n in path[1:]}
    changed = False
    for bone in rig.pose.bones:
        tangent = bone.constraints.get(TANGENT)
        if bone.name in handles and not tangent:
            tangent = bone.constraints.new("TRANSFORM")
            tangent.name = TANGENT
            tangent.target, tangent.subtarget = rig, common.ROOT_BONE_NAME
            tangent.owner_space = tangent.target_space = "POSE"
            tangent.map_from, tangent.map_to = "LOCATION", "ROTATION"
            tangent.mix_mode_rot = "REPLACE"
            tangent.to_euler_order = "XYZ"
            tangent.influence = 0.
            changed = True
        elif (bone.name not in handles and tangent and tangent.type == "TRANSFORM"
              and tangent.target == rig and tangent.subtarget == common.ROOT_BONE_NAME):
            bone.constraints.remove(tangent)
            changed = True
        con = bone.constraints.get(NAME)
        if con and (con.type != "TRANSFORM" or con.target != rig or con.subtarget != common.ROOT_BONE_NAME):
            continue
        if bone.name not in driven:
            if con:
                bone.constraints.remove(con)
                changed = True
            continue
        if not con:
            # Constant pose-space locations avoid double-transforming interior
            # points whose B-Bone guide already follows the dynamic endpoint.
            con = bone.constraints.new("TRANSFORM")
            con.name = NAME
            con.target, con.subtarget = rig, common.ROOT_BONE_NAME
            con.owner_space = con.target_space = "POSE"
            con.map_from = con.map_to = "LOCATION"
            con.mix_mode = "REPLACE"
            con.influence = 0.
            changed = True
        contact = bone.constraints.get(curve_contacts.NAME)
        if contact:
            stack = bone.constraints
            i, j = stack.find(NAME), stack.find(contact.name)
            if i > j:
                stack.move(i, j)
                changed = True
    keys = {row[0] for row in paths}
    for uid in tuple(rig.keys()):
        if uid.startswith(PREFIX) and uid not in keys:
            common.delete_id_property(rig, uid)
    raw = json.dumps(paths) if paths else None
    if rig.get(CONFIG) != raw:
        if paths:
            common.set_id_property(rig, CONFIG, raw, overridable=False)
        else:
            common.delete_id_property(rig, CONFIG)
        changed = True
    return changed


class Chains:
    def __init__(self, rig):
        self.paths = json.loads(rig[CONFIG])
        for path in self.paths:
            if len(path) == 5:
                path.append(0.)
        self.driven = {n for _, path, *_ in self.paths for n in path[1:]}
        # Use the actual solved direction, including Switch Direction and forks.
        self.tips = {(uid, a, b): b for uid, path, *_ in self.paths for a, b in zip(path, path[1:])}
        self.particles = {}
        self.last = {}
        self.sample = None
        self.resting = {}
        self.handles = {}
        for _, deform, start, end in curve_contacts.deform_segments(rig, None):
            for joint, handle in ((start, deform.bone.bbone_custom_handle_start),
                                  (end, deform.bone.bbone_custom_handle_end)):
                if handle and TANGENT in rig.pose.bones[handle.name].constraints:
                    self.handles.setdefault(joint.name, []).append(handle.name)
        # Watch input channels, never the positions written by the solver.
        self.controls = {n for _, path, *_ in self.paths for n in path}
        self.controls.update(n for names in self.handles.values() for n in names)
        pending = list(self.controls)
        while pending:
            bone = rig.pose.bones.get(pending.pop())
            if not bone:
                continue
            upstream = [bone.parent, bone.bone.bbone_custom_handle_start,
                        bone.bone.bbone_custom_handle_end]
            for con in bone.constraints:
                if getattr(con, "target", None) == rig and hasattr(con, "subtarget"):
                    upstream.append(rig.pose.bones.get(con.subtarget))
            for control in upstream:
                if control and control.name not in self.controls and not control.name.startswith("MCH-DYN-"):
                    self.controls.add(control.name)
                    pending.append(control.name)
        self.controls = tuple(sorted(self.controls))
        handles = {n for names in self.handles.values() for n in names}
        self.upstream = tuple(n for n in self.controls if n not in self.driven and n not in handles)

    def parents(self, pose):
        # Parents can be animated by external constraints without changing
        # matrix_basis. Do not sleep through their evaluated movement.
        return tuple(tuple(v for row in pose[n].matrix for v in row)
                     for n in self.upstream if n in pose)

    def basis(self, source):
        pose = source.pose.bones
        matrices = (pose[n].matrix_basis for n in self.controls if n in pose)
        return hash(tuple(tuple(v for row in m for v in row) for m in matrices))

    def inputs(self, source):
        pose = source.pose.bones
        return ChainInputs(
            self.basis(source),
            tuple(source.get(uid, 1.) for uid, *_ in self.paths),
            tuple((pose[n].get(uid, 1.), collisions.local_radius(pose[n], uid))
                  for uid, path, *_ in self.paths for n in path[1:] if n in pose),
            tuple((k, source[k]) for k in source.keys()
                  if k.startswith(("shot_rig_ik_fk_", "shot_rig_stretch_", "shot_rig_parent_"))))

    def constraints(self, rig):
        for n in self.driven:
            bone = rig.pose.bones.get(n)
            con = bone.constraints.get(NAME) if bone else None
            if con and con.type == "TRANSFORM" and con.target == rig:
                yield n, con

    def tangent_constraints(self, rig):
        for names in self.handles.values():
            for name in names:
                bone = rig.pose.bones.get(name)
                con = bone.constraints.get(TANGENT) if bone else None
                if con and con.type == "TRANSFORM" and con.target == rig:
                    yield name, con

    def release(self, rig):
        """Release only active overrides; leave manual transforms and offsets alone."""
        changed = False
        for bindings in (self.constraints(rig), self.tangent_constraints(rig)):
            for _, con in bindings:
                if con.influence:
                    con.influence = 0.
                    changed = True
        return changed

    def align_tangents(self, rotations, path, original, result, inverse, constraints):
        """Transport both handles by the joint swing, retaining roll and manual offsets."""
        def tangents(points):
            axes = [(inverse @ (b - a)).normalized() for a, b in zip(points, points[1:])]
            yield axes[0]
            for a, b in zip(axes, axes[1:]):
                yield (a + b).normalized()
            yield axes[-1]

        for joint, before, after in zip(path, tangents(original), tangents(result)):
            if joint not in self.handles or min(before.length, after.length) < 1e-6:
                continue
            swing = before.rotation_difference(after)
            for name in self.handles[joint]:
                con = constraints.get(name)
                if con:
                    rotation = swing @ rotations[name]
                    _write(con, ROTATION_CHANNELS, rotation.to_euler("XYZ"))

    def solve(self, graph, rig, dt, replay, contacts=None, fields=None, *, refresh=True, reuse=False):
        # A timer tick with identical inputs can advance the spring from the
        # last clean sample. Store math values only, never evaluated RNA.
        need_sample = not reuse or self.sample is None
        if need_sample:
            released = self.release(rig)
            if refresh or released:
                graph.update()
        source = rig.evaluated_get(graph)
        pose = source.pose.bones
        channels = dict(self.constraints(rig))
        tangents = dict(self.tangent_constraints(rig))
        if need_sample:
            world = source.matrix_world
            points_by_name = {n: world @ pose[n].head for _, path, *_ in self.paths for n in path if n in pose}
            rotations = {n: pose[n].matrix.to_quaternion() for n in tangents if n in pose}
            self.sample = (points_by_name, rotations, world.inverted_safe())
        points_by_name, rotations, inverse = self.sample
        particles, output, solved, resting = {}, {}, {}, {}
        moving = False
        for uid, path, stiffness, damping, gravity, response in self.paths:
            weight = common.clamp_factor(source.get(uid, 1.))
            if not weight or path[0] not in pose or not all(n in channels for n in path[1:]):
                continue
            points = [points_by_name[n] for n in path]
            if path[0] in solved:
                offset = solved[path[0]] - points[0]
                points = [p + offset for p in points]
            tag = path[1]
            if replay is not None and tag in replay:
                result, particles[tag] = replay[tag]
            else:
                factors = [common.clamp_factor(pose[n].get(uid, 1.)) for n in path[1:]]
                previous = self.particles.get(tag)
                token = None
                if not contacts and not fields:
                    token = (tuple(p[:] for p in points), weight, tuple(factors))
                if previous and token and self.resting.get(tag) == token:
                    result, particles[tag], active = self.last[tag], previous, False
                else:
                    result, particles[tag], active = advance(
                        points, previous, dt, stiffness, damping, gravity, weight, fields, response, uid,
                        factors)
                if not active and token:
                    resting[tag] = token
                if contacts and uid in contacts.settings:
                    # Preserve each link length; propagate a contact to the rest of the chain.
                    # Evaluate the curved B-Bone centreline separately after this shaft pass.
                    raw = result
                    result = [raw[0]]
                    previous = self.last.get(tag) if tag in self.particles else None
                    for i, (start, end) in enumerate(zip(raw, raw[1:]), 1):
                        head = result[-1]
                        tip = head + (end - start)
                        if factors[i - 1]:
                            tip, _ = contacts.project(uid, head, tip, previous[i] if previous else None,
                                                      collisions.local_radius(pose[path[i]], uid))
                        result.append(tip)
                moving |= active
            output[tag] = (result, particles[tag])
            if tangents:
                self.align_tangents(rotations, path, points, result, inverse.to_3x3(), tangents)
            for n, point in zip(path[1:], result[1:]):
                solved[n] = point
                con = channels[n]
                _write(con, POSITION_CHANNELS, inverse @ point)
        self.particles = particles
        self.resting = resting
        self.last = {tag: row[0] for tag, row in output.items()}
        return moving, output
