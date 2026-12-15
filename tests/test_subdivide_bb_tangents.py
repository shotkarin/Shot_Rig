"""Verify native DEF tangent continuity and manual rotation on Subdivide joints."""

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
    rule.bbone_segments = 5

    def generate(fast=False):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        return bpy.ops.shot_rig.generate(reuse_ik_angles=fast)

    def axis(matrix):
        return (matrix.to_3x3() @ Vector((0, 1, 0))).normalized()

    for subdivisions in (1, 3):
        for automatic in (False, True):
            rule.subdivide = subdivisions
            rule.smooth_bb_angle = automatic
            assert generate() == {'FINISHED'}, props.status_message
            rig = props.rig_object
            assert 'Tweak-Bone.001' in rig.pose.bones
            middle_index = (subdivisions + 1) // 2
            middle = rig.pose.bones[f'Tweak-Bone.{middle_index:03d}']
            middle.rotation_mode = 'XYZ'
            middle.location = (.28, 0, -.19)
            names = addon.rig_deform_segment_map(rig)['Bone']

            def evaluated_tangent():
                ctx.view_layer.update()
                bones = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
                left, right = bones[names[middle_index - 1]], bones[names[middle_index]]
                incoming = axis(left.matrix @ left.bbone_segment_matrix(5, rest=False))
                outgoing = axis(right.matrix @ right.bbone_segment_matrix(0, rest=False))
                tweak = axis(bones[middle.name].matrix)
                assert (incoming - outgoing).length < 1e-5, (subdivisions, automatic, incoming, outgoing)
                assert (incoming - tweak).length < 1e-5
                return tweak

            tangent = evaluated_tangent()
            assert (tangent - Vector((0, 0, 1))).length < 1e-5
            middle.rotation_euler = (.4, .18, -.12)
            assert evaluated_tangent().angle(tangent) > .3

    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    assert generate(fast=True) == {'FINISHED'}, props.status_message
    del cache['subdivide_tangent_layout']
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    assert generate(fast=True) == {'CANCELLED'}
    assert 'Subdivide Tweak tangents need new helper bones' in props.status_message

    # A bent FK joint must spread the curve to the newly subdivided points.
    # Leaving those points on the META chords passes the tangent continuity
    # assertions above but still produces a pinched corner between sources.
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    bpy.ops.object.mode_set(mode='EDIT')
    parent = meta.data.edit_bones['Bone']
    child = meta.data.edit_bones.new('Elbow')
    child.head, child.tail = parent.tail, parent.tail + Vector((0, 0, 3))
    child.parent = parent
    child.use_connect = True
    bpy.ops.object.mode_set(mode='OBJECT')
    rule.fk = rule.include_children = True
    rule.subdivide = 1
    assert generate() == {'FINISHED'}, props.status_message
    rig = props.rig_object
    fk = rig.pose.bones['FK-Elbow']
    fk.rotation_mode = 'XYZ'
    fk.rotation_euler.x = 1.25
    ctx.view_layer.update()
    bones = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
    mids = {b.name for b in bones if b.bone.get('shot_rig_subdivide_curve')}
    assert len(mids) == 2, mids
    names = addon.rig_deform_segment_map(rig)
    for source in ('Bone', 'Elbow'):
        left, right = (bones[name] for name in names[source])
        mid = bones[left.bone.bbone_custom_handle_end.parent.name]
        assert mid.name in mids
        assert mid.parent.constraints['Tweak Curve Sample'].use_bbone_shape
        a = left.head
        b = right.tail
        assert (mid.head - a).cross((b - a).normalized()).length > .05, source
        incoming = axis(left.matrix @ left.bbone_segment_matrix(5, rest=False))
        outgoing = axis(right.matrix @ right.bbone_segment_matrix(0, rest=False))
        assert (incoming - outgoing).length < 1e-5, source
        assert (incoming - axis(mid.matrix)).length < 1e-5, source
    assert generate(fast=True) == {'FINISHED'}, props.status_message
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    cache['subdivide_tangent_layout'] = 1
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    assert generate(fast=True) == {'CANCELLED'}
    assert 'Subdivide Tweak tangents need new helper bones' in props.status_message
    addon.unregister()
    print('SUBDIVIDE_BB_CENTRED_TANGENT_MANUAL_ROTATION_AND_FAST_GUARD_OK')


if __name__ == '__main__':
    main()
