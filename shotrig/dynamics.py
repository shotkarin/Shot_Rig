# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Realtime FK and Tweak simulation. Never modify animated input channels."""

from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
from math import ceil, exp, pi
from time import perf_counter

import bpy
from bpy.app.handlers import persistent
from mathutils import Quaternion, Vector

from . import collisions, common, curve_contacts, force_fields, localization, mechanics, rules, tweak_dynamics, visibility
from .common import bl_info


CONFIG = "shot_rig_fk_dynamics"
BAKED = "shot_rig_dynamics_baked"
FK_BAKED = "shot_rig_fk_baked"
TWEAK_BAKED = "shot_rig_tweak_baked"
INFLUENCE_PREFIX = "shot_rig_fk_influence_"
INFLUENCE_PREFIXES = (INFLUENCE_PREFIX, tweak_dynamics.PREFIX)
_states = {}
_snapping_fk = {}
_rig_names = {}
_indexed = False
_busy = False


@dataclass
class FrameSample:
    inputs: tuple
    particles: dict
    contacts: dict
    tweaks: dict | None
    helpers: tuple | None


@dataclass
class Motion:
    links: list
    contacts: collisions.CollisionWorld | None = None
    curves: curve_contacts.CurveContacts | None = None
    tweaks: tweak_dynamics.Chains | None = None
    fields: force_fields.FieldWorld | None = None
    frame: float | None = None
    action: int = 0
    inputs: tuple = ()
    particles: dict = field(default_factory=dict)
    history: OrderedDict = field(default_factory=OrderedDict)
    ticking: bool = False
    clock: float = 0.
    resting: bool = False
    prepared: bool = False
    manual_basis: int | None = None
    rest_pose: tuple = ()


def influence_key(rule):
    # Match the block even when the animator renames the UI row.
    return INFLUENCE_PREFIX + (rule.bone_uid or rule.bone_name)


def is_baked(rig, system=None):
    action = rig.animation_data.action if rig.animation_data else None
    if not action or action.get(BAKED):  # legacy combined bake
        return bool(action)
    if system == "FK":
        return bool(action.get(FK_BAKED))
    if system == "TWEAK":
        return bool(action.get(TWEAK_BAKED))
    return bool(CONFIG in rig and (rig[CONFIG] == "[]" or action.get(FK_BAKED))
                and (tweak_dynamics.CONFIG not in rig or action.get(TWEAK_BAKED)))


def _bindings(rig, links=None):
    if links is None:
        links = json.loads(rig.get(CONFIG, "[]"))
    for name, _, _, key, *_ in links:
        if isinstance(key, str):
            yield name, key
    for key, path, *_ in json.loads(rig.get(tweak_dynamics.CONFIG, "[]")):
        for name in path[1:]:
            yield name, key


def live_bone_factors(rig):
    """Key only the controls of systems that are still live."""
    if CONFIG not in rig:
        return
    baked = tuple(prefix for prefix, system in ((INFLUENCE_PREFIX, "FK"), (tweak_dynamics.PREFIX, "TWEAK"))
                  if is_baked(rig, system))
    for name, key in _bindings(rig):
        if key.startswith(baked):
            continue
        bone = rig.pose.bones.get(name)
        if bone:
            for prop in (key, collisions.radius_key(key)):
                if prop in bone:
                    yield bone, prop


def snapshot_overrides(rig, blocks):
    """Capture values before Generate replaces pose bones. Never retain RNA pointers."""
    saved = {}
    if not rig or CONFIG not in rig:
        return saved
    keep = {key for rule in blocks if not rule.is_collection_block and rules.keeps_rig_override(rule, "constraints")
            for key in (influence_key(rule), tweak_dynamics.key(rule))}
    if not keep:
        return saved
    for name, key in _bindings(rig):
        if key not in keep:
            continue
        if key in rig:
            saved[None, key] = rig[key]
        bone = rig.pose.bones.get(name)
        if not bone:
            continue
        if key in bone:
            saved[name, key] = bone[key]
        radius = collisions.radius_key(key)
        # An untouched radius should follow a changed META preset even with Keep.
        if radius in bone and bone[radius] != bone.id_properties_ui(radius).as_dict().get("default"):
            saved[name, radius] = bone[radius]
    return saved


