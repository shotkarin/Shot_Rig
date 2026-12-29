# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Normalize newly imported Mixamo armatures without changing scene units."""

import bpy
from mathutils import Matrix, Vector

from . import animation, visibility


PREFIX = "mixamorig:"
NORMALIZED = "shot_rig_mixamo_normalized"
END_MARKERS = {"HeadTop_End"} | {
    side + suffix for side in ("Left", "Right")
    for suffix in ("Toe_End", "HandThumb4", "HandIndex4", "HandMiddle4", "HandRing4", "HandPinky4")
}
SPINE = ("Hips", "Spine", "Spine1", "Spine2", "Neck")
OBJECT_RS = {"rotation_euler", "rotation_quaternion", "rotation_axis_angle", "scale"}


def limb_hint(meta, names):
    """Only opt-in, two-link Mixamo limbs have a known straight-pose bend plane."""
    if len(names) != 2 or not meta.data.get(NORMALIZED):
        return None
    for side in ("Left", "Right"):
        if tuple(names) == (side + "Arm", side + "ForeArm"):
            return Vector((0, 1, 0))
        if tuple(names) == (side + "UpLeg", side + "Leg"):
            return Vector((0, -1, 0))
    return None


def seed_straight_limb(meta, chain, first, second):
    """Give the IK solver an initial bend without changing FK, skin or META."""
    hint = limb_hint(meta, [spec["source_name"] for spec in chain])
    if hint is None:
        return None
    start, joint, end = chain[0]["head"], chain[1]["head"], chain[1]["tail"]
    axis = end - start
    if axis.length < .001:
        return None
    hint -= hint.project(axis)
    if hint.length < .001:
        return None
    hint.normalize()
    pivot = joint + hint * (axis.length * .0005)
    if chain[0]["switch_direction"]:
        first.head = second.tail = pivot
    else:
        first.tail = second.head = pivot
    return joint + hint * max(axis.length * .5, .1)


def shift_zero_start(actions):
    """Shift the whole import together (skin, shapes, object and bone curves)."""
    keyed = [action for action in actions if not action.is_empty]
    if not keyed or abs(min(action.curve_frame_range[0] for action in keyed)) > 1e-4:
        return
    for action in keyed:
        for curve in animation.iter_action_fcurves(action):
            for point in curve.keyframe_points:
                point.co_ui.x += 1.
            curve.update()
        if action.use_frame_range:
            action.frame_end += 1.
            action.frame_start += 1.


def _pose_path(name):
    return 'pose.bones["' + bpy.utils.escape_identifier(name) + '"]'


def _bags(rig, actions):
    """Include inactive takes, but never touch another armature's Action."""
    data = rig.animation_data
    active = data.action if data else None
    if active:
        yield from animation.iter_action_fcurve_collections(active, data.action_slot)
    hips = _pose_path(PREFIX + "Hips") + "."
    for action in actions:
        if action != active:
            for curves in animation.iter_action_fcurve_collections(action):
                if any(c.data_path.startswith(hips) for c in curves):
                    yield curves


def _move_values(curve, factor):
    for point in curve.keyframe_points:
        point.co.y *= factor
        point.handle_left.y *= factor
        point.handle_right.y *= factor
    curve.update()


def _change_axes(curves, path, start, change):
    # Keeping joint positions but aiming a tail at the next joint changes the
    # local basis. Conjugating a quaternion rotates its XYZ part, leaving W.
    channels = [curves.find(path, index=i) for i in range(start, start + 3)]
    frames = sorted({point.co.x for c in channels if c for point in c.keyframe_points})
    if not frames:
        return
    samples = [change @ Vector(tuple(c.evaluate(f) if c else 0. for c in channels)) for f in frames]
    for axis, curve in enumerate(channels):
        if not curve:
            curve = curves.new(path, index=axis+start)
        curve.keyframe_points.clear()
        curve.keyframe_points.add(len(frames))
        for point, frame, value in zip(curve.keyframe_points, frames, samples):
            point.co = frame, value[axis]
            point.interpolation = "LINEAR"
        curve.update()


