"""Bake animated IK and mixed frames to FK without changing the source Action."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_three_system_visibility import make_chain


def main():
    addon = load_addon()
    ctx = bpy.context
    scene = ctx.scene
    meta = make_chain()
    props = scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for side in ('L', 'R'):
        rule = props.bone_rules.add()
        rule.bone_name = f'Upper.{side}'
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
        rule.fk = rule.ik = rule.deform = rule.tweak = True
        rule.bbone_segments = 4
        rule.spline_ik = False
        rule.include_children = True
    assert bpy.ops.shot_rig.generate() == {'FINISHED'}, props.status_message
    rig = props.rig_object
    names = tuple(b.name for b in rig.data.bones if b.use_deform or b.name.startswith('ORG-'))
    rules = {r.bone_name[-1]: r for r in props.bone_rules}
    keys = {side: addon.ik_fk_property_key(rule) for side, rule in rules.items()}
    for side, rule in rules.items():
        rig[keys[side]] = 1.0
        rig[addon.stretch_property_key(rule)] = True
        target = rig.pose.bones[f'IK-End_Target.{side}']
        for frame, x in ((1, .08), (4, -.22), (9, .11), (12, -.04)):
            target.location = (x, .36 + .05 * frame, x * .33)
            target.keyframe_insert('location', frame=frame)
    # The right leg stays IK for every frame; the left leg includes an
    # animated system property and a genuinely mixed frame.
    for frame, blend in ((1, 1.0), (4, 1.0), (6, .35), (9, 1.0), (12, 1.0)):
        rig[keys['L']] = blend
        rig.keyframe_insert(addon.id_property_data_path(keys['L']), frame=frame)
    original = rig.animation_data.action
    slot = rig.animation_data.action_slot
    original_curves = {f.data_path for f in addon.iter_action_fcurves(original, slot)}

    def pose_at(frame):
        scene.frame_set(frame)
        return addon.evaluated_pose_matrices(ctx, rig, names)

    before = {frame: pose_at(frame) for frame in range(1, 13)}
    assert (before[4]['DEF-Lower.L'].translation - before[9]['DEF-Lower.L'].translation).length > .03
    scene.frame_set(5, subframe=.25)
    rig.shot_rig_retarget_only_selected = True
    rig.shot_rig_retarget_bake_properties = False
    rig.shot_rig_retarget_bake_scale = False
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 3, 10
    for bone in rig.pose.bones:
        bone.select = bone.name == 'IK-End_Target.L'
    addon.switch_to_object_mode(ctx)
    assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system='FK') == {'FINISHED'}, props.status_message
    assert ctx.mode == 'OBJECT' and scene.frame_current == 5 and scene.frame_subframe == .25
    assert rig.animation_data.action != original and original.use_fake_user
    assert {f.data_path for f in addon.iter_action_fcurves(original, slot)} == original_curves
    curves = {(f.data_path, f.array_index): f for f in addon.iter_action_fcurves(rig.animation_data.action, rig.animation_data.action_slot)}
    assert not any('FK-' in path and '.R"' in path for path, _ in curves)
    assert not any(keys['R'] in path for path, _ in curves)
    assert (rig.pose.bones['FK-Upper.L'].path_from_id('scale'), 1) in curves
    assert (rig.pose.bones['FK-Upper.L'].path_from_id('scale'), 0) not in curves
    for frame in range(1, 13):
        after = pose_at(frame)
        assert rig[keys['R']] == 1.0
        expected = 0.0 if 3 <= frame <= 10 else 1.0
        assert abs(rig[keys['L']] - expected) < 1e-6, (frame, rig[keys['L']])
        for name in names:
            err = max(abs(a - b) for row_a, row_b in zip(before[frame][name], after[name]) for a, b in zip(row_a, row_b))
            # Only the internal ORG transforms may differ: the shared joint
            # must reproduce the visible DEF pose even on mixed frames.
            mixed = 5 <= frame <= 8 and name.endswith('.L') and name.startswith('ORG-')
            assert err < (.01 if mixed else 2e-5), (frame, name, err, props.status_message)
    assert props.status_severity == 'INFO'

    # This side has no FK/IK switch F-Curve. Verify it stays animated even
    # though inserting the first destination FK switch creates the curve.
    for bone in rig.pose.bones:
        bone.select = bone.name == 'IK-End_Target.R'
    assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system='FK') == {'FINISHED'}, props.status_message
    for frame in range(1, 13):
        after = pose_at(frame)
        assert rig[keys['R']] == (0.0 if 3 <= frame <= 10 else 1.0)
        for name in (name for name in names if name.endswith('.R')):
            assert max(abs(a - b) for A, B in zip(before[frame][name], after[name]) for a, b in zip(A, B)) < 2e-5

    # Rebuild IK from animated FK rather than reusing the matching old IK keys.
    # Author the source from reachable IK poses, including poses requiring stretch.
    settings = rig.animation_data
    for stretch in (False, True):
        settings.action, settings.action_slot = original, slot
        rule = rules['R']
        stretch_key = addon.stretch_property_key(rule)
        rig[stretch_key] = stretch
        rig[keys['R']] = 1.0
        rig.update_tag()
        assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system='FK') == {'FINISHED'}, props.status_message
        fk_action = settings.action
        right_names = [name for name in names if name.endswith('.R')]
        fk_poses = {frame: pose_at(frame) for frame in range(3, 11)}
        stretch_ratio = max(pose['ORG-Upper.R'].to_scale().y for pose in fk_poses.values())
        assert stretch_ratio > 1.2 if stretch else abs(stretch_ratio - 1.0) < 1e-5, stretch_ratio
        target = rig.pose.bones['IK-End_Target.R']
        target_path = target.path_from_id('location')
        for curve in addon.iter_action_fcurves(fk_action, settings.action_slot):
            if curve.data_path == target_path:
                for point in curve.keyframe_points:
                    point.co.y += .6 if curve.array_index == 0 else -.2
                curve.update()
        def distance(first, second, name):
            return (first[name].translation - second[name].translation).length
        for frame, expected_pose in fk_poses.items():
            pose = pose_at(frame)
            assert rig[keys['R']] == 0.0
            assert all(distance(pose, expected_pose, name) < 1e-6 for name in right_names)
        switch_path = addon.id_property_data_path(keys['R'])
        fk_switch = next(f for f in addon.iter_action_fcurves(fk_action, settings.action_slot) if f.data_path == switch_path)
        fk_keys = [tuple(point.co) for point in fk_switch.keyframe_points]
        before_guards = {frame: pose_at(frame) for frame in (2, 11)}
        assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system='IK') == {'FINISHED'}, props.status_message
        assert settings.action != fk_action and [tuple(point.co) for point in fk_switch.keyframe_points] == fk_keys
        for frame, expected_pose in fk_poses.items():
            pose = pose_at(frame)
            evaluated = rig.evaluated_get(ctx.evaluated_depsgraph_get())
            assert evaluated[keys['R']] == 1.0 and bool(evaluated[stretch_key]) == stretch
            for name in right_names:
                loc, rot = addon.pose_bone_visual_delta(expected_pose[name], pose[name], rig.data.bones[name].length)
                assert loc < .002 and rot < .003, (stretch, frame, name, loc, rot)
        for frame, expected_pose in before_guards.items():
            pose = pose_at(frame)
            assert all(distance(pose, expected_pose, name) < 2e-5 for name in right_names)

    clip = rig.animation_data.action
    track = rig.animation_data.nla_tracks.new()
    track.strips.new('Source', 1, original)
    assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system='FK') == {'CANCELLED'}
    assert rig.animation_data.action == clip and 'NLA' in props.status_message
    rig.animation_data.nla_tracks.remove(track)

    right_location = rig.pose.bones['FK-Upper.R'].path_from_id('location')
    curve = next(f for f in addon.iter_action_fcurves(clip, rig.animation_data.action_slot)
                 if f.data_path == right_location)
    curve.modifiers.new('NOISE')
    action_count = len(bpy.data.actions)
    assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system='FK') == {'CANCELLED'}
    assert rig.animation_data.action == clip and len(bpy.data.actions) == action_count
    assert 'F-Curve modifiers' in props.status_message

    addon.unregister()
    print('SYSTEM_BAKE_FK_MIXED_IK_ROUND_TRIP_STRETCH_SELECTION_AND_RANGE_OK')


if __name__ == '__main__':
    main()