def _install_factor(owner, key, initial, value, description):
    if common.set_factor_id_property(owner, key, value):
        owner.id_properties_ui(key).update(default=float(initial), description=description)


def _configure_controls(rig, links, old, defaults, surfaces, saved):
    current = set(_bindings(rig, links))
    for name, key in old - current:
        bone = rig.pose.bones.get(name)
        if bone:
            for prop in (key, collisions.radius_key(key)):
                if prop in bone:
                    common.delete_id_property(bone, prop)
    for key in {key for _, key in current}:
        initial = defaults.get(key, 1.)
        _install_factor(rig, key, initial, saved.get((None, key), initial),
                        "Blend between the FK pose and the simulated motion" if key in defaults else
                        "Blend between the original and simulated Tweak positions")
    for name, key in current:
        bone = rig.pose.bones[name]
        fk = key in defaults
        _install_factor(bone, key, 1., saved.get((name, key), 1.),
                        "Multiply the chain's FK Dynamics influence for this bone only" if fk else
                        "Multiply the chain's Tweak Dynamics influence for this link only")
        radius = collisions.radius_key(key)
        if key not in surfaces:
            if radius in bone:
                common.delete_id_property(bone, radius)
            continue
        base = float(surfaces[key][1])
        if common.set_id_property(bone, radius, float(saved.get((name, radius), base))):
            bone.id_properties_ui(radius).update(
                default=base, min=0., soft_max=max(.1, base * 2), precision=4, subtype="DISTANCE",
                description="Distance to keep between the FK link and the mesh surface in world units" if fk else
                "Distance to keep between the Tweak chain and the mesh surface in world units")


def configure(rig, rule_map, *, refresh=False, saved=None):
    links = []
    defaults = {}
    old = set(_bindings(rig)) if refresh else set()
    if saved is None:
        saved = snapshot_overrides(rig, set(rule_map.values())) if refresh else {}
    surfaces = {}
    filters = {}
    for helper in rig.data.bones:
        name = helper.get("shot_rig_dynamic_input")
        if not name:
            continue
        bone = rig.data.bones.get(name)
        rule = rule_map.get(helper.get(visibility.MECHANISM_COLLECTION_SOURCE_KEY))
        if bone and rule and rule.fk and rule.damped_track:
            key = influence_key(rule)
            if key not in defaults:
                if rule.dynamics_fields and rule.dynamics_field_collection:
                    filters[key] = rule.dynamics_field_collection
                # Legacy META blocks store a Damped Track weight, not a RIG override.
                defaults[key] = 1.
                if rule.dynamics_collision:
                    surfaces[key] = (rule.dynamics_collection, rule.dynamics_radius)
            links.append((name, helper.name, bone.parent.name if bone.parent else "",
                          key, rule.dynamics_stiffness,
                          rule.dynamics_damping, rule.dynamics_gravity, rule.dynamics_fields))
    if not refresh:
        for key in tuple(rig.keys()):
            if key.startswith(INFLUENCE_PREFIX) and key not in defaults:
                common.delete_id_property(rig, key)
    tweak_surfaces = {}
    for source, rule in rule_map.items():
        if tweak_dynamics.enabled(rule) and rule.tweak_fields and rule.tweak_field_collection:
            filters[tweak_dynamics.key(rule)] = rule.tweak_field_collection
        if tweak_dynamics.enabled(rule) and rule.tweak_collision:
            uid = tweak_dynamics.key(rule)
            surfaces[uid] = (rule.tweak_collection, rule.tweak_radius)
            tweak_surfaces[source] = uid
    collision_data = json.dumps(surfaces, sort_keys=True) if surfaces else None
    changed = collision_data != rig.get(collisions.SETTINGS)
    field_data = json.dumps(filters, sort_keys=True) if filters else None
    if field_data != rig.get(force_fields.FILTERS):
        if filters:
            common.set_id_property(rig, force_fields.FILTERS, field_data, overridable=False)
        else:
            common.delete_id_property(rig, force_fields.FILTERS)
        changed = True
    if changed:
        if surfaces:
            common.set_id_property(rig, collisions.SETTINGS, collision_data, overridable=False)
        else:
            common.delete_id_property(rig, collisions.SETTINGS)
    if surfaces or curve_contacts.BINDINGS in rig:
        changed |= curve_contacts.configure(rig, links, surfaces, rule_map, tweak_surfaces)
    changed |= tweak_dynamics.configure(rig, rule_map)
    _configure_controls(rig, links, old, defaults, surfaces, saved)
    if links or tweak_dynamics.CONFIG in rig:
        if rig.animation_data:
            # Re-evaluate existing keyed overrides on this frame after
            # replacing the pose channels or resetting manual values.
            rig.update_tag(refresh={'TIME'})
        _rig_names[rig.session_uid] = rig.name
        links.sort(key=lambda link: len(rig.data.bones[link[0]].parent_recursive))
        raw = json.dumps(links)
        if refresh and not changed and raw == rig.get(CONFIG):
            return
        common.set_id_property(rig, CONFIG, raw, overridable=False)
    else:
        _rig_names.pop(rig.session_uid, None)
        common.delete_id_property(rig, CONFIG)
    restart(rig)


