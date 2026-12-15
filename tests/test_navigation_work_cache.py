"""View/pose/widget edits must not re-evaluate rest-statistics or reassign bones."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta
import bpy

addon = load_addon()
meta = make_meta()
props = bpy.context.scene.shot_rig_props
addon.switch_stored_rig_context(props, meta_obj=meta)
rule = props.bone_rules.add()
rule.bone_name = 'Bone.001'
rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
count = []
original = addon.preview_generation_statistics
def counted(*args):
    count.append(1)
    return original(*args)
addon.preview_generation_statistics = counted
first = addon.cached_preview_generation_statistics(meta, props.bone_rules)
assert len(count) == 1
rule.fk_shape_uniform_scale = .71
meta.pose.bones['Bone.001'].location.x = .1
assert addon.cached_preview_generation_statistics(meta, props.bone_rules) == first
assert len(count) == 1
rule.subdivide += 1
addon.cached_preview_generation_statistics(meta, props.bone_rules)
assert len(count) == 2
rule.local_enabled = False
assert addon.cached_preview_generation_statistics(meta, props.bone_rules)['def'] == 0
assert len(count) == 3
rule.local_enabled = True
assert bpy.ops.shot_rig.generate() == {'FINISHED'}
rig = props.rig_object
addon.update_ik_fk_collection_visibility(rig)
original_ensure = addon.ensure_bone_collection
def forbidden(*args, **kwargs):
    raise AssertionError('Unchanged visibility must not create/reconcile collections')
addon.ensure_bone_collection = forbidden
for bone in rig.data.bones:
    names = addon.generated_control_visibility_collections(bone)
    if names:
        visible = addon.generated_control_bone_is_visible(bone)
        addon.set_generated_control_bone_visible(bone, visible)
addon.ensure_bone_collection = original_ensure
addon.shot_rig_undo_pre(None)
assert not addon.STATISTICS_DRAW_CACHE
addon.shot_rig_resume_after_undo()
addon.unregister()
print('NAVIGATION_CACHES_INVALIDATE_REST_INPUTS_ONLY_AND_VISIBILITY_MEMBERSHIP_IS_IDEMPOTENT_OK')
