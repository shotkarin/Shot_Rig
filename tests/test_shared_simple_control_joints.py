"""Check coincident Simple Controls against evaluated DEF and ORG poses."""

from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    context = bpy.context
    data = bpy.data.armatures.new("Shared_CTRL_Test")
    meta = bpy.data.objects.new("META-Shared_CTRL_Test", data)
    context.collection.objects.link(meta)
    addon.select_active(context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    geometry = {
        "Base": ((0, -3, 0), (0, -3, 1), None),
        "OtherBase": ((0, -4, 0), (0, -4, 1), None),
        "Incoming": ((0, 0, 0), (1, 0, 0), "Base"),
        "OutA": ((1, 0, 0), (2, 0, 0), "Base"),
        "OutB": ((1, 0, 0), (1, 1, 0), "Base"),
        "Independent": ((1, 0, 0), (1, 0, 1), "OtherBase"),
        "TailA": ((0, 2, 0), (1, 2, 0), "Base"),
        "TailB": ((1, 3, 0), (1, 2, 0), "Base"),
        "RigidA": ((0, 4, 0), (0, 5, 0), "Base"),
        "RigidB": ((0, 4, 0), (1, 4, 0), "Base"),
        "KeyedA": ((0, 6, 0), (0, 7, 0), "Base"),
        "KeyedB": ((0, 6, 0), (1, 6, 0), "Base"),
    }
    for name, (head, tail, parent) in geometry.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in geometry:
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
        rule.fk = rule.ik = rule.spline_ik = False
        rule.target = bool(geometry[name][2])
        rule.tweak = name in {"Incoming", "OutA", "OutB", "TailA", "TailB"}
        rule.deform = rule.target
    meta.pose.bones["KeyedB"].keyframe_insert("location", frame=1)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    bones = rig.pose.bones
    assert "CTRL-Base_Parent" not in bones and "CTRL-OtherBase_Parent" not in bones
    pair = (bones["CTRL-OutA"], bones["CTRL-OutB"])
    anchor = next(bone for bone in pair if bone.parent not in pair)
    follower = next(bone for bone in pair if bone != anchor)
    assert follower.parent == anchor
    assert all(collection.name.startswith("Hidden (CTRL") for collection in follower.bone.collections)
    assert anchor.parent.name == bones["CTRL-Independent"].parent.name == "Root"
    assert bones["CTRL-KeyedA"].parent == bones["CTRL-KeyedB"].parent
    assert bones["CTRL-RigidB"].parent == bones["CTRL-RigidA"]
    assert bones["ORG-OutB"].constraints["Target Copy Transforms"].subtarget == "CTRL-OutB"
    assert bones["MCH-Incoming"].constraints["Stretch To"].subtarget in {bone.name for bone in anchor.children}
    tail_widget = next(bone for bone in bones if bone.name.startswith("CTRL-Tail") and "_Joint" in bone.name)

    def endpoints(names):
        context.view_layer.update()
        evaluated = rig.evaluated_get(context.evaluated_depsgraph_get()).pose.bones
        return [(evaluated[name].head.copy(), evaluated[name].tail.copy()) for name in names]

    def move(bone):
        delta = Vector((0, 0, .25))
        matrix = bone.matrix.copy()
        matrix.translation += delta
        bone.matrix = matrix
        return delta

    names = ("DEF-Incoming", "DEF-OutA", "DEF-OutB", "DEF-Independent")
    before = endpoints(names)
    delta = move(anchor)
    after = endpoints(names)
    # The unshared ends of the outgoing branches still follow their own CTRL
    # transforms; the incoming branch's other end and independent space do not.
    moving_ends = ({1}, {0, 1}, {0, 1}, set())
    for index, ends in enumerate(moving_ends):
        for side in range(2):
            expected = delta if side in ends else Vector()
            assert (after[index][side] - before[index][side] - expected).length < 1e-5, (
                names[index], side, before[index][side], after[index][side], expected,
            )

    names = ("DEF-TailA", "DEF-TailB")
    before = endpoints(names)
    delta = move(tail_widget)
    after = endpoints(names)
    for (head, tail), (new_head, new_tail) in zip(before, after):
        assert (new_head - head).length < 1e-5
        assert (new_tail - tail - delta).length < 1e-5

    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert endpoints(names) == after
    meta.pose.bones["OutB"].constraints.new("LIMIT_LOCATION")
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"CANCELLED"}
    assert "Shared CTRL settings changed" in props.status_message
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    bones = rig.pose.bones
    assert bones["CTRL-OutA"].parent == bones["CTRL-OutB"].parent
    assert any(constraint.type == "LIMIT_LOCATION" for constraint in bones["CTRL-OutB"].constraints)
    addon.unregister()
    print("SHARED_SIMPLE_CONTROL_JOINTS_OK")


if __name__ == "__main__":
    main()
