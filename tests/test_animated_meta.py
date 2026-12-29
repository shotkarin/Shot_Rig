"""Animated META: reversed pelvis, shared pivot, in-place motion and imported metadata."""
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    context = bpy.context
    scene = context.scene
    meta = make_meta()
    props = scene.shot_rig_props
    props.meta_object = meta
    addon.ensure_widget_collection(scene)
    for i, name in enumerate(("Hips", "Spine", "Neck"), 1):
        meta.data.bones[f"Bone.{i:03d}"].name = name
        meta.pose.bones[name]["lockInfluenceWeights"] = False
    meta.pose.bones["Spine"]["Mood"] = 0.25
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    for name in ("Hips", "Spine"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.enabled = rule.fk = rule.deform = rule.include_children = True
        rule.switch_direction = name == "Hips"
        addon.mark_rule_owner(rule, meta)
    addon.IS_UPDATING_RULE_DEPENDENCIES = False
    hips, spine = (meta.pose.bones[name] for name in ("Hips", "Spine"))
    for frame in range(1, 7):
        hips.location = (frame * .4, frame % 2 * .12, frame * -.6)
        hips.rotation_quaternion = Quaternion((1, 2, 0), .13 * frame)
        spine.rotation_quaternion = Quaternion((0, 0, 1), -.09 * frame)
        hips.keyframe_insert("location", frame=frame)
        for bone in (hips, spine):
            bone.keyframe_insert("rotation_quaternion", frame=frame)
    source = meta.animation_data.action
    scene.frame_set(1)
    start = hips.head.copy()
    for extract in (True, False):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        meta.shot_rig_hips_to_root = extract
        scene.frame_set(3, subframe=.25)
        rig = addon.build_rig_from_meta(context, meta, f"RIG-Test-{extract}", props.bone_rules)
        assert scene.frame_current_final == 3.25
        assert source == meta.animation_data.action and source != rig.animation_data.action
        root = rig.pose.bones["Root"]
        pivot = rig.pose.bones["CTRL-Hips_Parent"]
        channels = [c for c in addon.iter_action_fcurves(rig.animation_data.action)
                    if c.data_path == root.path_from_id("location")]
        assert bool(channels) == extract
        properties = addon.rig_custom_property_map(rig)
        assert "Hips" not in properties and properties["Spine"]["keys"] == ["Mood"], properties
        assert "lockInfluenceWeights" in hips
        for muted in ((False, True) if extract else (False,)):
            if muted:
                for curve in channels:
                    curve.mute = True
                root.location.zero()
                rig.animation_data.action.update_tag()
                rig.update_tag()
            for f in range(1, 7):
                scene.frame_set(f)
                travel = hips.head - start
                travel.z = 0
                expected = travel if extract and not muted else travel * 0
                assert (root.head - expected).length < 1e-5, (f, root.head, expected)
                offset = travel if muted else travel * 0
                assert (pivot.head - hips.tail + offset).length < 2e-5
                for b in meta.pose.bones:
                    result = rig.pose.bones["DEF-" + b.name]
                    for point in ("head", "tail"):
                        error = (getattr(result, point) - getattr(b, point) + offset).length
                        assert error < 2e-5, (extract, muted, f, b.name, point, error)
    print("PASS: animated META, shared parent, Root motion, in-place, properties")


if __name__ == "__main__":
    main()
