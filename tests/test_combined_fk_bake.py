"""Blender: one IK limb alongside a dynamic FK and Tweak chain."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_three_system_visibility import make_chain, load_addon

addon = load_addon()
ctx = bpy.context
scene = ctx.scene
meta = make_chain()
props = scene.shot_rig_props
addon.switch_stored_rig_context(props, meta_obj=meta)
for side in ("L", "R"):
    rule = props.bone_rules.add()
    rule.bone_name = "Upper." + side
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.enabled = rule.fk = rule.deform = rule.tweak = rule.include_children = True
    rule.ik = side == "L"
    rule.damped_track = True
    rule.tweak_dynamics = side == "R"
assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object
dyn = sys.modules[addon.__name__ + ".dynamics"]
assert dyn.CONFIG in rig and dyn.tweak_dynamics.CONFIG in rig
tk = dyn.tweak_dynamics.key(props.bone_rules[1])
link = next(b for b in rig.pose.bones if tk in b)
for frame, value in ((1, .95), (6, .2), (15, .55)):
    link[tk] = value
    link.keyframe_insert(addon.id_property_path(tk), frame=frame)
key = addon.ik_fk_property_key(props.bone_rules[0])
rig[key] = 1.
for frame, value in ((1, 0.), (4, 0.), (5, .5), (6, 1.), (15, 1.)):
    rig[key] = value
    rig.keyframe_insert(addon.id_property_data_path(key), frame=frame)
for name in ("Root", "IK-End_Target.L"):
    bone = rig.pose.bones[name]
    for frame, x in ((1, 0.), (6, .3), (15, 0.)):
        bone.location.x = x
        bone.keyframe_insert("location", frame=frame)
source = rig.animation_data.action
rig.shot_rig_retarget_frame_start = 1
rig.shot_rig_retarget_frame_end = 15

def pose(frame):
    scene.frame_set(frame)
    return [b.tail.copy() for b in rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
            if b.name.startswith("DEF-")]

live = {f: pose(f) for f in range(1, 16)}
rig.shot_rig_retarget_only_selected = True
for bone in rig.pose.bones:
    bone.select = bone.name == "IK-End_Target.L"
assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="FK") == {"FINISHED"}
assert not dyn.is_baked(rig, "FK") and not dyn.is_baked(rig, "TWEAK")
for bone in rig.pose.bones:
    bone.select = bone.name.startswith("Tweak") and bone.name.endswith(".R")
assert any(bone.select for bone in rig.pose.bones)
assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}
assert not dyn.is_baked(rig, "FK") and not dyn.is_baked(rig, "TWEAK")
rig.animation_data.action = source
rig.shot_rig_retarget_only_selected = False
source.name = "Motion"
count = len(bpy.data.actions)
rig.shot_rig_retarget_bake_location = False
rig.shot_rig_retarget_bake_rotation = False
rig.shot_rig_retarget_bake_scale = False
assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="FK") == {"CANCELLED"}
assert rig.animation_data.action == source and len(bpy.data.actions) == count
rig.shot_rig_retarget_bake_location = True
rig.shot_rig_retarget_bake_rotation = True
rig.shot_rig_retarget_bake_scale = True
assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="FK") == {"FINISHED"}, props.status_message
assert dyn.is_baked(rig, "FK") and not dyn.is_baked(rig, "TWEAK")
assert source != rig.animation_data.action
assert len(bpy.data.actions) == count + 1

def compare(frames):
    error = max((a-b).length for f in frames for a,b in zip(live[f], pose(f)))
    print("Mixed peak", error)
    assert error < 1e-4

compare(live)
first = rig.animation_data.action
print(first.name, rig.shot_rig_retarget_status_message)
assert first.name == source.name + " - Baked"
assert f"{source.name} → {first.name}" in rig.shot_rig_retarget_status_message
assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}
assert dyn.is_baked(rig) and rig.animation_data.action != first
print(rig.shot_rig_retarget_status_message)
assert rig.animation_data.action.name.startswith(first.name + ".")
assert f"{first.name} → {rig.animation_data.action.name}" in rig.shot_rig_retarget_status_message
compare(reversed(live))
assert rig[key] == 0.
rig.animation_data.action = source
scene.frame_set(1)
assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}
assert dyn.is_baked(rig, "TWEAK") and not dyn.is_baked(rig, "FK")
compare(live)
assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="FK") == {"FINISHED"}
assert dyn.is_baked(rig)
compare(reversed(live))

# Removing F-curves alone leaves Action metadata. Verify the supported way
# back to the unbaked pose, including when an animator emptied the copy.
animation = sys.modules[addon.__name__ + ".animation"]
anim = rig.animation_data
for bag in animation.iter_action_channelbags(anim.action, anim.action_slot):
    for curve in list(bag.fcurves):
        if "MCH-DYN-" in curve.data_path or "Dynamics" in curve.data_path:
            bag.fcurves.remove(curve)
scene.frame_set(1)
print("After removing simulation channels", dyn.is_baked(rig, "FK"), dyn.is_baked(rig, "TWEAK"))
for bag in animation.iter_action_channelbags(anim.action, anim.action_slot):
    for curve in list(bag.fcurves):
        bag.fcurves.remove(curve)
assert not list(animation.iter_action_fcurves(anim.action, anim.action_slot))
scene.frame_set(2)
print("Empty Action", dyn.is_baked(rig, "FK"), dyn.is_baked(rig, "TWEAK"))
anim.action = source
assert not dyn.is_baked(rig, "FK") and not dyn.is_baked(rig, "TWEAK")
compare(live)
