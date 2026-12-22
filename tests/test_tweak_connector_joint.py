"""A shared face joint follows its non-deforming connector without losing local edits."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    context = bpy.context
    armature = bpy.data.armatures.new("Face_Test")
    meta = bpy.data.objects.new("META-Face_Test", armature)
    context.collection.objects.link(meta)
    addon.select_active(context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    specs = {
        "Head": ((0, 0, 0), (0, 0, 1), None),
        "Jaw": ((0, 0, .8), (0, -.7, .4), "Head"),
        "Cheek": ((0, -.7, .4), (.4, -.6, .5), "Jaw"),
        "Cheekbone": ((.5, -.4, .95), (.4, -.6, .5), "Head"),
    }
    for name, (head, tail, parent) in specs.items():
        bone = armature.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = armature.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in specs:
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, armature.bones[name])
        rule.fk = rule.ik = rule.spline_ik = False
        rule.target = name == "Jaw"
        rule.tweak = name in {"Cheek", "Cheekbone"}
        rule.deform = name == "Cheekbone"
    bridge = props.bone_rules[2]
    assert bridge.tweak
    bridge.deform = True
    bridge.deform = False
    assert bridge.tweak
    addon.save_bone_rules_to_meta(props, meta, force=True)
    addon.load_bone_rules_from_meta(props, meta)
    assert props.bone_rules[2].tweak and not props.bone_rules[2].deform
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    joint = rig.pose.bones["TweakE-Cheekbone"]
    assert joint.parent.name == "ORG-Cheek" and "DEF-Cheek" not in rig.pose.bones
    assert rig.pose.bones["MCH-Cheek"].constraints["Stretch To"].subtarget == joint.name
    assert rig.pose.bones["MCH-Cheekbone"].constraints["Stretch To"].subtarget == joint.name
    watched = (joint.name, joint.parent.name, "TweakS-Cheekbone", "CTRL-Jaw")
    before = addon.evaluated_pose_matrices(context, rig, watched)
    jaw = rig.pose.bones["CTRL-Jaw"]
    jaw.rotation_mode = "XYZ"
    jaw.rotation_euler.x = .3
    after = addon.evaluated_pose_matrices(context, rig, watched)
    expected = after[joint.parent.name] @ before[joint.parent.name].inverted() @ before[joint.name].translation
    assert (after[joint.name].translation - expected).length < 1e-5
    assert (after[joint.name].translation - before[joint.name].translation).length > .05
    assert (after["TweakS-Cheekbone"].translation - before["TweakS-Cheekbone"].translation).length < 1e-6
    joint.location.x += .04
    manual = addon.evaluated_pose_matrices(context, rig, watched)
    assert (manual[joint.name].translation - after[joint.name].translation).length > .03
    assert manual["CTRL-Jaw"] == after["CTRL-Jaw"]

    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert joint.parent.name == "ORG-Cheek" and abs(joint.location.x - .04) < 1e-6

    # Two dynamic tails converge here. The skin must keep its own Influence
    # and the non-skin bridge must not drive the same joint a second time.
    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    for rule in props.bone_rules:
        if rule.tweak:
            rule.tweak_dynamics = True
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    td = sys.modules[addon.__name__ + ".tweak_dynamics"]
    drivers = [key for key, path, *_ in td.Chains(rig).paths if joint.name in path[1:]]
    assert drivers == [td.key(props.bone_rules[3])], drivers

    # Parenting via a stretch mechanism that already reads this same joint
    # must not pull the joint into its own dependency chain.
    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    armature.edit_bones["Cheek"].parent = armature.edit_bones["Cheekbone"]
    bpy.ops.object.mode_set(mode="OBJECT")
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    assert rig.pose.bones["TweakE-Cheekbone"].parent.name == "ORG-Cheekbone"
    addon.unregister()
    print("NONDEFORMING_TWEAK_CONNECTOR_SHARED_JOINT_OK")


if __name__ == "__main__":
    main()
