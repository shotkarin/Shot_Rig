"""Check vertex coordinates, not just normalization, against unsplit skinning."""
import importlib.util
from pathlib import Path

import bpy


def main():
    path = Path(__file__).with_name('test_subdivide_weights.py')
    spec = importlib.util.spec_from_file_location('skin_equivalence_fixture', path)
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    addon = fixture.load_addon()
    meta = fixture.make_meta()
    bpy.ops.object.mode_set(mode='EDIT')
    other = meta.data.edit_bones.new('Other')
    other.head, other.tail = (1, 0, 0), (1, 0, 3)
    bpy.ops.object.mode_set(mode='OBJECT')
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    for name in ('Bone', 'Other'):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.deform = True
        rule.fk = True
        rule.subdivide = 3 if name == 'Bone' else 0
    data = bpy.data.meshes.new('Volume_Data')
    data.from_pydata([(x, y, z/4) for z in range(13) for x,y in ((-.2,-.1),(.2,-.1),(.2,.1),(-.2,.1))], [], [])
    skin = bpy.data.objects.new('Volume', data)
    bpy.context.scene.collection.objects.link(skin)
    modifier = skin.modifiers.new('Armature', 'ARMATURE')
    modifier.object = meta
    expected = []
    source = skin.vertex_groups.new(name='Bone')
    other = skin.vertex_groups.new(name='Other')
    mask = skin.vertex_groups.new(name='User Mask')
    for vertex in data.vertices:
        weight = .2 + .6 * vertex.co.z/3
        source.add([vertex.index], weight, 'REPLACE')
        other.add([vertex.index], 1-weight, 'REPLACE')
        mask.add([vertex.index], .17, 'REPLACE')
        expected.append(weight)
    rig = addon.build_rig_from_meta(bpy.context, meta, 'RIG-Volume', props.bone_rules)
    for name, rotation in (('Bone', (.45, .1, -.3)), ('Other', (-.2, -.1, .25))):
        for obj, bone_name in ((meta, name), (rig, 'FK-' + name)):
            bone = obj.pose.bones[bone_name]
            bone.rotation_mode = 'XYZ'
            bone.rotation_euler = rotation

    def positions():
        bpy.context.view_layer.update()
        evaluated = skin.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return [v.co.copy() for v in evaluated.data.vertices]

    # Compare ordinary linear skinning and Preserve Volume on the same pose.
    reference = {}
    for preserve in (False, True):
        modifier.use_deform_preserve_volume = preserve
        reference[preserve] = positions()
    addon.redistribute_subdivide_weights(meta, rig, props.bone_rules)
    addon.rebind_meshes_to_rig(meta, rig, ['Other'])
    modifier.object = rig
    segments = addon.rig_deform_segment_map(rig)['Bone']
    arrays = [fixture.weights(skin, name) for name in segments]
    assert max(abs(sum(values)-weight) for values, weight in zip(zip(*arrays), expected)) < 1e-6
    assert max(abs(w-(1-weight)) for w,weight in zip(fixture.weights(skin,'DEF-Other'),expected)) < 1e-6
    assert all(abs(w-.17)<1e-6 for w in fixture.weights(skin,'User Mask'))
    for preserve in (False, True):
        modifier.use_deform_preserve_volume = preserve
        actual = positions()
        error = max((a-b).length for a,b in zip(actual, reference[preserve]))
        assert error < 1e-5, (preserve, error)
        print('DEFORMATION_MAX_ERROR', preserve, error)
    addon.unregister()
    print('SUBDIVIDE_POSED_SKIN_LINEAR_AND_PRESERVE_VOLUME_EQUIVALENT')


if __name__ == '__main__':
    main()