def _connect(bones):
    for bone in bones:
        bone.use_connect = False
    # Never collapse the two hip sockets, shoulders or finger bases into one
    # point. Move the parent's tail rather than moving the animated joint.
    for bone in bones:
        if not bone.name.startswith(PREFIX):
            continue
        name = bone.name[len(PREFIX):]
        if name in SPINE[:-1]:
            child = bones.get(PREFIX + SPINE[SPINE.index(name) + 1])
        else:
            child = bone.children[0] if len(bone.children) == 1 else None
        if not child or child.parent != bone or (child.head - bone.head).length < 1e-6:
            continue
        bone.tail = child.head
        child.use_connect = name in SPINE[:-1]


def normalize(context, rig, actions, meshes):
    """Return a warning instead of applying an unsafe or ambiguous conversion."""
    bones = rig.data.bones
    hips = bones.get(PREFIX + "Hips")
    if not hips or hips.parent or rig.data.users != 1:
        return "Normalize Mixamo requires a single-user armature with a mixamorig:Hips root"
    rename = {b.name: b.name[len(PREFIX):] for b in bones if b.name.startswith(PREFIX)}
    bound = [o for o in meshes if any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
    if any(not new or new in bones or any(old in o.vertex_groups and new in o.vertex_groups
                                         for o in bound) for old, new in rename.items()):
        return "Mixamo name conflict: normalization skipped"
    bags = list(_bags(rig, actions))
    scale = rig.scale.x
    if (scale <= 0 or any(abs(v - scale) > scale * 1e-5 for v in rig.scale)
            or any(abs(p.co.y - getattr(rig, c.data_path)[c.array_index]) > 1e-5
                   for bag in bags for c in bag if c.data_path in OBJECT_RS for p in c.keyframe_points)):
        return "Normalize Mixamo requires static object rotation and positive uniform scale"

    markers = {old for old, new in rename.items() if new in END_MARKERS and not bones[old].children}
    # A weighted terminal is a real deformation bone, not an end marker.
    for obj in bound:
        indices = {g.index: g.name for g in obj.vertex_groups if g.name in markers}
        if indices:
            markers.difference_update(indices[w.group] for v in obj.data.vertices
                                      for w in v.groups if w.group in indices and w.weight > 0)
    marker_paths = tuple(_pose_path(n) for n in markers)
    for bag in bags:
        for curve in list(bag):
            if curve.data_path in OBJECT_RS or curve.data_path.startswith(marker_paths):
                bag.remove(curve)
            elif curve.data_path.startswith('pose.bones[') and curve.data_path.endswith('].location'):
                _move_values(curve, scale)

    visibility.select_active(context, rig)
    transform = rig.matrix_basis.to_3x3().to_4x4()
    for child in rig.children:
        if child.parent_type == 'OBJECT':
            child.matrix_parent_inverse = transform @ child.matrix_parent_inverse
    rig.data.transform(transform)
    rig.matrix_basis = Matrix.Translation(rig.location)
    original = {name: bones[name].matrix_local.to_3x3() for name in rename if name not in markers}
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        edit = rig.data.edit_bones
        for name in markers:
            edit.remove(edit[name])
        _connect(edit)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    for old, matrix in original.items():
        new = rename[old]
        change = bones[old].matrix_local.to_3x3().transposed() @ matrix
        if any(abs(change[i][j] - (i == j)) > 1e-5 for i in range(3) for j in range(3)):
            for bag in bags:
                _change_axes(bag, _pose_path(old) + ".rotation_quaternion", 1, change)
                _change_axes(bag, _pose_path(old) + ".location", 0, change)
        bones[old].name = new
        for obj in bound:
            if old in obj.vertex_groups:
                obj.vertex_groups[old].name = new
    # Blender renames active paths; unassigned takes need the same mapping.
    paths = {_pose_path(old): _pose_path(rename[old]) for old in original}
    for bag in bags:
        for curve in bag:
            prefix, sep, suffix = curve.data_path.partition('"]')
            if sep and prefix + sep in paths:
                curve.data_path = paths[prefix + sep] + suffix
            if curve.group and curve.group.name in rename:
                curve.group.name = rename[curve.group.name]
    rig.data[NORMALIZED] = True
    rig.update_tag(refresh={'TIME'})
    return None