def _spring(head, axis, previous, stiffness, damping, gravity, dt, bias=None, resistance=0.):
    """Integrate a tip with a fixed radius; remove radial velocity after projection."""
    length = axis.length
    frequency = 4. + 26. * stiffness
    # Gravity is relative to bone length so object size does not change the preset.
    acceleration = Vector((0., 0., -gravity * 180. * length))
    if bias is not None:
        # An axial force cannot stretch or reverse a fixed-length link.
        tangent = axis / length
        acceleration += (bias - tangent * bias.dot(tangent)) * (180. * length)
    goal = axis + acceleration / (frequency * frequency)
    if previous is None:
        direction = goal.normalized() if goal.length > 1e-8 else axis.normalized()
        return head + direction * length, Vector(), False
    point, velocity = previous
    equilibrium = head + goal.normalized() * length
    # A resting link can have moving siblings. Test after applying gravity,
    # the parent's displacement and any field forces, never just the frame.
    if not velocity.length_squared and point[:] == equilibrium[:]:
        return point, velocity, False
    steps = max(1, ceil(dt * 120.))
    h = dt / steps
    drag = exp(-(1. + 2.8 * damping * frequency + resistance) * h)
    for _ in range(steps):
        velocity = (velocity + (head + goal - point) * (frequency * frequency * h)) * drag
        radial = point + velocity * h - head
        unit = radial.normalized() if radial.length > 1e-8 else axis.normalized()
        point = head + unit * length
        velocity = velocity - unit * velocity.dot(unit)
    if (point - equilibrium).length < length * .0001 and velocity.length < length * .001:
        return equilibrium, Vector(), False
    return point, velocity, True


def _write_helper(target, translation, rotation):
    changed = False
    if (target.location - translation).length_squared > 1e-16:
        target.location = translation
        changed = True
    if target.rotation_quaternion.dot(rotation) < 0:
        rotation.negate()
    if target.rotation_quaternion != rotation:
        target.rotation_quaternion = rotation
        changed = True
    return changed


@contextmanager
def match_fk_pose(rig, sources):
    """Treat the matched FK controls as a new starting pose, not an impulse."""
    if not sources or CONFIG not in rig or is_baked(rig, "FK"):
        yield
        return
    names = {common.existing_control_bone_name(rig, common.FK_PREFIX, source) for source in sources}
    uid = rig.session_uid
    state = _states.get(uid)
    links = state.links if state and _live(rig, uid, state) else json.loads(rig[CONFIG])
    if not any(link[0] in names for link in links):
        yield
        return
    previous = _snapping_fk.get(uid)
    _snapping_fk[uid] = names
    try:
        # A repeat snap can leave every FK input unchanged while a spring
        # still has velocity. Don't reuse that frame's cached offsets.
        if state:
            state.inputs = ()
            state.history.clear()
        rig.update_tag(refresh={"OBJECT", "DATA"})
        yield
    finally:
        if previous is None:
            _snapping_fk.pop(uid, None)
        else:
            _snapping_fk[uid] = previous


