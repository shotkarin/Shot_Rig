"""Full Generate: preserve assigned RIG animation, not just its keyframes."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon
from test_switch_parent import make_meta_armature, add_rule


def main():
    a = load_addon()
    ctx = bpy.context
    scene = ctx.scene
    props = scene.shot_rig_props
    meta = make_meta_armature()
    a.switch_stored_rig_context(props, meta_obj=meta)
    add_rule(props, a, meta, "Body", deform=True)
    head = add_rule(props, a, meta, "Head", deform=True)
    head.switch_parent = True
    option = head.switch_parents.add()
    option.bone_name = "WorldSpace"
    option.bone_uid = a.ensure_unique_bone_uid(meta, meta.data.bones["WorldSpace"])
    add_rule(props, a, meta, "WorldSpace")

    def generate(keep):
        a.switch_to_object_mode(ctx)
        a.select_active(ctx, meta)
        for rule in props.bone_rules:
            rule.keep_rig_overrides = keep
        assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
        return props.rig_object

    rig = generate(False)
    parent = a.parent_switch_property_key(props.bone_rules[1])
    assert parent in rig
    rig[parent] = .75
    body = rig.pose.bones["FK-Body"]
    body.rotation_mode = "AXIS_ANGLE"
    body.rotation_axis_angle = (.27, 1., 0., 0.)
    body.location = (.2, .07, -.15)
    body.scale = (.9, 1.1, 1.)
    head = rig.pose.bones["FK-Head"]
    head.rotation_mode = "ZXY"
    head.rotation_euler.y = -.25
    for frame, x in ((1, -.2), (9, .55)):
        head.rotation_euler.x = x
        head.keyframe_insert("rotation_euler", index=0, frame=frame)
    ad = rig.animation_data
    action, slot = ad.action, ad.action_slot
    action["shot_rig_animation_copy"] = True
    other = action.slots.new(id_type="OBJECT", name="NotThisRig")
    bag = action.layers[0].strips[0].channelbag(other, ensure=True)
    bag.fcurves.new(data_path='pose.bones["Unrelated"].location').keyframe_points.insert(1, 1)

    def sample():
        result = []
        for frame in range(1, 10):
            scene.frame_set(frame)
            for name in ("FK-Body", "FK-Head", "DEF-Body", "DEF-Head"):
                result.extend(v for row in rig.pose.bones[name].matrix for v in row)
        return result

    reference = sample()
    for nla in (False, True):
        if nla:
            strip = ad.nla_tracks.new().strips.new("Test", 1, action)
            strip.action_slot = slot
            ad.action = None
        for keep in (False, True):
            scene.frame_set(4, subframe=.25)
            assert generate(keep) == rig
            assert scene.frame_current_final == 4.25
            assert rig[parent] == .75
            assert rig.pose.bones["FK-Body"].rotation_mode == "AXIS_ANGLE"
            assert rig.pose.bones["FK-Head"].rotation_mode == "ZXY"
            assert "Unrelated" not in props.status_message
            owner = strip if nla else ad
            assert owner.action == action and owner.action_slot == slot
            assert max(abs(x-y) for x, y in zip(reference, sample())) < 1e-5
            # A META action must not overwrite edits made to a generated copy.
            meta.pose.bones["Body"].keyframe_insert("location", frame=1)

    bag = action.layers[0].strips[0].channelbag(slot)
    for path in ('pose.bones["Gone"].location', '["shot_rig_stretch_Gone"]'):
        bag.fcurves.new(data_path=path).keyframe_points.insert(2, 1.)
    generate(False)
    assert props.status_severity == "WARNING" and "Missing animation targets (2)" in props.status_message
    assert "Unrelated" not in props.status_message and "shot_rig_stretch_Gone" in props.status_message
    assert len(bag.fcurves) == 3
    print("ANIMATED_GENERATE_ACTION_NLA_PARENT_SWITCH_OK")


if __name__ == "__main__":
    main()
