# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Project the evaluated B-Bone centreline using additive Tweak offsets."""

import json

from . import collisions, common, visibility


BINDINGS = "shot_rig_fk_curve_contacts"
CHANNELS = ("to_min_x", "to_min_y", "to_min_z")
NAME = common.FK_CONTACT_CONSTRAINT
# A polygon can touch the surface even if both sampled joints clear it.
CLEARANCE_FACTOR = 1.03


def _target(pose, bone, kind, prefix):
    for con in bone.constraints:
        if con.type == kind and con.target == bone.id_data and con.subtarget.startswith(prefix):
            return pose.get(con.subtarget)
    return None


def _tweak_segment(pose, carrier, sources, deform):
    source = carrier.bone.get(visibility.MECHANISM_COLLECTION_SOURCE_KEY)
    if sources is not None and source not in sources:
        return
    prefixes = (common.TWEAK_START_PREFIX, common.TWEAK_END_PREFIX, common.TWEAK_MERGED_PREFIX)
    start = _target(pose, carrier, "COPY_LOCATION", prefixes)
    end = _target(pose, carrier, "STRETCH_TO", prefixes)
    if start and end:
        yield source, deform, start, end


def deform_segments(rig, sources):
    """Only skinned links have B-Bone tangents and curve contacts."""
    pose = rig.pose.bones
    for bone in pose:
        if not bone.name.startswith(common.DEF_PREFIX):
            continue
        carrier = _target(pose, bone, "COPY_TRANSFORMS", common.MCH_PREFIX)
        if carrier:
            yield from _tweak_segment(pose, carrier, sources, bone)


def tweak_segments(rig, sources):
    """Include explicit non-skin blocks, not hidden DEFs omitted by Relations."""
    yield from deform_segments(rig, sources)
    connectors = {name for name, rule in sources.items() if not rule.deform}
    if not connectors:
        return
    pose = rig.pose.bones
    for carrier in pose:
        if carrier.name.startswith(common.MCH_PREFIX):
            yield from _tweak_segment(pose, carrier, connectors, None)


def configure(rig, links, settings, rule_map, tweak_surfaces):
    """Match actual generated constraint targets, not numeric bone suffixes."""
    pose = rig.pose.bones
    sources = {}
    for fk, helper, _, key, *_ in links:
        source = pose[helper].bone.get(visibility.MECHANISM_COLLECTION_SOURCE_KEY)
        rule = rule_map.get(source)
        if key in settings and rule and rule.tweak and rule.deform and rule.subdivide:
            sources[source] = fk, helper, rule.switch_direction
    segments = []
    owners = {}
    if sources:
        # A custom widget can override custom_shape_transform; use the actual
        # constraint binding to identify the ORG that receives the FK effect.
        orgs = {}
        for bone in pose:
            effect = bone.constraints.get(common.FK_DYNAMICS_CONSTRAINT)
            if effect and effect.type == 'COPY_TRANSFORMS' and effect.target == rig:
                orgs[effect.subtarget] = bone.name
        for source, bone, start, end in deform_segments(rig, sources):
            fk, helper, reverse = sources[source]
            if helper not in orgs:
                continue
            segments.append((fk, orgs[helper], bone.name, start.name, end.name))
            # The first anchor belongs to the upstream chain, never move it.
            owners[start.name if reverse else end.name] = helper
    if tweak_surfaces:
        for source, bone, start, end in deform_segments(rig, tweak_surfaces):
            # Empty ORG means the independent Tweak influence, not an FK/IK switch.
            segments.append((tweak_surfaces[source], "", bone.name, start.name, end.name))
            joint = start if rule_map[source].switch_direction else end
            owners.setdefault(joint.name, common.ROOT_BONE_NAME)
    changed = False
    for bone in pose:
        helper = owners.get(bone.name)
        con = bone.constraints.get(NAME)
        if not helper:
            if con and con.type == 'TRANSFORM' and con.target == rig and (
                    con.subtarget.startswith("MCH-DYN-") or con.subtarget == common.ROOT_BONE_NAME):
                bone.constraints.remove(con)
                changed = True
            continue
        if con is None:
            con = bone.constraints.new("TRANSFORM")
            con.name = NAME
        if con.type != "TRANSFORM":
            continue
        if (con.target == rig and con.subtarget == helper and con.mix_mode == "ADD"
                and con.map_from == con.map_to == "LOCATION"
                and con.owner_space == con.target_space == "POSE"):
            continue
        # A zero-width input range maps to a constant output. The target is
        # an independent upstream MCH, never the DEF or the collider mesh.
        con.target, con.subtarget = rig, helper
        con.map_from = con.map_to = "LOCATION"
        con.owner_space = con.target_space = "POSE"
        con.mix_mode = "ADD"
        changed = True
    raw = json.dumps(segments) if segments else None
    if rig.get(BINDINGS) != raw:
        if segments:
            common.set_id_property(rig, BINDINGS, raw, overridable=False)
        else:
            common.delete_id_property(rig, BINDINGS)
        changed = True
    return changed


def offsets(rig, names):
    for name in names:
        bone = rig.pose.bones.get(name)
        con = bone.constraints.get(NAME) if bone else None
        if con and con.type == "TRANSFORM" and con.target == rig:
            yield name, con


