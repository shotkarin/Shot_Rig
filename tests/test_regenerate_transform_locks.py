"""Blender: META locks always refresh, including connected FK and IK followers."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


addon = load_addon()
ctx = bpy.context
meta = make_meta()
bpy.ops.object.mode_set(mode="EDIT")
for i, name in enumerate(("Handle", "Base.L")):
    bone = meta.data.edit_bones.new(name)
    bone.head, bone.tail = (i+2, 0, 0), (i+2, 0, 1)
tip = meta.data.edit_bones.new("Tip.L")
tip.parent = meta.data.edit_bones["Base.L"]
tip.head, tip.tail = tip.parent.tail, (3.3, 0, 2)
tip.use_connect = True
bpy.ops.object.mode_set(mode="OBJECT")
props = ctx.scene.shot_rig_props
addon.switch_stored_rig_context(props, meta_obj=meta)
for name in ("Bone.001", "Bone.003", "Handle", "Base.L"):
    rule = props.bone_rules.add()
    rule.bone_name = name
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
    rule.fk = rule.tweak = name.startswith("Bone.")
    rule.ik = name in ("Bone.001", "Base.L")
    rule.target = name == "Handle"
assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object


def locks(bone):
    return (tuple(bone.lock_location), tuple(bone.lock_rotation), tuple(bone.lock_scale),
            bone.lock_rotation_w, bone.lock_rotations_4d)


def snapshot():
    return {b.name: locks(b) for b in rig.pose.bones}


def regenerate():
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message


initial = snapshot()
fk = rig.pose.bones["FK-Bone.001"]
fk.rotation_mode = "XYZ"
fk.rotation_euler.x = .27
pointer = fk.bone.as_pointer()
for keep in (False, True):
    for rule in props.bone_rules:
        rule.keep_rig_overrides = rule.keep_rig_constraints = keep
    for i, bone in enumerate(meta.pose.bones):
        bone.lock_location[i % 3] = True
        bone.lock_rotation[(i + 1) % 3] = True
        bone.lock_scale[(i + 2) % 3] = True
        bone.lock_rotations_4d = False
        bone.lock_rotation_w = True
    regenerate()
    expected = initial.copy()
    for name, source in (("FK-Bone.001", "Bone.001"), ("FK-Bone.002", "Bone.002"),
                         ("FK-Bone.003", "Bone.003"), ("IK-Bone.001", "Bone.001"),
                         ("IK-Bone.002", "Bone.002"), ("IK-Bone.002_Target", "Bone.003"),
                         ("CTRL-Handle", "Handle"), ("IK-Base.L", "Base.L"), ("IK-Tip.L", "Tip.L"),
                         ("IK-Tip_Target.L", "Tip.L")):
        values = locks(meta.pose.bones[source])
        if name.startswith("FK-") and meta.data.bones[source].use_connect:
            values = ((True,) * 3, *values[1:])
        expected[name] = values
        assert locks(rig.pose.bones[name]) == values, (keep, name, locks(rig.pose.bones[name]), values)
    assert snapshot() == expected
    assert fk.bone.as_pointer() == pointer and fk.rotation_mode == "XYZ"
    assert abs(fk.rotation_euler.x - .27) < 1e-6
    for bone in meta.pose.bones:
        bone.lock_location = bone.lock_rotation = bone.lock_scale = (False,) * 3
        bone.lock_rotation_w = False
        bone.lock_rotations_4d = True
    regenerate()
    assert snapshot() == initial, keep

rig_name = rig.name
meta.pose.bones["Bone.001"].lock_scale = (True,) * 3
bpy.ops.ed.undo_push(message="Before refreshing locks")
regenerate()
bpy.ops.ed.undo_push(message="After refreshing locks")
assert bpy.ops.ed.undo() == {"FINISHED"}
assert not any(bpy.data.objects[rig_name].pose.bones["FK-Bone.001"].lock_scale)
assert bpy.ops.ed.redo() == {"FINISHED"}
assert all(bpy.data.objects[rig_name].pose.bones["FK-Bone.001"].lock_scale)
print("REGENERATE_TRANSFORM_LOCKS_OK")
