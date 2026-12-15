"""Cooperative steps, API compatibility, cache gates and failure cleanup."""
import importlib.util
from pathlib import Path
import bpy


def main():
    path = Path(__file__).with_name('test_generated_system_ui.py')
    spec = importlib.util.spec_from_file_location('progress_fixture', path)
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    addon = fixture.load_addon()
    meta = fixture.make_meta()
    props = bpy.context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = 'Bone.001'
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.fk, rule.ik, rule.target, rule.spline_ik = True, True, False, False
    addon.IS_UPDATING_RULE_DEPENDENCIES = False
    records = []
    original_update = addon.update_generation_progress

    def record(context, step):
        records.append(dict(step))
        return original_update(context, step)

    addon.update_generation_progress = record
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {'CANCELLED'}
    assert not addon.generation_running() and addon.GENERATION_PROGRESS['fraction'] < 1
    for fast in (False, True):
        records.clear()
        addon.switch_to_object_mode(bpy.context)
        addon.select_active(bpy.context, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {'FINISHED'}
        assert not addon.generation_running()
        assert addon.GENERATION_PROGRESS['fraction'] == 1
        assert addon.GENERATION_PROGRESS['operator'] is None
        fractions = [step['fraction'] for step in records]
        assert fractions == sorted(fractions), fractions
        assert len(set(fractions)) > 20
        samples = [step for step in records if step['detail'].startswith('Angle sample')]
        assert len(samples) == (0 if fast else 49), len(samples)
        if samples:
            assert len({step['fraction'] for step in samples}) == 49
        assert props.rig_object.pose.bones.get('FK-Bone.001')
    # Saving reads blend values back; it must not reapply all IK/visibility
    # constraints per rule (a multi-second UI stall on production rigs).
    calls = []
    original_apply = addon.apply_ik_fk_blend
    addon.apply_ik_fk_blend = lambda context, item: calls.append(item.bone_name)
    rule.ik_fk_blend = .8
    assert calls == ['Bone.001']
    calls.clear()
    rig = props.rig_object
    rig[addon.ik_fk_property_key(rule)] = .37
    assert addon.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    assert abs(rule.ik_fk_blend-.37) < 1e-6
    assert not calls and not addon.IS_UPDATING_RULE_DEPENDENCIES
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    addon.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    assert addon.IS_UPDATING_RULE_DEPENDENCIES
    addon.IS_UPDATING_RULE_DEPENDENCIES = False
    addon.apply_ik_fk_blend = original_apply
    original_build = addon.iter_build_rig_from_meta

    def failing_build(*args, **kwargs):
        yield addon.generation_step(.3, 'Injected failure test')
        raise RuntimeError('Injected failure test')

    addon.iter_build_rig_from_meta = failing_build
    addon.switch_to_object_mode(bpy.context)
    addon.select_active(bpy.context, meta)
    assert bpy.ops.shot_rig.generate() == {'CANCELLED'}
    assert 'Injected failure test' in props.status_message
    assert not props.messages_collapsed
    assert not addon.generation_running()
    assert addon.GENERATION_PROGRESS['fraction'] < 1
    assert addon.GENERATION_PROGRESS['operator'] is None
    assert addon.SHOTRIG_OT_generate.poll(bpy.context)
    addon.iter_build_rig_from_meta = original_build
    addon.unregister()
    print('GENERATION_STEPS_MONOTONIC_IK_SAMPLES_CACHE_AND_ERROR_CLEANUP_OK')


if __name__ == '__main__':
    main()
