"""Blender: native force fields, live edits and sequential dynamics bake."""
import json
import math
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon

addon = load_addon()
dyn = sys.modules[addon.__name__ + ".dynamics"]
ctx = bpy.context
scene = ctx.scene
props = scene.shot_rig_props
names = ("Rigid", "Whip", "Both", "Off")
data = bpy.data.armatures.new("Fields")
meta = bpy.data.objects.new("META-Fields", data)
scene.collection.objects.link(meta)
addon.select_active(ctx, meta)
bpy.ops.object.mode_set(mode="EDIT")
for i, name in enumerate(names):
    b = data.edit_bones.new(name)
    b.head, b.tail = (i, 0, 0), (i, 0, 1)
bpy.ops.object.mode_set(mode="OBJECT")
addon.switch_stored_rig_context(props, meta_obj=meta)
for name in names:
    rule = props.bone_rules.add()
    rule.bone_name = name
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
    rule.enabled = rule.deform = True
    rule.fk = rule.damped_track = name != "Whip"
    rule.tweak = rule.tweak_dynamics = name != "Rigid"
    if rule.tweak:
        rule.bbone_segments, rule.subdivide = 5, 7
    assert rule.dynamics_fields == rule.tweak_fields == 0.
assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object


def pose(frame):
    scene.frame_set(frame)
    bones = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
    return [b.tail.copy() for b in bones if b.name.startswith("DEF-")]


def tips(frame=1):
    dyn.restart(rig)
    pose(frame)
    bones = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
    return [bones["DEF-Rigid"].tail.copy()] + [bones["TweakE-" + n].head.copy() for n in names[1:]]


addon.switch_to_object_mode(ctx)
bpy.ops.object.effector_add(type="WIND", rotation=(0, math.pi / 2, 0))
wind = ctx.object
wind.field.strength = 10.
base = tips()
assert dyn._states[rig.session_uid].fields is None
# Rigs generated before 0.68 stored shorter settings per link and path.
for key in (dyn.CONFIG, dyn.tweak_dynamics.CONFIG):
    rig[key] = json.dumps([row[:-1] for row in json.loads(rig[key])])
assert max((p-q).length for p,q in zip(base, tips())) < 1e-5
assert dyn._states[rig.session_uid].fields is None
addon.select_active(ctx, meta)
for rule in props.bone_rules[:3]:
    rule.dynamics_fields = rule.tweak_fields = 1.
    assert addon.serialize_bone_rule(rule)["dynamics_fields"] == 1.
    assert addon.serialize_bone_rule_storage(rule)["tweak_fields"] == 1.
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
blown = tips()
print("Wind X", [p.x-q.x for p,q in zip(blown, base)])
def windy(seed, amount):
    wind.field.seed, wind.field.noise = seed, amount
    dyn.restart(rig)
    samples = []
    for frame in range(1, 41):
        pose(frame)
        bones = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
        samples.append((bones["DEF-Rigid"].tail.x, bones["TweakE-Whip"].head.x))
    return samples


steady = windy(3, 0.)
gusts = windy(3, 5.)
repeat = windy(3, 5.)
other = windy(4, 5.)
for i in range(2):
    def peak(a, b):
        return max(abs(p[i]-q[i]) for p,q in zip(a,b))
    print("Noise", i, peak(steady, gusts), peak(repeat, gusts), peak(other, gusts))
    assert peak(steady, gusts) > .001 and peak(repeat, gusts) < 1e-5 and peak(other, gusts) > .001
wind.field.noise = 0.
tips()
assert all(p.x-q.x > .05 for p,q in zip(blown[:3], base))
assert (blown[-1] - base[-1]).length < 1e-5
wind.field.strength = -10.
ctx.view_layer.update()
assert dyn._states[rig.session_uid].fields.samples[0].strength == -10.
assert all(p.x-q.x < -.05 for p,q in zip(tips()[:3], base))
wind.field.strength = 10.
wind.field.use_max_distance = True
wind.field.distance_max = .8
near = tips()
assert near[0].x > .05 and abs(near[1].x - 1.) < 1e-5
wind.location.x = 2.
ctx.view_layer.update()
assert dyn._states[rig.session_uid].fields.samples[0].origin.x == 2.
assert tips()[0].x < 1e-5
wind.field.apply_to_location = False
assert max((p-q).length for p,q in zip(base, tips())) < 1e-5
wind.field.apply_to_location = True
wind.field.use_max_distance = False
wind.location.x = -1.
wind.rotation_euler.y = 0.
wind.field.type = "FORCE"
wind.field.shape = "POINT"
assert all(p.x-q.x > .05 for p,q in zip(tips()[:3], base))
wind.field.type = "VORTEX"
assert all(p.y > .05 for p in tips()[:3])
wind.field.type = "TURBULENCE"
wind.field.seed = 11
first, second = tips(), tips(21)
assert all((p-q).length > .001 for p,q in zip(first[:3], second))
assert max((p-q).length for p,q in zip(first, tips())) < 1e-5
print("Spherical falloff, movement, Force, Vortex, Turbulence OK")

from field_cases import check_fields
check_fields(addon, dyn, meta, rig, wind, pose, tips)

# Disable and delete a second source without moving the time cursor.
addon.switch_to_object_mode(ctx)
bpy.ops.object.effector_add(type="WIND")
temporary = ctx.object


def field_count():
    ctx.view_layer.update()
    return len(dyn._states[rig.session_uid].fields.samples)


assert field_count() == 2
temporary.field.type = "NONE"
assert field_count() == 1
temporary.field.type = "WIND"
assert field_count() == 2
temporary.parent, temporary.parent_type, temporary.parent_bone = rig, "BONE", "DEF-Rigid"
assert field_count() == 1
temporary.parent = None
assert field_count() == 2
bpy.data.objects.remove(temporary, do_unlink=True)
assert field_count() == 1

addon.switch_to_object_mode(ctx)
bpy.ops.object.effector_add(type="WIND", rotation=(0, math.pi / 2, 0))
gust = ctx.object
gust.field.noise = 2.
gust.field.seed = 7
for f, strength, x in [(1, 0., -3.), (13, 9., 0.), (27, -10., 2.), (40, 2., 4.)]:
    gust.field.strength = strength
    gust.keyframe_insert("field.strength", frame=f)
    gust.location.x = x
    gust.keyframe_insert("location", frame=f)
gust.field.use_max_distance = True
gust.field.distance_max = 1.8
addon.select_active(ctx, rig)
rig.pose.bones["Root"].keyframe_insert("location", frame=1)
rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 1, 40
dyn.restart(rig)
start = perf_counter()
live = {f: pose(f) for f in range(1, 41)}
print("Mean ms", 1000 * (perf_counter() - start) / len(live))
assert max((a-b).length for f in reversed(live) for a,b in zip(live[f], pose(f))) < 1e-4
dyn.restart(rig)
assert max((a-b).length for f in live for a,b in zip(live[f], pose(f))) < 1e-4
assert len(dyn._states[rig.session_uid].fields.samples) == 2
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "graph.dot"
    ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(path))
    assert 'color="red4"' not in path.read_text(encoding="utf-8")
assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="FK") == {"FINISHED"}
assert dyn.is_baked(rig, "FK") and not dyn.is_baked(rig, "TWEAK")
assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}
assert dyn.is_baked(rig)
bpy.data.objects.remove(gust, do_unlink=True)
bpy.data.objects.remove(wind, do_unlink=True)
error = max((a-b).length for f in reversed(live) for a,b in zip(live[f], pose(f)))
print("Baked peak", error)
assert error < 1e-4
addon.unregister()
print("FORCE_FIELDS_OK")
