"""Native secondary tweak interpolation, local offsets and rest deformation."""
import importlib.util
from pathlib import Path

import bpy
from mathutils import Vector


def main():
    path = Path(__file__).with_name('test_subdivide_weights.py')
    spec = importlib.util.spec_from_file_location('interpolation_fixture', path)
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    addon = fixture.load_addon()
    meta = fixture.make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rule = props.bone_rules.add()
    rule.bone_name = 'Bone'
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones['Bone'])
    rule.deform = True
    rule.tweak = True
    rule.subdivide = 3
    rule.bbone_segments = 4
    rule.bb_handles = True
    rig = fixture.build(addon, meta, rule)
    start, end = 'TweakS-Bone', 'TweakE-Bone'
    mids = [f'Tweak-Bone.{i:03d}' for i in range(1, 4)]
    assert all(rig.data.bones[name].inherit_scale == 'AVERAGE' for name in (start, end))
    assert all(rig.data.bones[name].inherit_scale == 'FULL' for name in mids)

    def matrices():
        bpy.context.view_layer.update()
        evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return {b.name: b.matrix.copy() for b in evaluated.pose.bones}

    before = matrices()
    for name in mids:
        assert [c.type for c in rig.pose.bones[name].constraints] == ['COPY_ROTATION']
        assert rig.pose.bones[name].constraints[0].mix_mode == 'BEFORE'
        assert not any(rig.pose.bones[name].lock_rotation)
        carrier = rig.pose.bones[name].parent
        aim = rig.pose.bones[rig.pose.bones[name].bone['shot_rig_tweak_aim_target']]
        assert not carrier.bone.use_deform and not aim.bone.use_deform
        assert [c.type for c in aim.constraints] == ['DAMPED_TRACK', 'DAMPED_TRACK']
        assert [c.type for c in carrier.constraints] == ['COPY_LOCATION', 'COPY_LOCATION', 'COPY_SCALE', 'COPY_SCALE']
        assert aim.parent.bone.get('shot_rig_tweak_position') and aim.parent.parent == carrier
        assert carrier.parent.name.startswith('ORG-')

    def assert_aim(state):
        chain = (start, *mids, end)
        for index, name in enumerate(mids, 1):
            carrier_name = rig.pose.bones[name].bone['shot_rig_tweak_aim_target']
            point = state[carrier_name].translation
            direction = ((point - state[chain[index - 1]].translation).normalized()
                         + (state[chain[index + 1]].translation - point).normalized())
            axis = state[carrier_name].to_3x3() @ Vector((0, 1, 0))
            assert axis.normalized().dot(direction.normalized()) > 1-1e-6, name
            assert (state[name].translation-state[carrier_name].translation).length < 1e-6

    assert_aim(before)
    # Primary rotation is deliberately not interpolated, including its roll.
    for endpoint in (start, end):
        control = rig.pose.bones[endpoint]
        control.rotation_mode = 'XYZ'
        for rotation in ((.7, 0, 0), (0, .8, 0), (0, 0, -.9), (.3, .6, -.4)):
            control.rotation_euler = rotation
            rotated = matrices()
            for name in mids:
                error = max(abs(rotated[name][r][c]-before[name][r][c])
                            for r in range(4) for c in range(4))
                assert error < 1e-5, (endpoint, name, error)
            assert_aim(rotated)
        control.rotation_euler = (0, 0, 0)
    for name, matrix in before.items():
        if name.startswith('DEF-'):
            assert (matrix.translation - rig.data.bones[name].matrix_local.translation).length < 1e-6
    rig.pose.bones[start].location.x = .08
    moved = matrices()
    start_delta = moved[start].translation - before[start].translation
    assert (moved[end].translation-before[end].translation).length < 1e-6
    for index, name in enumerate(mids, 1):
        expected = start_delta * (1 - index / 4)
        assert ((moved[name].translation-before[name].translation)-expected).length < 1e-6, name
    assert_aim(moved)
    # Translate both endpoints equally: every secondary follows that translation.
    rig.pose.bones[end].location.x = .08
    moved = matrices()
    for name in mids:
        assert ((moved[name].translation-before[name].translation)-Vector((.08, 0, 0))).length < 1e-6
    # Secondary remains editable, rather than having constraints on its channels.
    middle = rig.pose.bones[mids[1]]
    middle.location.z += .03
    moved_offset = matrices()
    assert (moved_offset[middle.name].translation-moved[middle.name].translation).length > .029
    assert (moved_offset[start].translation-moved[start].translation).length < 1e-6
    assert (moved_offset[end].translation-moved[end].translation).length < 1e-6
    assert_aim(moved_offset)
    # Moving the middle point changes its neighbours' tangents too. Their
    # positions stay put; a symmetric bend still has a centred tangent.
    neighbour = mids[0]
    assert (moved_offset[neighbour].translation - moved[neighbour].translation).length < 1e-6
    assert moved[neighbour].to_quaternion().rotation_difference(
        moved_offset[neighbour].to_quaternion()).angle > .005
    # Rotation is applied after carrier aim, in every local axis. It must not
    # move either primary tweak or change the structural bone parenting.
    parents = {b.name: b.parent.name if b.parent else '' for b in rig.pose.bones}
    middle.rotation_mode = 'XYZ'
    for rotation in ((.6, 0, 0), (0, .7, 0), (0, 0, -.5), (.2, .3, -.4)):
        middle.rotation_euler = rotation
        rotated = matrices()
        parent = middle.parent
        aim = rig.pose.bones[middle.bone['shot_rig_tweak_aim_target']]
        expected = (rotated[aim.name] @ aim.bone.matrix_local.inverted_safe()
                    @ middle.bone.matrix_local @ middle.matrix_basis)
        expected.translation = rotated[aim.name].translation
        assert max(abs(rotated[middle.name][r][c]-expected[r][c])
                   for r in range(4) for c in range(4)) < 1e-5
        assert rotated[middle.name].to_quaternion().rotation_difference(
            moved_offset[middle.name].to_quaternion()).angle > .1
        for name in (start, end, parent.name):
            assert max(abs(rotated[name][r][c]-moved_offset[name][r][c])
                       for r in range(4) for c in range(4)) < 1e-5, name
        assert_aim(rotated)
        handles = [b for b in rig.pose.bones if b.name.startswith(('BBSH-', 'BBEH-'))
                   and any(getattr(c, 'subtarget', '') == middle.name and c.type == 'COPY_ROTATION'
                           for c in b.constraints)]
        assert handles
        assert all(rotated[b.name].to_quaternion().rotation_difference(
            moved_offset[b.name].to_quaternion()).angle > .1 for b in handles)
    assert parents == {b.name: b.parent.name if b.parent else '' for b in rig.pose.bones}
    middle.rotation_euler = (0, 0, 0)
    # Scale is still interpolated, independently of the endpoints' rotations.
    middle.location = (0, 0, 0)
    rig.pose.bones[start].scale = (1.4, .8, 1.2)
    rig.pose.bones[end].scale = (.7, 1.3, 1.1)
    scaled = matrices()
    for index, name in enumerate(mids, 1):
        factor = index / 4
        expected = Vector((1.4, .8, 1.2)).lerp(Vector((.7, 1.3, 1.1)), factor)
        assert (scaled[name].to_scale()-expected).length < 1e-5, (name, scaled[name].to_scale(), expected)
    assert_aim(scaled)
    middle.location = (.11, -.03, .07)
    assert_aim(matrices())
    for bone in rig.pose.bones:
        bone.select = bone == middle
    rig.data.bones.active = middle.bone
    before_g = matrices()[middle.name].translation
    assert bpy.ops.transform.translate(value=(.1, 0, 0), orient_type='GLOBAL') == {'FINISHED'}
    after_g = matrices()[middle.name].translation
    assert ((after_g-before_g)-Vector((.1, 0, 0))).length < 1e-5
    assert_aim(matrices())
    addon.unregister()
    print('TWEAK_LOCATION_SCALE_NO_ROTATION_DAMPED_AIM_AND_OFFSETS_OK')


if __name__ == '__main__':
    main()
