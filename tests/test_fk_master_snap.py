"""Visual FK matching must compensate additive Master constraints."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy
from mathutils import Matrix

spec = importlib.util.spec_from_file_location(
    'fk_master_test', Path(__file__).resolve().parents[1] / 'shotrig' / '__init__.py'
)
addon = load_source_module(spec)
data = bpy.data.armatures.new('MasterTest')
rig = bpy.data.objects.new('MasterTest', data)
bpy.context.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
parent = None
for i in range(3):
    bone = data.edit_bones.new(f'FK-Finger{i}')
    bone.head = (0, i, 0)
    bone.tail = (0, i + 1, 0)
    bone.parent = parent
    bone['shot_rig_connected_fk'] = i > 0
    parent = bone
master = data.edit_bones.new('CTRL-Master')
master.head = (1, 0, 0)
master.tail = (1, 1, 0)
bpy.ops.object.mode_set(mode='POSE')
master = rig.pose.bones['CTRL-Master']
master.rotation_mode = 'XYZ'
master.rotation_euler.x = 0.4
master.scale.y = 0.8
for i in range(3):
    pb = rig.pose.bones[f'FK-Finger{i}']
    pb.lock_location = (i > 0,) * 3
    pb.rotation_mode = 'XYZ'
    pb.rotation_euler.z = 0.1 * (i + 1)
    constraint = pb.constraints.new('COPY_ROTATION')
    constraint.target = rig
    constraint.subtarget = master.name
    constraint.target_space = 'LOCAL'
    constraint.owner_space = 'LOCAL'
    constraint.mix_mode = 'ADD'
bpy.context.view_layer.update()
desired = {f'ORG-Finger{i}': rig.pose.bones[f'FK-Finger{i}'].matrix.copy() for i in range(3)}
for i in range(3):
    rig.pose.bones[f'FK-Finger{i}'].matrix_basis = Matrix.Identity(4)
addon.snap_fk_chain_to_matrices(bpy.context, rig, [f'Finger{i}' for i in range(3)], desired)
for i in range(3):
    pb = rig.pose.bones[f'FK-Finger{i}']
    distance, angle = addon.pose_matrix_delta(pb.matrix, desired[f'ORG-Finger{i}'])
    assert distance < 1e-5 and angle < 0.001, (i, distance, angle)
    if i:
        assert pb.location.length < 1e-6
print('FK_MASTER_SNAP_OK')
