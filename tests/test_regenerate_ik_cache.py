import sys
import json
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
rule.enabled = rule.include_children = rule.fk = rule.ik = True
rule.target = rule.spline_ik = False
addon.IS_UPDATING_RULE_DEPENDENCIES = False

def generate(fast):
    addon.switch_to_object_mode(bpy.context)
    addon.select_active(bpy.context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {'FINISHED'}
    return props.rig_object

assert not addon.rig_has_ik_calibration_cache(props.rig_object)
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {'CANCELLED'}
rig = generate(False)
assert 'Generate RIG time:' in props.status_message
assert addon.rig_has_ik_calibration_cache(rig)
assert rig['shot_rig_ik_cache_calculated'] > 0
count = rig['shot_rig_ik_cache_calculated']
rig = generate(False)
assert rig['shot_rig_ik_cache_reused'] == count
assert rig['shot_rig_ik_cache_calculated'] == 0
rig = generate(True)
assert 'Regenerate RIG time:' in props.status_message
assert rig['shot_rig_ik_cache_reused'] == count
assert rig['shot_rig_ik_cache_calculated'] == 0
# Changing a META constraint still transfers it to FK on the fast path.
con = meta.pose.bones['Bone.001'].constraints.new('LIMIT_ROTATION')
con.name = 'User Limit'
con.use_limit_x = True
con.max_x = 0.42
rig = generate(True)
assert abs(rig.pose.bones['FK-Bone.001'].constraints['User Limit'].max_x - 0.42) < 1e-6
rig = generate(False)
assert rig['shot_rig_ik_cache_reused'] + rig['shot_rig_ik_cache_calculated'] == count
# Even a finite stale angle with a matching key must fail solution validation.
cache = json.loads(rig['shot_rig_ik_angle_cache'])
for entry in cache.values():
    entry['angle'] += .2 if entry['angle'] <= 0 else -.2
rig['shot_rig_ik_angle_cache'] = json.dumps(cache)
rig = generate(False)
assert rig['shot_rig_ik_cache_reused'] == 0
assert rig['shot_rig_ik_cache_calculated'] == count
addon.switch_to_object_mode(bpy.context)
addon.select_active(bpy.context, meta)
bpy.ops.object.mode_set(mode='EDIT')
meta.data.edit_bones['Bone.001'].roll += 0.1
bpy.ops.object.mode_set(mode='OBJECT')
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {'CANCELLED'}
assert 'Use Generate RIG' in props.status_message
rig = generate(False)
assert rig['shot_rig_ik_cache_calculated'] == count
addon.unregister()
print('REGENERATE_IK_CACHE_OK')
