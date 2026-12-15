"""Verify that automatic B-Bone tangents follow a reversed FK chain's frame."""

import json
import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    ctx = bpy.context
    data = bpy.data.armatures.new("BB-Switch")
    meta = bpy.data.objects.new("META-BB-Switch", data)
    ctx.collection.objects.link(meta)
    addon.select_active(ctx, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    hip = data.edit_bones.new("Hip")
    hip.head, hip.tail, hip.roll = (0, 0, 0), (0, .1, 1), .3
    spine = data.edit_bones.new("Spine")
    spine.head, spine.tail, spine.roll = hip.tail, (.1, 0, 2), -.3
    spine.parent = hip
    bpy.ops.object.mode_set(mode="OBJECT")

    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rules = {}
    for name in ("Hip", "Spine"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
        rule.enabled = rule.fk = rule.deform = rule.tweak = True
        rule.ik = rule.spline_ik = rule.target = False
        rule.bbone_segments = 5
        rule.smooth_bb_angle = True
        rules[name] = rule
    rules["Hip"].switch_direction = True

    def generate(fast=False):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        return bpy.ops.shot_rig.generate(reuse_ik_angles=fast)

    def max_difference(a, b):
        return max(abs(v-w) for ar, br in zip(a, b) for v, w in zip(ar, br))

    def angle_between(a, b):
        return 2 * math.acos(min(1.0, abs(a.dot(b))))

    for tweaks, subdivisions in ((True, 0), (False, 0), (True, 2), (False, 2)):
        for rule in rules.values():
            rule.subdivide = subdivisions
            rule.tweak = tweaks
        assert generate() == {"FINISHED"}, props.status_message
        rig = props.rig_object

        def evaluated():
            rig.update_tag()
            ctx.view_layer.update()
            return rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones

        segments = addon.rig_deform_segment_map(rig)
        last_hip = segments["Hip"][-1]
        first_spine = segments["Spine"][0]
        handles = (
            rig.data.bones[last_hip].bbone_custom_handle_end.name,
            rig.data.bones[first_spine].bbone_custom_handle_start.name,
        )
        pivot = "CTRL-Hip_Parent"
        for name in handles:
            handle = rig.pose.bones[name]
            constraint = handle.constraints["BB Auto Parent Rotation"]
            assert constraint.subtarget == pivot, (tweaks, subdivisions, name, constraint.subtarget)
            assert not handle.bone.use_inherit_rotation
        if tweaks:
            assert rig.pose.bones["Tweak-Spine"].constraints.get("BB Auto FK Bend")

        def matrices():
            bones = evaluated()
            return {name: bones[name].matrix.copy() for name in (*handles, pivot)}

        def shape():
            bones = evaluated()
            return [bones[def_name].bbone_segment_matrix(i, rest=False).copy()
                    for def_name in (last_hip, first_spine)
                    for i in range(1, 5)]

        before, shape_before = matrices(), shape()
        control = rig.pose.bones[pivot]
        control.rotation_mode = "XYZ"
        control.rotation_euler = (.6, -.2, .28)
        control.location.z = .3
        after = matrices()
        delta = after[pivot] @ before[pivot].inverted()
        for name in handles:
            assert max_difference(delta @ before[name], after[name]) < 1e-5, (
                tweaks, subdivisions, name, max_difference(delta @ before[name], after[name]),
            )
        for first, second in zip(shape_before, shape()):
            assert max_difference(first, second) < 1e-5, (tweaks, subdivisions)

        fk = rig.pose.bones["FK-Spine"]
        fk.rotation_mode = "XYZ"
        fk.rotation_euler.x = .4
        bent = matrices()
        for name in handles:
            angle = angle_between(after[name].to_quaternion(), bent[name].to_quaternion())
            assert abs(angle - .2) < .001, (tweaks, subdivisions, name, angle)

    assert generate(fast=True) == {"FINISHED"}, props.status_message
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    affected = {}
    for bone in rig.pose.bones:
        if anchor := bone.constraints.get("BB Auto ORG Position"):
            affected[bone.name] = (anchor.subtarget, anchor.head_tail)
            bone.constraints.remove(anchor)
    assert affected
    cache["bb_angle_layout"] = 2
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    assert generate(fast=True) == {"FINISHED"}, props.status_message
    for name, binding in affected.items():
        anchor = rig.pose.bones[name].constraints["BB Auto ORG Position"]
        assert (anchor.subtarget, anchor.head_tail) == binding, name
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    del cache["base_parent_layout"]
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    # A legacy rig with a valid hip/spine joint doesn't need to be rebuilt.
    assert generate(fast=True) == {"FINISHED"}, props.status_message
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    assert cache["base_parent_layout"] == 1
    cache["bb_angle_layout"] = 1
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    assert generate(fast=True) == {"CANCELLED"}
    assert "Run Generate RIG once with this version" in props.status_message, props.status_message
    print("BB_SWITCHED_DIRECTION_OK")
    addon.unregister()


if __name__ == "__main__":
    main()
