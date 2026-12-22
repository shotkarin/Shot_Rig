"""Native Blender: dynamic non-skin links and a DEF → bridge → DEF chain."""

import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_generated_system_ui import RecordingLayout


addon = load_addon()
dyn = sys.modules[addon.__name__ + ".dynamics"]
td = dyn.tweak_dynamics
ctx = bpy.context
scene = ctx.scene
props = scene.shot_rig_props
data = bpy.data.armatures.new("Chain")
meta = bpy.data.objects.new("META-Chain", data)
scene.collection.objects.link(meta)
addon.select_active(ctx, meta)
bpy.ops.object.mode_set(mode="EDIT")
for y, prefix in enumerate(("Free", "Mixed")):
    parent = None
    for i in range(3):
        bone = data.edit_bones.new(prefix + str(i))
        bone.head, bone.tail = (0, 2*y, i), (0, 2*y, i+1)
        if parent:
            bone.parent = parent
            bone.use_connect = True
        parent = bone
bpy.ops.object.mode_set(mode="OBJECT")
addon.switch_stored_rig_context(props, meta_obj=meta)
for name in ("Free0", "Mixed0", "Mixed1", "Mixed2"):
    rule = props.bone_rules.add()
    rule.bone_name = name
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
    rule.deform = name in ("Mixed0", "Mixed2")
    rule.enabled = rule.tweak = rule.tweak_dynamics = True
    rule.fk = rule.ik = rule.target = False
addon.save_bone_rules_to_meta(props, meta, force=True)
addon.load_bone_rules_from_meta(props, meta)


def generate(fast=True):
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
    return props.rig_object


rig = generate(False)
names = set(rig.data.bones.keys())
assert {n for n in names if n.startswith("DEF-")} == {"DEF-Mixed0", "DEF-Mixed2"}
chains = (("TweakS-Free0", "TweakE-Free0", "TweakE-Free1", "TweakE-Free2"),
          ("TweakS-Mixed0", "TweakE-Mixed0", "TweakS-Mixed2", "TweakE-Mixed2"))
assert td.Chains(rig).driven == {n for chain in chains for n in chain[1:]}
layout = RecordingLayout()
sys.modules[addon.__name__ + ".generated_ui"].draw_generated_ui_tree(layout, ctx, props, rig)
for rule in props.bone_rules:
    assert ("prop", addon.id_property_path(td.key(rule))) in layout.calls
bridge = next(rule for rule in props.bone_rules if rule.bone_name == "Mixed1")
joint = chains[1][2]
assert td.key(bridge) in rig.pose.bones[joint]
bridge.tweak_dynamics = False
generate()
assert td.NAME not in rig.pose.bones[joint].constraints
bridge.tweak_dynamics = True
generate()
assert td.NAME in rig.pose.bones[joint].constraints and set(rig.data.bones.keys()) == names


def sample(frame):
    scene.frame_set(frame)
    pose = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
    return {n: pose[n].head.copy() for chain in chains for n in chain}


def start():
    dyn.restart(rig)
    return sample(1)


# Collision and wind are enabled only on the free chain and its counterpart
# in the middle of the mixed chain. The first mixed joint must stay fixed.
wall_group = bpy.data.collections.new("Wall")
scene.collection.children.link(wall_group)
mesh = bpy.data.meshes.new("Wall")
mesh.from_pydata([(-.1,-3,1.7), (-.1,3,1.7), (-.1,3,2.4), (-.1,-3,2.4)], [], [(0,1,2,3)])
wall = bpy.data.objects.new("Wall", mesh)
wall_group.objects.link(wall)
for rule in props.bone_rules:
    if not rule.deform:
        rule.tweak_collision = True
        rule.tweak_collection, rule.tweak_radius = wall_group.name, .18
generate()
contact = start()
print("Collision X", [contact[c[2]].x for c in chains])
assert all(contact[c[2]].x > .075 for c in chains)
assert abs(contact[chains[1][1]].x) < 1e-5
for rule in props.bone_rules:
    rule.tweak_collection = ""
generate()
assert all(abs(p.x) < 1e-5 for p in start().values())
wall.modifiers.new("Physics", "COLLISION")
contact = start()
assert all(contact[c[2]].x > .075 for c in chains)

addon.switch_to_object_mode(ctx)
bpy.ops.object.effector_add(type="WIND", rotation=(0, math.pi / 2, 0))
wind = ctx.object
wind.field.strength = 10.
for rule in props.bone_rules:
    if not rule.deform:
        rule.tweak_collision = False
        rule.tweak_fields = 1.
generate()
blown = start()
print("Wind X", [blown[c[2]].x for c in chains])
assert all(blown[c[2]].x > .01 for c in chains)
assert abs(blown[chains[1][1]].x) < 1e-5
assert (blown[joint] - blown[chains[1][3]]).length > .99
wind.field.strength = .2
for rule in props.bone_rules:
    rule.tweak_collision = not rule.deform
generate()
root = rig.pose.bones["Root"]
for frame, x in ((1, 0.), (7, .35), (16, 0.)):
    root.location.x = x
    root.keyframe_insert("location", frame=frame)
dyn.restart(rig)
live = {frame: sample(frame) for frame in range(1, 17)}
for pose in live.values():
    for chain in chains:
        for a, b in zip(chain, chain[1:]):
            assert abs((pose[b] - pose[a]).length - 1.) < 1e-5, (a, b, pose)


def error(frames):
    peak = 0.
    for f in frames:
        actual = sample(f)
        peak = max(peak, max((actual[n] - p).length for n, p in live[f].items()))
    return peak


assert error(reversed(live)) < 1e-5
rig.shot_rig_retarget_frame_start = 1
rig.shot_rig_retarget_frame_end = 16
assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}
peak = error(live)
print("Baked peak", peak)
assert dyn.is_baked(rig, "TWEAK") and peak < 1e-5

# No DEF anywhere on the rig: reverse one strand and keep the other forward.
rig.animation_data_clear()
for rule in props.bone_rules:
    rule.deform = False
    rule.switch_direction = rule.bone_name.startswith("Mixed")
    rule.tweak_collision = False
    rule.tweak_fields = 1.
rig = generate(False)
assert not any(b.name.startswith("DEF-") for b in rig.data.bones)
driven = td.Chains(rig).driven
assert len(driven) == 6 and "TweakS-Mixed0" in driven and "TweakE-Mixed2" not in driven
assert "TweakE-Free2" in driven and "TweakS-Free0" not in driven
chains = (tuple(b.name for b in rig.pose.bones if b.name.startswith("Tweak")),)
dyn.restart(rig)
live = {frame: sample(frame) for frame in range(1, 9)}
assert live[1]["TweakS-Mixed0"].x > .001
rig.shot_rig_retarget_frame_start = 1
rig.shot_rig_retarget_frame_end = 8
assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}
assert dyn.is_baked(rig, "TWEAK") and error(live) < 1e-5
print("TWEAK_NON_DEFORM_OK")
