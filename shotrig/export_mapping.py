# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Map a clean Shot_Rig DEF export back to its animation controls."""

from mathutils import Matrix

from . import animation, common, posing, storage, system_bake, visibility, weights


def export_targets(rig, target):
    """Return None for ordinary targets. Never guess a numbered DEF suffix."""
    if not target or target.type != "ARMATURE" or target == rig or storage.rig_has_runtime_rules(target):
        return None
    segments = weights.rig_deform_segment_map(rig)
    if not segments:
        return None
    bones = target.data.bones
    by_name = {}
    root = None
    expected = {name for chain in segments.values() for name in chain}
    for bone in bones:
        name = bone.name if bone.name.startswith(common.DEF_PREFIX) else bone.name.rsplit(":", 1)[-1]
        # Also recognize legacy exports with a static Root above all DEF bones.
        if name == common.ROOT_BONE_NAME and bone.parent is None and root is None:
            root = bone
            continue
        if not name.startswith(common.DEF_PREFIX) or name in by_name:
            return None
        by_name[name] = bone
    if root and any(b.parent is None for b in by_name.values()):
        return None
    if expected.isdisjoint(by_name):
        return None
    # Do not switch an unrelated DEF-based rig into the export workflow
    # because a single joint happens to share a name.
    if not target.name.startswith("EXPORT-") and not expected.issuperset(by_name):
        return None

    result = {}
    for source, chain in segments.items():
        # A divided bone has one animation controller. Its origin is the
        # first segment; missing/out-of-order parts cannot be reconstructed.
        if not chain or not all(name in by_name for name in chain):
            continue
        if any(by_name[child].parent != by_name[parent] for parent, child in zip(chain, chain[1:])):
            continue
        result[source] = by_name[chain[0]].name
    return result


def same_rest_frame(owner, target):
    # FBX import can change bone length. Only compare the frame at the head.
    return max(abs(a - b) for r, s in zip(owner.matrix_local, target.matrix_local)
               for a, b in zip(r, s)) < 1e-4


def driven_by_mapped_bone(rig, owner, mapped):
    """Do not bake a corrective twice: its source already drives it on RIG."""
    for constraint in rig.pose.bones[owner].constraints:
        if (constraint.type not in {"TRANSFORM", "COPY_ROTATION", "COPY_TRANSFORMS"}
                or constraint.mute or constraint.target != rig):
            continue
        if (constraint.subtarget in mapped or
                (constraint.type == "TRANSFORM" and constraint.subtarget.startswith(common.ORG_PREFIX))):
            return True
    return False


def animated_paths(rig):
    data = rig.animation_data
    if not data:
        return set()
    paths = {driver.data_path for driver in data.drivers}
    paths.update(f.data_path for f in animation.iter_action_fcurves(data.action, data.action_slot))

    def visit(strips):
        for strip in strips:
            if strip.type == "META":
                visit(strip.strips)
            elif strip.type == "CLIP":
                paths.update(f.data_path for f in animation.iter_action_fcurves(
                    strip.action, getattr(strip, "action_slot", None)))
    for track in data.nla_tracks:
        visit(track.strips)
    return paths


def enable_mapped_fk(rig, owners):
    """Use only the system switches whose generated FK controls were added."""
    protected = animated_paths(rig)
    skipped = False
    changed = False
    for field in tuple(rig.keys()):
        if not field.startswith("shot_rig_visibility_") or not field.endswith("_fk_bones"):
            continue
        if owners.isdisjoint(str(rig[field]).splitlines()):
            continue
        key = rig.get(field.removesuffix("_fk_bones") + "_blend")
        if not key or key not in rig:
            continue
        if posing.id_property_data_path(key) in protected:
            skipped = True
        elif rig[key] != 0.0:
            rig[key] = 0.0
            changed = True
    if changed:
        rig.update_tag()
        visibility.update_ik_fk_collection_visibility(rig)
    return skipped