class CurveContacts:
    def __init__(self, rig, *, fk=True, tweak=True):
        self.segments = [row for row in json.loads(rig[BINDINGS]) if (fk if row[1] else tweak)]
        self.controls = {n for row in self.segments for n in row[3:]}
        self.joints = tuple(sorted(self.controls))
        self.orgs = {row[0]: row[1] for row in self.segments if row[1]}
        self.tweak_keys = {row[0] for row in self.segments if not row[1]}
        self.splines = {}
        # Spline IK affects the whole ORG chain, although Blender stores the
        # constraint only on its last segment.
        for bone in rig.pose.bones:
            spline = bone.constraints.get("SPL Copy Transforms")
            if spline and spline.type == 'SPLINE_IK':
                link = bone
                for _ in range(spline.chain_count):
                    if not link:
                        break
                    self.splines[link.name] = bone.name
                    link = link.parent
        for _, _, name, _, _ in self.segments:
            bone = rig.data.bones.get(name)
            if bone:
                for handle in (bone.bbone_custom_handle_start, bone.bbone_custom_handle_end):
                    if handle:
                        self.controls.add(handle.name)
        self.controls = tuple(sorted(self.controls))

    def fk_weights(self, pose):
        weights = {}
        for fk, org in self.orgs.items():
            if org not in pose:
                continue
            constraints = pose[org].constraints
            effect = constraints.get(common.FK_DYNAMICS_CONSTRAINT)
            if not effect or effect.mute:
                continue
            weight = effect.influence
            for name in ("IK Copy Transforms", "IK Follow Copy Transforms", "SPL Follow Copy Transforms"):
                con = constraints.get(name)
                if con and not con.mute:
                    weight = min(weight, 1. - con.influence)
            tip = self.splines.get(org)
            if tip and tip in pose:
                spline = pose[tip].constraints.get("SPL Copy Transforms")
                if spline and not spline.mute:
                    weight = min(weight, 1. - spline.influence)
            weights[fk] = weight
        return weights

    def inputs(self, pose):
        # Read manual channels only, never the output of our own constraints.
        # A scrub history entry needs only a fingerprint, not a second copy
        # of every Tweak and B-Bone matrix for each of the last 300 frames.
        return hash(tuple(tuple(value for row in pose[n].matrix_basis for value in row)
                          for n in self.controls if n in pose))

    def clear(self, rig):
        for _, con in offsets(rig, self.joints):
            if con.to_min_x or con.to_min_y or con.to_min_z:
                con.to_min_x = con.to_min_y = con.to_min_z = 0.

    def solve(self, graph, rig, contacts, links, inputs, weights, tweaks=None):
        channels = dict(offsets(rig, self.joints))
        active = {link[0]: link[3] for link, sample in zip(links, inputs)
                  if sample[2] > 0. and weights.get(link[0], 0.) > 0. and link[3] in contacts.settings}
        for key in self.tweak_keys:
            if key in contacts.settings and rig.get(key, 1.) > 0.:
                weights[key] = 1.
                active[key] = key
        if not channels or not contacts.signature or not active:
            return
        # Evaluate the uncorrected FK result once. A second bounded pass is
        # needed only if a shared Tweak also moved a neighbouring curve.
        for _ in range(2):
            graph.update()
            source = rig.evaluated_get(graph)
            pose = source.pose.bones
            world = source.matrix_world
            pushes = {}
            for fk, org, name, start, end in self.segments:
                key = active.get(fk)
                if key is None or name not in pose:
                    continue
                group, radius = contacts.settings[key]
                surfaces = contacts.groups.get(group)
                if not surfaces:
                    continue
                if org:
                    owner = fk
                elif tweaks:
                    owner = tweaks.tips.get((key, start, end)) or tweaks.tips.get((key, end, start))
                    if not owner or pose[owner].get(key, 1.) <= 0.:
                        continue
                else:
                    continue
                local = collisions.local_radius(pose[owner], key)
                if local is not None:
                    radius = local
                bone = pose[name]
                matrix = world @ bone.matrix
                count = bone.bone.bbone_segments
                # The free Tweak tangent can now lag the already displaced FK
                # curve. Allow the same skin clearance for that second bend.
                lag = pose[end].constraints.get(common.TWEAK_DYNAMICS_CONSTRAINT)
                clearance = radius * CLEARANCE_FACTOR
                if lag and not lag.mute and lag.influence:
                    clearance *= CLEARANCE_FACTOR
                move_start = start in channels and (org or pose[start].get(key, 1.) > 0.)
                move_end = end in channels and (org or pose[end].get(key, 1.) > 0.)
                for i in range(count + 1):
                    if count == 1:
                        point = world @ (bone.tail if i else bone.head)
                    else:
                        point = matrix @ bone.bbone_segment_matrix(i).translation
                    t = i / count
                    a = 1. - t if move_start else 0.
                    b = t if move_end else 0.
                    # Distribute a normal correction between the two controls.
                    # For a fixed first anchor only the second can move.
                    denom = a*a + b*b
                    if not denom:
                        continue
                    for surface in surfaces:
                        push = surface.clearance_push(point, clearance)
                        if push is None:
                            continue
                        for joint, weight in ((start, a), (end, b)):
                            if not weight:
                                continue
                            delta = push * (weight * weights[fk] / denom)
                            # Do not sum repeated samples at shared endpoints.
                            if joint not in pushes or delta.length_squared > pushes[joint].length_squared:
                                pushes[joint] = delta
            if not pushes:
                break
            inverse = world.to_3x3().inverted_safe()
            for joint, push in pushes.items():
                con = channels[joint]
                delta = inverse @ push
                con.to_min_x += delta.x
                con.to_min_y += delta.y
                con.to_min_z += delta.z

