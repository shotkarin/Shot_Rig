"""A subdivided Tweak and its BB handles can independently scale the DEF."""

import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_subdivide_weights import load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = 'Bone'
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones['Bone'])
    rule.deform = rule.tweak = True
    rule.bbone_segments = 8

    def generate(fast=False):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {'FINISHED'}, props.status_message
        return props.rig_object

    def pose():
        ctx.view_layer.update()
        return rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones

    def def_frame(bones, name, joint):
        pb = bones[name]
        return pb.matrix @ pb.bbone_segment_matrix(joint, rest=False)

    def transverse(m):
        return Vector((m.col[0].to_3d().length, m.col[2].to_3d().length))

    for subdivisions in (1, 3):
        for automatic in (False, True):
            rule.subdivide = subdivisions
            rule.smooth_bb_angle = automatic
            rig = generate()
            tweak = rig.pose.bones['Tweak-Bone.001']
            tweak.rotation_mode = 'XYZ'
            tweak.rotation_euler.x = .33
            left, right, *_ = addon.rig_deform_segment_map(rig)['Bone']
            end = rig.pose.bones[rig.data.bones[left].bbone_custom_handle_end.name]
            start = rig.pose.bones[rig.data.bones[right].bbone_custom_handle_start.name]

            def at_joint():
                bones = pose()
                return (transverse(def_frame(bones, left, rule.bbone_segments)),
                        transverse(def_frame(bones, right, 0)))

            before = at_joint()
            # Unit volume distinguishes exact local transfer from Average.
            tweak.scale = (1.3, 1, 1 / 1.3)
            bones = pose()
            for handle in (end, start):
                assert (bones[handle.name].matrix.to_scale() - tweak.scale).length < 1e-5
            for old, new in zip(before, at_joint()):
                assert (new - Vector((old.x * 1.3, old.y / 1.3))).length < 1e-5

            def curve_point():
                return def_frame(pose(), left, 5).translation.copy()

            before_ease = curve_point()
            tweak.scale.y = 1.4
            assert (curve_point() - before_ease).length > .001

            # Local tweaks on one BB remain available and multiply the Tweak scale.
            end.scale.x = 1.25
            assert abs(at_joint()[0].x - before[0].x * 1.3 * 1.25) < 1e-5
            assert abs(at_joint()[1].x - before[1].x * 1.3) < 1e-5
            if not automatic:
                continue

            # Simulate the 0.54.71 layout with a user constraint and animated scale.
            expected = at_joint()
            marker = addon.SUBDIVIDE_BB_SCALE_CONSTRAINT
            for handle in (end, start):
                handle.constraints.remove(handle.constraints[marker])
                handle.bone.inherit_scale = 'AVERAGE'
            user_constraint = end.constraints.new('LIMIT_SCALE')
            user_constraint.name = 'Manual scale adjustment'
            tweak.keyframe_insert('scale')
            action = rig.animation_data.action
            cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
            cache['subdivide_tangent_layout'] = 2
            rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
            ptr = end.bone.as_pointer()
            parent = end.parent.name
            assert generate(fast=True) == rig
            assert end.bone.as_pointer() == ptr and end.parent.name == parent
            assert rig.animation_data.action == action
            assert list(end.constraints) == [end.constraints[marker], user_constraint]
            assert all((a - b).length < 1e-5 for a, b in zip(expected, at_joint()))
            assert generate(fast=True) == rig
            assert list(end.constraints) == [end.constraints[marker], user_constraint]
            if subdivisions == 1:
                # Do not let the first test's scale animation bleed into the
                # unrelated Generate cases that follow.
                rig.animation_data.action = None

    addon.unregister()
    print('SUBDIVIDE_BB_LOCAL_SCALE_EASE_MANUAL_OFFSET_AND_FAST_MIGRATION_OK')


if __name__ == '__main__':
    main()