def _bake_parent_matrix(rig, parent, fitted):
    """Reconstruct a follower's parent from the already fitted FK chain."""
    if parent.name in fitted:
        return fitted[parent.name]
    if not parent.name.startswith(common.ORG_PREFIX):
        return parent.matrix
    stack = [c for c in parent.constraints if not c.mute and c.influence > 0.]
    if not stack or len(stack) > 2:
        return parent.matrix
    copy = stack[0]
    if (copy.type != "COPY_TRANSFORMS" or copy.name != "FK Copy Transforms"
            or copy.influence != 1. or copy.target != rig or copy.subtarget not in fitted):
        return parent.matrix
    result = fitted[copy.subtarget]
    if len(stack) == 1:
        return result
    # With stretch, the managed ORG stack also replaces X/Z scale in
    # world space. Keep those evaluated lengths, but use the FK orientation
    # after fitting shear to local rotation and scale channels.
    scale = stack[1]
    if (scale.type != "COPY_SCALE" or scale.name != "Root Copy Scale"
            or scale.influence != 1. or scale.target != rig or scale.use_offset
            or scale.owner_space != "WORLD" or not scale.use_x or scale.use_y or not scale.use_z):
        return parent.matrix
    world = rig.matrix_world.to_3x3()
    result = result.copy()
    for axis in (0, 2):
        length = (world @ result.col[axis].xyz).length
        if length > 1e-8:
            result.col[axis] *= (world @ parent.matrix.col[axis].xyz).length / length
    return result


def bake_export_controls(context, rig, names, frames):
    """Fit visual DEF transforms to local TRS without rotating a stretched Y axis."""
    scene = context.scene
    initial = scene.frame_current, scene.frame_subframe
    guards = frames[0] - 1, frames[-1] + 1
    previous = {}
    output = {}
    controls = sorted((rig.pose.bones[name] for name in names), key=lambda b: len(b.parent_recursive))
    try:
        for frame in (*guards, *frames):
            scene.frame_set(frame)
            row = {}
            fitted = {}
            for bone in controls:
                if frame in guards:
                    values = system_bake.control_channels(bone)
                else:
                    parent = bone.parent
                    kwargs = {}
                    if parent:
                        kwargs = dict(parent_matrix=_bake_parent_matrix(rig, parent, fitted),
                                      parent_matrix_local=parent.bone.matrix_local)
                    rest = bone.bone.matrix_local
                    local = bone.bone.convert_local_to_pose(bone.matrix, rest, invert=True, **kwargs)
                    # Use the same axis fit in both directions. Keep the usual
                    # control decomposition for degenerate or mirrored scales.
                    if local.determinant() > 1e-10:
                        location, rotation, scale = posing.export_bone_channels(local)
                    else:
                        location, rotation, scale = posing.stretch_local_channels(local)
                    fitted[bone.name] = bone.bone.convert_local_to_pose(
                        Matrix.LocRotScale(location, rotation, scale), rest, **kwargs)
                    mode = bone.rotation_mode
                    if mode == "AXIS_ANGLE":
                        axis, angle = rotation.to_axis_angle()
                        rotation = (angle, *axis)
                    elif mode != "QUATERNION":
                        rotation = rotation.to_euler(mode)
                    if bone.name in previous:
                        rotation = system_bake.continuous_rotation(tuple(rotation), previous[bone.name], mode)
                    previous[bone.name] = tuple(rotation)
                    values = {"location": tuple(location), system_bake.rotation_channel(bone): tuple(rotation),
                              "scale": tuple(scale)}
                for path, value in values.items():
                    row[bone.path_from_id(path)] = (bone.name, value)
            output[frame] = row
        system_bake.write_action(context, rig, "Retarget", output, frames, guards,
                                 set(), set(), {"LOCATION", "ROTATION", "SCALE"}, {})
    finally:
        scene.frame_set(initial[0], subframe=initial[1])