def _solve(rig, state, inputs, world, dt, replay=None):
    inverse = world.inverted_safe()
    shifted = {}
    particles = {}
    resolved = {}
    moving = False
    changed = False
    matching = _snapping_fk.get(rig.session_uid, ())
    for link, (start, end, influence, radius) in zip(state.links, inputs):
        name, helper, parent, key, stiffness, damping, gravity, response = link
        offset = shifted.get(parent, Vector())
        head = start + offset
        axis = end - start
        rotation = Quaternion()
        tip = head + axis
        if name in matching:
            # The operator updates the graph between individual bones. Keep
            # helpers neutral until followers have been fitted as well.
            offset = Vector()
            tip = end
            particles[name] = (end.copy(), Vector())
        elif replay is not None and name in replay:
            # A contact is a final, already blended orientation. Reusing the
            # projected point as spring input here would apply Influence twice.
            rotation, tip = replay[name]
            rotation = rotation.copy()
            particles[name] = state.particles[name]
            resolved[name] = replay[name]
        elif influence and axis.length > 1e-7:
            previous = state.particles.get(name)
            bias, resistance = None, 0.
            if response and state.fields.samples:
                speed = previous[1] / axis.length if previous else Vector()
                bias, resistance = state.fields.response(key, head + axis * .5, response, speed)
            point, velocity, active = _spring(head, axis, previous, stiffness, damping, gravity, dt,
                                              bias, resistance)
            # Work in armature space for the additive pose constraint.
            rest = inverse @ axis
            swing = rest.rotation_difference(inverse @ (point - head))
            rotation = rotation.slerp(swing, influence)
            tip = head + world @ (rotation @ rest)
            if state.contacts and key in state.contacts.settings:
                # Resolve the pose the user actually sees, after Influence.
                # Keep the contact out of the FK inputs and of the mesh graph.
                old = previous[0] if previous else None
                tip, normal = state.contacts.project(key, head, tip, old, radius)
                if normal is not None:
                    rotation = rest.rotation_difference(inverse @ (tip - head))
                    # The spring stores an unblended tip. Feeding the visible
                    # tip back here would pull it off a resting surface every
                    # other frame when Influence is below one. A contact beyond
                    # the available angular range only constrains the output.
                    angle = rotation.angle / influence
                    if angle < pi:
                        unblended = Quaternion(rotation.axis, angle)
                        point = head + world @ (unblended @ rest)
                    velocity -= normal * min(0., velocity.dot(normal))
                    velocity *= .8
                    if old is not None and (point - old).length <= axis.length * .0001:
                        velocity.zero()
                        active = False
                resolved[name] = (rotation, tip)
            particles[name] = (point, velocity)
            moving |= active
        shifted[name] = tip - end
        target = rig.pose.bones[helper]
        translation = inverse @ offset
        changed |= _write_helper(target, translation, rotation)
    state.particles = particles
    return moving, resolved, changed


def _enabled():
    return not (_busy or common.IS_UNDOING_SHOT_RIG or mechanics.generation_running())


def _motion_input(source, world, bone, key):
    # 0.60.0 saved a number instead of a key. Continue playing those files
    # unchanged until Regenerate installs the animated properties.
    influence = (common.clamp_factor(source.get(key, 1.)) * common.clamp_factor(bone.get(key, 1.))
                 if isinstance(key, str) else key)
    return world @ bone.head, world @ bone.tail, influence, collisions.local_radius(bone, key)


