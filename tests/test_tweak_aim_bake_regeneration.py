"""Aim + rotation offsets survive visual baking and managed driver rebuilds."""
import importlib.util
from pathlib import Path
import bpy


def main():
    path = Path(__file__).with_name('test_subdivide_weights.py')
    spec = importlib.util.spec_from_file_location('aim_bake_fixture', path)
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
    rig = fixture.build(addon, meta, rule)
    addon.ensure_rig_pair_identity(meta, rig)
    addon.save_bone_rules_to_meta(props, meta, force=True)
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    addon.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    name = 'Tweak-Bone.001'
    control = rig.pose.bones[name]
    control.rotation_mode = 'XYZ'
    for frame in (1, 2):
        bpy.context.scene.frame_set(frame)
        control.location = (.12*frame, .05, -.03*frame)
        control.rotation_euler = (.2*frame, .1, -.3)
        control.keyframe_insert('location')
        control.keyframe_insert('rotation_euler')

    def matrix():
        bpy.context.view_layer.update()
        return rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones[name].matrix.copy()

    before = {}
    for frame in (1, 2):
        bpy.context.scene.frame_set(frame)
        before[frame] = matrix()
    for bone in rig.pose.bones:
        bone.select = bone.name == name
    rig.data.bones.active = rig.data.bones[name]
    rig.shot_rig_retarget_only_selected = True
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 1, 2
    rig.shot_rig_retarget_bake_location = True
    rig.shot_rig_retarget_bake_rotation = True
    rig.shot_rig_retarget_bake_scale = True
    rig.shot_rig_retarget_bake_properties = False
    assert bpy.ops.shot_rig.bake_control_group(control_group='TWEAK') == {'FINISHED'}
    for frame in (1, 2):
        bpy.context.scene.frame_set(frame)
        actual = matrix()
        error = max(abs(actual[r][c]-before[frame][r][c]) for r in range(4) for c in range(4))
        assert error < 1e-5, (frame, error)
    rig['custom_driver_test'] = 0.0
    rig.driver_add('["custom_driver_test"]').driver.expression = '1'
    for _ in range(3):
        rig = fixture.build(addon, meta, props.bone_rules[0], existing_rig=rig)
        bpy.context.view_layer.update()
        aim_bones = [b for b in rig.pose.bones if b.bone.get('shot_rig_tweak_aim')]
        point_bones = [b for b in rig.pose.bones if b.bone.get('shot_rig_tweak_position')]
        paths = {b.path_from_id('location') for b in (*aim_bones, *point_bones)}
        drivers = [f for f in rig.animation_data.drivers if f.data_path in paths]
        assert len(aim_bones) == len(point_bones) == 2
        assert len(drivers) == len(point_bones)*3 == 6
        assert {f.data_path for f in drivers} == {b.path_from_id('location') for b in point_bones}
        assert all(f.driver.is_valid for f in drivers)
        assert rig.animation_data.drivers.find('["custom_driver_test"]') is not None
    del control, aim_bones, drivers
    props.bone_rules[0].subdivide = 0
    rig = fixture.build(addon, meta, props.bone_rules[0], existing_rig=rig)
    assert not any(f.data_path in paths for f in rig.animation_data.drivers)
    assert rig.animation_data.drivers.find('["custom_driver_test"]') is not None
    addon.unregister()
    print('TWEAK_AIM_VISUAL_BAKE_REGENERATE_DRIVER_CLEANUP_OK')


if __name__ == '__main__':
    main()
