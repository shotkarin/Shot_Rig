"""Fast refresh must not rebuild any bone, evaluate IK or redistribute skin."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta
import bpy

addon = load_addon()
meta = make_meta()
props = bpy.context.scene.shot_rig_props
addon.switch_stored_rig_context(props, meta_obj=meta)
addon.IS_UPDATING_RULE_DEPENDENCIES = True
rule = props.bone_rules.add()
rule.bone_name = 'Bone.001'
rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
rule.fk, rule.ik, rule.tweak, rule.target = True, True, True, False
rule.subdivide = 1
addon.IS_UPDATING_RULE_DEPENDENCIES = False
mesh_data = bpy.data.meshes.new('FastSkin')
mesh_data.from_pydata([(0, 0, .2), (0, 0, .8)], [], [])
mesh = bpy.data.objects.new('FastSkin', mesh_data)
bpy.context.scene.collection.objects.link(mesh)
mesh.modifiers.new('Skin', 'ARMATURE').object = meta
mesh.vertex_groups.new(name='Bone.001').add([0, 1], .75, 'REPLACE')
assert bpy.ops.shot_rig.generate() == {'FINISHED'}
rig = props.rig_object
rule = next(r for r in props.bone_rules if r.bone_name == 'Bone.001')
sizes = {
    'Root': .0004,
    'DEF-Bone.001.001': .0004,
    'ORG-Bone.001': .0008,
    'MCH-IKPOS-Bone.001': .0006,
    'FK-Bone.001': .001,
    'IK-Bone.001': .0011,
    'IK-Bone.001_Parent': .0011,
    'IK-Bone.003_Target': .0011,
}
for name, size in sizes.items():
    display_bone = rig.data.bones[name]
    assert abs(display_bone.bbone_x - size) < 1e-8, name
    assert abs(display_bone.bbone_z - size) < 1e-8, name
tweaks = [bone for bone in rig.data.bones if bone.name.startswith('Tweak')]
assert tweaks and all(abs(b.bbone_x - .0014) < 1e-8 and abs(b.bbone_z - .0014) < 1e-8 for b in tweaks)
bone = rig.pose.bones['FK-Bone.001']
bone.rotation_mode = 'XYZ'
bone.rotation_euler = (.1, .2, .3)
rig['FastProbe'] = .5
driver = rig.driver_add('["FastProbe"]').driver
driver.expression = '.5'
bpy.context.view_layer.update()
matrices = {pb.name: pb.matrix.copy() for pb in rig.pose.bones}
angles = [(pb.name, c.name, c.pole_angle) for pb in rig.pose.bones for c in pb.constraints if c.type == 'IK']
pointers = {b.name: b.as_pointer() for b in rig.data.bones}
weights = [[(g.group, g.weight) for g in v.groups] for v in mesh.data.vertices]
groups = [g.name for g in mesh.vertex_groups]
driver_pointer = rig.animation_data.drivers[0].as_pointer()

def forbidden(*args, **kwargs):
    raise AssertionError('Heavy build pipeline reached from fast Regenerate')

for name in ('iter_build_rig_from_meta', 'iter_calibrate_ik_pole_angle', 'collect_meta_bones',
             'redistribute_subdivide_weights', 'sync_generated_meta_weights',
             'refresh_pair_vertex_group_bindings'):
    setattr(addon, name, forbidden)
rule.fk_shape_uniform_scale = .83
rule.shape_collection = addon.WGT_COLLECTION_NAME
rule.fk_shape_object = 'WGT-Circle'
addon.switch_to_object_mode(bpy.context)
addon.select_active(bpy.context, meta)
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {'FINISHED'}
assert abs(bone.custom_shape_scale_xyz.x-.83) < 1e-6
assert pointers == {b.name: b.as_pointer() for b in rig.data.bones}
assert angles == [(pb.name, c.name, c.pole_angle) for pb in rig.pose.bones for c in pb.constraints if c.type == 'IK']
assert groups == [g.name for g in mesh.vertex_groups]
assert weights == [[(g.group, g.weight) for g in v.groups] for v in mesh.data.vertices]
assert rig.animation_data.drivers[0].as_pointer() == driver_pointer
bpy.context.view_layer.update()
delta = max(abs(pb.matrix[i][j]-matrices[pb.name][i][j]) for pb in rig.pose.bones for i in range(4) for j in range(4))
assert delta < 1e-5, delta
before = bone.custom_shape_scale_xyz.copy()
rule.preserve_generated_shapes = True
rule.fk_shape_uniform_scale = .21
addon.switch_to_object_mode(bpy.context)
addon.select_active(bpy.context, meta)
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {'FINISHED'}
assert (bone.custom_shape_scale_xyz-before).length < 1e-6
locks = {pb.name: (tuple(pb.lock_location), tuple(pb.lock_rotation), tuple(pb.lock_scale)) for pb in rig.pose.bones}
meta.pose.bones['Bone.002'].constraints.new('LIMIT_ROTATION').name = 'Fast Limit'
addon.switch_to_object_mode(bpy.context)
addon.select_active(bpy.context, meta)
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {'FINISHED'}
assert rig.pose.bones['FK-Bone.002'].constraints.get('Fast Limit')
assert not rig.pose.bones['IK-Bone.002'].constraints.get('Fast Limit')
assert locks == {pb.name: (tuple(pb.lock_location), tuple(pb.lock_rotation), tuple(pb.lock_scale)) for pb in rig.pose.bones}

# A mesh can acquire its first weights for an existing subdivided DEF chain.
# This creates only vertex groups and must not invoke the full build path.
new_skin = bpy.data.objects.new('NewFastSkin', mesh_data.copy())
bpy.context.scene.collection.objects.link(new_skin)
new_skin.vertex_groups.clear()
new_skin.modifiers.new('Skin', 'ARMATURE').object = meta
new_skin.vertex_groups.new(name=rule.bone_name).add([0], .6, 'REPLACE')
rule.subdivide_weights = True
addon.switch_to_object_mode(bpy.context)
addon.select_active(bpy.context, meta)
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {'FINISHED'}, props.status_message
assert set(new_skin.vertex_groups.keys()) == set(addon.rig_deform_segment_map(rig)[rule.bone_name])
assert abs(sum(item.weight for item in new_skin.data.vertices[0].groups) - .6) < 1e-6
assert not new_skin.data.vertices[1].groups
assert pointers == {b.name: b.as_pointer() for b in rig.data.bones}
addon.unregister()
print('FAST_SHAPES_KEEP_POSE_WEIGHTS_DRIVERS_BONE_IDENTITIES_AND_ZERO_IK_WORK_OK')