def _evaluate(scene, graph, rig, *, tick=False, timeline=False):
    global _busy
    if not _enabled() or rig.mode == "EDIT" or rig.data.pose_position != "POSE" or not common.id_data_is_editable(rig):
        _states.pop(rig.session_uid, None)
        return
    action = rig.animation_data.action if rig.animation_data else None
    uid = rig.session_uid
    if CONFIG not in rig or is_baked(rig):
        _states.pop(uid, None)
        return
    frame = scene.frame_current_final
    state = _states.get(uid)
    action_id = action.session_uid if action else 0
    if state is None or state.action != action_id:
        state = Motion([] if is_baked(rig, "FK") else json.loads(rig[CONFIG]), action=action_id)
        for link in state.links:
            if len(link) == 7:  # pre-0.68 rigs did not respond to fields
                link.append(0.)
        if tweak_dynamics.CONFIG in rig and not is_baked(rig, "TWEAK"):
            state.tweaks = tweak_dynamics.Chains(rig)
        if not state.links and not state.tweaks:
            return
        field_keys = {link[3] for link in state.links if link[-1]}
        if state.tweaks:
            field_keys.update(path[0] for path in state.tweaks.paths if path[-1])
        if field_keys:
            state.fields = force_fields.FieldWorld(rig, state.links, state.tweaks.driven if state.tweaks else (),
                                                   field_keys)
        if collisions.SETTINGS in rig:
            state.contacts = collisions.CollisionWorld(
                rig, state.links, json.loads(rig[collisions.SETTINGS]),
                state.tweaks.driven if state.tweaks else ())
            if curve_contacts.BINDINGS in rig:
                state.curves = curve_contacts.CurveContacts(rig, fk=bool(state.links), tweak=bool(state.tweaks))
        _states[uid] = state
    source = rig.evaluated_get(graph)
    world = source.matrix_world
    pose = source.pose.bones
    if not pose or any(link[0] not in pose or link[1] not in pose for link in state.links):
        state.ticking = False
        return
    inputs = tuple(_motion_input(source, world, pose[link[0]], link[3])
                   for link in state.links)
    if state.contacts and not tick:
        state.contacts.update(graph, rig)
    signature = (inputs, tuple(v for row in world for v in row))
    if state.contacts:
        signature += (state.contacts.signature,)
    if state.fields:
        if not tick:
            state.fields.update(graph, rig, frame * scene.render.fps_base / scene.render.fps)
        signature += (state.fields.signature,)
    if state.curves:
        weights = state.curves.fk_weights(pose)
        signature += (state.curves.inputs(pose), tuple(weights.items()))
    if state.tweaks:
        tweak_inputs = state.tweaks.inputs(source)
        signature += (tweak_inputs,)
    elapsed = frame - state.frame if state.frame is not None else 0.
    prepared, state.prepared = state.prepared, False
    simple = not state.contacts and not state.fields
    if simple and state.tweaks and not state.links:
        state.manual_basis = state.tweaks.basis(rig)
    now = perf_counter()
    fps = scene.render.fps / scene.render.fps_base
    replay = tweak_replay = None
    if (simple and state.resting and not prepared and 0 < elapsed <= 4
            and state.inputs == signature and state.frame in state.history
            and (not state.tweaks or state.tweaks.parents(pose) == state.rest_pose)):
        # Keep reverse scrubbing deterministic, without tagging the rig again.
        state.history[frame] = state.history[state.frame]
        state.frame, state.clock = frame, now
        _trim_history(state)
        return
    if elapsed:
        state.ticking = False
        if elapsed < 0 or elapsed > 4:
            # Backward playback can reuse a matching previously visited pose.
            # Never integrate a spring backward or jump across unrelated frames.
            saved = state.history.get(frame)
            if saved and saved.inputs == signature:
                state.particles, replay, tweak_replay = saved.particles, saved.contacts, saved.tweaks
            else:
                state.particles = {}
                if state.tweaks:
                    state.tweaks.particles = {}
            elapsed = 0.
        dt = elapsed / fps
    elif state.inputs == signature and not prepared:
        if not tick or not state.ticking:
            return
        dt = min(now - state.clock, .05)
    else:
        if state.inputs:
            state.history.clear()
        dt = min(max(now - state.clock, 1 / 120.), .05) if state.inputs else 0.
    _busy = True
    try:
        moving, resolved, fk_changed = False, {}, False
        if state.links:
            moving, resolved, fk_changed = _solve(rig, state, inputs, world.to_3x3(), min(dt, .2), replay)
        if state.curves:
            state.curves.clear(rig)
        tweak_result = None
        if state.tweaks and not any(tweak_inputs.weights):
            state.tweaks.release(rig)
            state.tweaks.particles = {}
            state.tweaks.last = {}
            tweak_result = {}
        elif state.tweaks:
            swinging, tweak_result = state.tweaks.solve(
                graph, rig, min(dt, .2), tweak_replay, state.contacts, state.fields,
                refresh=bool(fk_changed or state.curves),
                reuse=tick and simple and not state.links and state.inputs == signature and not prepared)
            moving |= swinging
        if state.curves:
            state.curves.solve(graph, rig, state.contacts, state.links, inputs, weights, state.tweaks)
        state.resting = (not moving and replay is None and tweak_replay is None
                         and (not state.inputs or state.inputs == signature))
        if state.resting and simple and state.tweaks:
            state.rest_pose = state.tweaks.parents(rig.evaluated_get(graph).pose.bones)
        state.inputs, state.frame, state.clock = signature, frame, now
        helpers = None
        if simple and not state.tweaks:
            targets = (rig.pose.bones[link[1]] for link in state.links)
            helpers = tuple((b.location.copy(), b.rotation_quaternion.copy()) for b in targets)
        state.history[frame] = FrameSample(signature, state.particles, resolved, tweak_result, helpers)
        _trim_history(state)
        state.ticking = moving and not timeline and not bpy.app.background
        if state.ticking and not bpy.app.timers.is_registered(shot_rig_dynamics_tick):
            bpy.app.timers.register(shot_rig_dynamics_tick, first_interval=1 / 60.)
    finally:
        _busy = False


