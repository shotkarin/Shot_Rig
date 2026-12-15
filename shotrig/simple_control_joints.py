# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Share Simple Control joints without merging their source bone paths."""

from collections import defaultdict

from . import animation, common, drivers, mechanics, rig_model


SOURCES_KEY = "shot_rig_shared_ctrl_joint_sources"


def individually_driven_bones(armature):
    """Bones whose settings or animation would conflict with a shared pivot."""
    if armature is None or armature.type != "ARMATURE":
        return set()
    result = {
        bone.name for bone in armature.pose.bones
        if bone.constraints or any(bone.lock_location) or any(bone.lock_rotation)
        or any(bone.lock_scale) or bone.lock_rotation_w
    }
    data = armature.animation_data
    if data is None:
        return result

    def add_paths(curves):
        for curve in curves:
            result.update(drivers.pose_bone_names_from_path(curve.data_path))

    add_paths(data.drivers)
    add_paths(animation.iter_action_fcurves(data.action, data.action_slot))
    strips = [strip for track in data.nla_tracks for strip in track.strips]
    while strips:
        strip = strips.pop()
        if strip.type == "META":
            strips.extend(strip.strips)
        elif strip.type == "CLIP":
            add_paths(animation.iter_action_fcurves(strip.action, strip.action_slot))
    return result


def share_joints(edit_bones, specs, control_names, tweak_points, protected_sources):
    """Return shared sources, hidden followers, and extra tail-only widgets."""
    pivots = defaultdict(list)
    endpoints = defaultdict(list)
    tweak_users = defaultdict(set)
    tweaks_at_point = {}
    spec_by_source = {spec["source_name"]: spec for spec in specs}
    for spec in specs:
        source = spec["source_name"]
        for point_name in tweak_points.get(spec["name"], ()):
            tweak_users[point_name].add(source)
            tweaks_at_point[rig_model.point_key(edit_bones[point_name].head)] = point_name
        for key in {rig_model.point_key(spec["head"]), rig_model.point_key(spec["tail"])}:
            endpoints[key].append(source)
        if source in control_names:
            pivots[rig_model.point_key(edit_bones[control_names[source]].head)].append(source)

    def group_key(source):
        spec = spec_by_source[source]
        if source in protected_sources or source not in control_names or any(
            spec[key] for key in ("hide_controls", "remove_parent", "switch_parent", "switch_direction")
        ):
            return None
        bone = edit_bones[control_names[source]]
        if bone.parent is None or not bone.use_inherit_rotation:
            return None
        # Two independent branches can now both fall back to Root instead of
        # having separate CTRL base parents. They still aren't one CTRL space.
        branch = (rig_model.generated_root_spec(spec, spec_by_source)["source_name"]
                  if bone.parent.name == common.ROOT_BONE_NAME else "")
        return bone.parent.name, spec["collection_group"], spec["subcollection_group"], branch

    groups = {source: group_key(source) for source in control_names}
    shared_sources = set()
    followers = set()
    extra_controls = {}
    for point, sources in endpoints.items():
        if len(sources) < 2:
            continue
        pivot_sources = pivots.get(point, ())
        by_group = defaultdict(list)
        for source in pivot_sources:
            if (key := groups.get(source)) is not None:
                by_group[key].append(source)

        for group in by_group.values():
            anchor = control_names[group[0]]
            for source in group[1:]:
                follower = control_names[source]
                mechanics.set_parent(edit_bones, follower, anchor)
                followers.add(follower)
            if len(group) > 1:
                shared_sources.update(group)

        # Compatible Tweak endpoints can also follow the CTRL. A separate
        # rigid branch at the same point is fine if it does not use this Tweak.
        joint = tweaks_at_point.get(point)
        users = tweak_users.get(joint, ())
        joint_sources = [source for source in sources if source in users]
        if len(joint_sources) < 2 or len(joint_sources) != len(users):
            continue
        key = groups.get(joint_sources[0])
        if key is None or any(groups.get(source) != key for source in joint_sources):
            continue
        # The common parent must already be an ancestor of the joint, and not
        # part of any participating ORG branch. Do not introduce a dependency
        # on another branch (for example an IK-driven MCH that reads this joint).
        member_orgs = {common.ORG_PREFIX + spec_by_source[source]["name"] for source in joint_sources}
        if key[0] in member_orgs or not any(
            bone.name == key[0] for bone in edit_bones[joint].parent_recursive
        ):
            continue
        if group := by_group.get(key):
            anchor = control_names[group[0]]
        else:
            owner = spec_by_source[joint_sources[0]]
            point_bone = rig_model.make_point_bone(
                edit_bones, common.generated_bone_name(common.CTRL_PREFIX, owner["name"], "_Joint"),
                edit_bones[joint].head.copy(), owner, rotate_for_tweak=True,
            )
            rig_model.set_bbone_display_size(point_bone, common.BBONE_SIZE_TGT)
            anchor = point_bone.name
            mechanics.set_parent(edit_bones, anchor, key[0])
            extra_controls[anchor] = owner
        mechanics.set_parent(edit_bones, joint, anchor)
        shared_sources.update(joint_sources)
        if group:
            shared_sources.add(group[0])
    return shared_sources, followers, extra_controls
