"""Offset/aim frames must work for downward, sideways and oblique META bones."""
import importlib.util
from pathlib import Path
import bpy


def main():
    path = Path(__file__).with_name('test_subdivide_weights.py')
    spec = importlib.util.spec_from_file_location('aim_direction_fixture', path)
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    addon = fixture.load_addon()
    meta = fixture.make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rule = props.bone_rules.add()
    rule.bone_name = 'Bone'
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones['Bone'])
    rule.deform, rule.tweak, rule.subdivide = True, True, 2
    rig = None
    for direction in ((0,0,3), (0,0,-3), (2,.4,-2), (-1,2,.1), (0,3,0), (0,-3,0)):
        addon.switch_to_object_mode(bpy.context)
        addon.select_active(bpy.context, meta)
        bpy.ops.object.mode_set(mode='EDIT')
        meta.data.edit_bones['Bone'].tail = direction
        meta.data.edit_bones['Bone'].roll = .25
        bpy.ops.object.mode_set(mode='OBJECT')
        rig = fixture.build(addon, meta, rule, existing_rig=rig)
        control = rig.pose.bones['Tweak-Bone.001']
        base = control.parent
        aim = rig.pose.bones[control.bone['shot_rig_tweak_aim_target']]
        for node in (control, aim):
            assert max(abs(node.bone.matrix_local[r][c]-base.bone.matrix_local[r][c])
                       for r in range(4) for c in range(4)) < 1e-5, (direction, node.name)
        control.location = (.2,-.04,.11)
        control.rotation_mode = 'XYZ'
        control.rotation_euler = (0,0,0)
        bpy.context.view_layer.update()
        bones = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones
        point = bones[control.name].head
        vector = ((point - bones['TweakS-Bone'].head).normalized()
                  + (bones['Tweak-Bone.002'].head - point).normalized())
        assert bones[control.name].matrix.col[1].to_3d().normalized().dot(vector.normalized()) > 1-1e-6, direction
        assert (bones[control.name].head-bones[aim.name].head).length < 1e-6, direction
        before = bones[control.name].matrix.copy()
        control.rotation_euler = (.4,.3,.2)
        bpy.context.view_layer.update()
        actual = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones[control.name].matrix
        assert (actual.translation-before.translation).length < 1e-6, direction
        assert actual.to_quaternion().rotation_difference(before.to_quaternion()).angle > .1
    addon.unregister()
    print('TWEAK_AIM_ALL_DIRECTIONS_REST_FRAMES_OFFSET_ROTATION_OK')


if __name__ == '__main__':
    main()
