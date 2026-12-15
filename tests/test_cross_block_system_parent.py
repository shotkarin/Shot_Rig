import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_cross_block_system_parent_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    return module


def add_rule(module, props, meta, bone_name, *, fk=True, ik=False):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule.block_label = bone_name
    rule.collection_group = "Hand.L"
    rule.subcollection_group = bone_name
    rule.enabled = True
    rule.deform = False
    rule.tweak = False
    rule.bb_handles = False
    rule.fk = fk
    rule.ik = ik
    rule.spline_ik = False
    return rule


def main():
    module = load_addon()
    data = bpy.data.armatures.new("META-CrossBlock_Data")
    meta = bpy.data.objects.new("META-CrossBlock", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parent = None
    points = (
        ("Arm.L", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ("Forearm.L", (0.0, 0.0, 1.0), (0.25, 0.0, 2.0)),
        ("Hand.L", (0.25, 0.0, 2.0), (0.35, 0.0, 2.6)),
        ("Finger.01.L", (0.35, 0.0, 2.6), (0.45, 0.0, 3.1)),
        ("Finger.02.L", (0.45, 0.0, 3.1), (0.48, 0.0, 3.5)),
    )
    for bone_name, head, tail in points:
        bone = data.edit_bones.new(bone_name)
        bone.head = head
        bone.tail = tail
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")

    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    add_rule(module, props, meta, "Arm.L", fk=True, ik=True)
    add_rule(module, props, meta, "Hand.L", fk=True, ik=False)
    add_rule(module, props, meta, "Finger.01.L", fk=True, ik=True)

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-CrossBlock",
        props.bone_rules,
    )
    finger_fk = rig.data.bones["FK-Finger.01.L"]
    assert finger_fk.parent is not None
    assert finger_fk.parent.name == "ORG-Hand.L", finger_fk.parent.name
    assert finger_fk.parent.name != "FK-Hand.L"
    hand_org = rig.pose.bones["ORG-Hand.L"]
    assert hand_org.constraints.get("IK Target Copy Transforms") is not None

    module.unregister()
    print("CROSS_BLOCK_SYSTEM_PARENT_TEST_OK")


if __name__ == "__main__":
    main()