def _trim_history(state):
    count = len(state.links) + (len(state.tweaks.driven) if state.tweaks else 0)
    if len(state.history) > min(300, 12000 // max(count, 1)):
        state.history.popitem(last=False)


def initialize(context, rig):
    if rig and CONFIG in rig:
        _evaluate(context.scene, context.evaluated_depsgraph_get(), rig, timeline=True)


def restart(rig):
    """Sequential bakes start from equilibrium, not the last interactive preview."""
    _states.pop(rig.session_uid, None)


def _rigs(graph):
    # Never walk large scenes every frame or retain RNA pointers across Undo.
    global _indexed
    if not _indexed:
        _rig_names.update((obj.session_uid, obj.name) for obj in bpy.data.objects
                          if obj.type == "ARMATURE" and CONFIG in obj)
        _indexed = True
    objects = graph.view_layer.objects
    for uid, name in tuple(_rig_names.items()):
        rig = objects.get(name)
        if rig and rig.session_uid == uid and CONFIG in rig:
            yield rig
        elif name not in bpy.data.objects:
            _states.pop(uid, None)
            _rig_names.pop(uid, None)


@persistent
def shot_rig_dynamics_prepare(scene, _graph=None):
    """Use Blender's upcoming animation pass instead of forcing an extra one."""
    if not _states or not _enabled():
        return
    layer = bpy.context.view_layer
    if not layer or bpy.context.scene != scene:
        return
    for uid, state in tuple(_states.items()):
        if state.contacts or state.fields or state.frame == scene.frame_current_final:
            continue
        # A rig excluded from this view layer won't receive the post pass.
        rig = layer.objects.get(_rig_names.get(uid, ""))
        if not _live(rig, uid, state):
            continue
        if state.tweaks and not state.links:
            if not state.resting:
                state.prepared = state.tweaks.release(rig)
        elif not state.tweaks:
            # Warm-start a repeated frame. This is only a prediction: the
            # post handler always solves again against the actual FK inputs.
            saved = state.history.get(scene.frame_current_final)
            if saved and saved.helpers and not state.resting:
                for link, (location, rotation) in zip(state.links, saved.helpers):
                    target = rig.pose.bones.get(link[1])
                    if target:
                        _write_helper(target, location, rotation.copy())


def _live(rig, uid, state):
    if (not rig or rig.session_uid != uid or CONFIG not in rig or rig.mode == "EDIT"
            or rig.data.pose_position != "POSE" or not common.id_data_is_editable(rig)):
        return False
    action = rig.animation_data.action if rig.animation_data else None
    return (action.session_uid if action else 0) == state.action and not is_baked(rig)


@persistent
def shot_rig_dynamics_pose_prepare(scene, _graph=None):
    if not _states or not _enabled() or bpy.context.scene != scene or bpy.context.mode != "POSE":
        return
    rig = bpy.context.active_object
    state = _states.get(rig.session_uid) if rig else None
    if (state and state.manual_basis is not None and not state.prepared
            and state.frame == scene.frame_current_final and _live(rig, rig.session_uid, state)
            and state.tweaks.basis(rig) != state.manual_basis):
        state.prepared = state.tweaks.release(rig)


@persistent
def shot_rig_dynamics_frame(scene, graph):
    if not _enabled():
        return
    for rig in _rigs(graph):
        _evaluate(scene, graph, rig, timeline=True)


@persistent
def shot_rig_dynamics_update(scene, graph):
    if not _enabled() or not (graph.id_type_updated("OBJECT") or graph.id_type_updated("COLLECTION")):
        return
    pending = {}
    meshes = set()
    worlds = [(uid, state.fields) for uid, state in _states.items() if state.fields]
    automatic = any(s.contacts and s.contacts.automatic for s in _states.values())
    new_collider = False
    changed = set()
    for change in graph.updates:
        rig = change.id.original
        if not isinstance(rig, bpy.types.Object):
            continue
        for uid, fields in worlds:
            if fields.track(rig):
                changed.add(uid)
        if rig.type == "MESH":
            meshes.add(rig.session_uid)
            if automatic and not new_collider:
                new_collider = collisions.CollisionWorld.enabled(rig)
        elif rig.type == "ARMATURE" and CONFIG in rig:
            _rig_names[rig.session_uid] = rig.name
            pending[rig.session_uid] = rig
    # Moving only the collider must wake a resting chain on a paused frame.
    collections_changed = graph.id_type_updated("COLLECTION")
    if collections_changed:
        for uid, fields in worlds:
            fields.layer = None
            changed.add(uid)
    if meshes or collections_changed or changed:
        for rig in _rigs(graph):
            if rig.session_uid in changed:
                pending[rig.session_uid] = rig
            if collisions.SETTINGS not in rig:
                continue
            state = _states.get(rig.session_uid)
            if not state or collections_changed or (state.contacts and (
                    meshes & state.contacts.members or (new_collider and state.contacts.automatic))):
                pending[rig.session_uid] = rig
    for uid, rig in pending.items():
        state = _states.get(uid)
        if not state or state.frame == scene.frame_current_final:
            _evaluate(scene, graph, rig)


def shot_rig_dynamics_tick():
    if not _enabled():
        return .05
    ctx = bpy.context
    if ctx.screen and ctx.screen.is_animation_playing:
        return None
    graph = ctx.evaluated_depsgraph_get()
    running = False
    for rig in _rigs(graph):
        state = _states.get(rig.session_uid)
        if state and state.ticking:
            _evaluate(ctx.scene, graph, rig, tick=True)
            running |= rig.session_uid in _states and state.ticking
    return 1 / 60. if running else None


@persistent
def shot_rig_dynamics_reset(_):
    global _indexed
    _indexed = False
    _rig_names.clear()
    _states.clear()


def callbacks():
    handlers = bpy.app.handlers
    return ((handlers.frame_change_pre, shot_rig_dynamics_prepare),
            (handlers.depsgraph_update_pre, shot_rig_dynamics_pose_prepare),
            (handlers.frame_change_post, shot_rig_dynamics_frame),
            (handlers.depsgraph_update_post, shot_rig_dynamics_update),
            (handlers.load_post, shot_rig_dynamics_reset),
            (handlers.undo_pre, shot_rig_dynamics_reset),
            (handlers.redo_pre, shot_rig_dynamics_reset))


def register():
    for events, callback in callbacks():
        if callback not in events:
            events.append(callback)


def unregister():
    for events, callback in callbacks():
        if callback in events:
            events.remove(callback)
    if bpy.app.timers.is_registered(shot_rig_dynamics_tick):
        bpy.app.timers.unregister(shot_rig_dynamics_tick)
    shot_rig_dynamics_reset(None)


def bake(context, rig, start, end, system=None):
    """Write the additive transforms into a copy of the active Action."""
    if start > end:
        raise ValueError("Bake frame range is invalid.")
    fk = system != "TWEAK" and not is_baked(rig, "FK") and rig[CONFIG] != "[]"
    tweak = system != "FK" and not is_baked(rig, "TWEAK") and tweak_dynamics.CONFIG in rig
    controls = [rig.pose.bones.get(link[1]) for link in json.loads(rig[CONFIG])] if fk else []
    if (not controls and not tweak) or not all(controls):
        raise ValueError("The dynamic controls have changed. Run Generate RIG.")
    scene = context.scene
    current = scene.frame_current, scene.frame_subframe
    anim = rig.animation_data_create()
    original, slot = anim.action, anim.action_slot
    output = None
    samples = {}
    corrections = []
    if curve_contacts.BINDINGS in rig:
        curves = curve_contacts.CurveContacts(rig, fk=fk, tweak=tweak)
        # A shared contact offset must remain live until its last owner is baked.
        remaining = curve_contacts.CurveContacts(rig, fk=not fk and not is_baked(rig, "FK"),
                                                 tweak=not tweak and not is_baked(rig, "TWEAK"))
        joints = set(curves.joints).difference(remaining.joints)
        corrections = [(con, curve_contacts.CHANNELS) for _, con in curve_contacts.offsets(rig, sorted(joints))]
    if tweak:
        tweaks = tweak_dynamics.Chains(rig)
        corrections.extend((con, (*curve_contacts.CHANNELS, "influence"))
                           for _, con in tweaks.constraints(rig))
        corrections.extend((con, tweak_dynamics.ROTATION_CHANNELS)
                           for _, con in tweaks.tangent_constraints(rig))
    try:
        restart(rig)
        for frame in range(start, end + 1):
            scene.frame_set(frame)
            for con, channels in corrections:
                for channel in channels:
                    path = con.path_from_id(channel)
                    samples.setdefault((path, 0), []).extend((frame, getattr(con, channel)))
            for control in controls:
                for channel in ("location", "rotation_quaternion"):
                    path = control.path_from_id(channel)
                    for i, value in enumerate(getattr(control, channel)):
                        samples.setdefault((path, i), []).extend((frame, value))
        label = "Dynamics" if fk and tweak else "Tweak Dynamics" if tweak else "FK Dynamics"
        output = original.copy() if original else bpy.data.actions.new(common.baked_action_name(rig.name))
        if original:
            output.name = common.baked_action_name(original.name)
        if fk:
            output[FK_BAKED] = True
        if tweak:
            output[TWEAK_BAKED] = True
        anim.action = output
        if slot:
            anim.action_slot_handle = slot.handle
        for (path, index), coords in samples.items():
            curve = output.fcurve_ensure_for_datablock(rig, path, index=index, group_name=label)
            curve.keyframe_points.clear()
            curve.keyframe_points.add(len(coords) // 2)
            curve.keyframe_points.foreach_set("co", coords)
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
            curve.update()
        if original and common.id_data_is_editable(original):
            original.use_fake_user = True
        return output
    except Exception:
        if output:
            anim.action = original
            if slot:
                anim.action_slot = slot
            bpy.data.actions.remove(output)
        raise
    finally:
        scene.frame_set(current[0], subframe=current[1])


class SHOTRIG_OT_bake_dynamics(bpy.types.Operator):
    bl_idname = "shot_rig.bake_dynamics"
    bl_label = "Bake Dynamics"
    bl_description = ("Bake all dynamic chains to a new Action over the frame range. "
                      "Select the original Action to resume live motion")
    bl_translation_context = localization.CONTEXT
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        rig = context.active_object
        if not (_enabled() and rig and rig.type == "ARMATURE" and CONFIG in rig
                and context.mode in {"OBJECT", "POSE"} and common.id_data_is_editable(rig)
                and rig.data.pose_position == "POSE"):
            return False
        return not is_baked(rig) and not (rig.animation_data and rig.animation_data.use_tweak_mode)

    def execute(self, context):
        from . import posing, retarget
        rig = context.active_object
        try:
            output = bake(context, rig, *posing.retarget_frame_range(context, rig))
        except (ValueError, RuntimeError, TypeError) as error:
            retarget.set_retarget_status(rig, f"Dynamics bake failed: {error}", True)
            return {"CANCELLED"}
        retarget.set_retarget_status(rig, f"Dynamics baked: {output.name}.")
        return {"FINISHED"}

