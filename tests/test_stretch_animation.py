"""Verify IK Stretch switches the actual solver, both keyed and auto-keyed."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    scene = ctx.scene
    meta = make_meta()
    props = scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.ik = rule.fk = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx,rig)
    bpy.ops.object.mode_set(mode="POSE")
    rule = props.bone_rules[0]
    addon.set_ik_fk_value_unkeyed(ctx, rig, rule, 1.)
    target = rig.pose.bones["IK-Bone.003_Target"]
    offset = target.matrix.copy()
    offset.translation += (offset.translation - rig.pose.bones["IK-Bone.001_Parent"].head).normalized() * 1.0
    target.matrix = offset
    key = addon.stretch_property_key(rule)
    scene.frame_set(1)
    assert bpy.ops.shot_rig.key_controls() == {'FINISHED'}
    scene.tool_settings.use_keyframe_insert_auto = True
    for f in (5,10):
        scene.frame_set(f)
        assert bpy.ops.shot_rig.toggle_stretch(rule_index=0) == {'FINISHED'}, props.status_message
    scene.tool_settings.use_keyframe_insert_auto = False
    ad = rig.animation_data
    curve, = [fc for fc in addon.iter_action_fcurves(ad.action, ad.action_slot) if fc.data_path == addon.id_property_path(key)]
    print("STRETCH KEYS",[(tuple(p.co),p.interpolation) for p in curve.keyframe_points],flush=True)
    for f in (1,4,5,9,10,6,2):
        scene.frame_set(f)
        ev=rig.evaluated_get(ctx.evaluated_depsgraph_get())
        enabled=5<=f<10
        scale=ev.pose.bones['ORG-Bone.001'].matrix.to_scale().y
        print("STRETCH",f,ev[key],ev.pose.bones["IK-Bone.001"].ik_stretch,scale,flush=True)
        assert bool(ev[key]) == enabled
        assert abs(ev.pose.bones["IK-Bone.001"].ik_stretch-(.05 if enabled else 0)) < 1e-6
        assert (scale > 1.05) == enabled
    addon.unregister()
    print("STRETCH_ANIMATION_OK")


if __name__ == "__main__":
    main()
