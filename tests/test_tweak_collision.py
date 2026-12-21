"""Blender native: automatic tangents without FK, independent collision and Root footprint."""
from pathlib import Path
import math
import sys
import tempfile

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_generated_system_ui import RecordingLayout

addon = load_addon()
dyn = sys.modules[addon.__name__ + ".dynamics"]
ctx = bpy.context
props = ctx.scene.shot_rig_props
data = bpy.data.armatures.new("Strand")
meta = bpy.data.objects.new("META-Strand", data)
ctx.scene.collection.objects.link(meta)
addon.select_active(ctx, meta)
bpy.ops.object.mode_set(mode="EDIT")
data.edit_bones.new("Hair").tail = (0, 0, 6)
bpy.ops.object.mode_set(mode="OBJECT")
addon.switch_stored_rig_context(props, meta_obj=meta)
rule = props.bone_rules.add()
rule.bone_name = "Hair"
rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones["Hair"])
rule.enabled = rule.deform = rule.tweak = rule.smooth_bb_angle = True
rule.fk = rule.target = False
rule.bbone_segments, rule.subdivide = 5, 6
assert not rule.tweak_collision


def generate(fast=False):
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
    return props.rig_object


def evaluate():
    ctx.view_layer.update()
    return rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones


def size():
    root = rig.pose.bones["Root"]
    xs = [v.co.x for v in root.custom_shape.data.vertices]
    return (max(xs) - min(xs)) * root.bone.length * root.custom_shape_scale_xyz.x


rig = generate()
assert abs(size() - 1.25) < 1e-5
names = set(rig.data.bones.keys())
assert not any(n.startswith(("FK-", "MCH-DYN-")) for n in names)
for i, x in enumerate((.15, .4, .7, .7, .4, .15), 1):
    rig.pose.bones[f"Tweak-Hair.{i:03d}"].location.x = x
pose = evaluate()
joint = "Tweak-Hair.002"
head = pose[joint].head.copy()
tangent = ((pose["Tweak-Hair.003"].head - head).normalized()
           + (head - pose["Tweak-Hair.001"].head).normalized()).normalized()
assert tangent.angle(pose[joint].y_axis) < .001
control = rig.pose.bones[joint]
control.rotation_mode = "XYZ"
control.rotation_euler.x = .3
assert tangent.angle(evaluate()[joint].y_axis) > .25
for bone in rig.pose.bones:
    if bone.name.startswith("Tweak"):
        bone.location = (0, 0, 0)
control.rotation_euler.x = 0

rule.tweak_dynamics = True
rule.tweak_gravity, rule.tweak_stiffness = 1., .05
rig = generate(True)
assert set(rig.data.bones.keys()) == names
root = rig.pose.bones["Root"]
root.rotation_mode = "XYZ"
root.rotation_euler.x = math.pi / 2
dyn.restart(rig)
ctx.scene.frame_set(1)
pose = evaluate()
directions = []
for pb in pose:
    if pb.name.startswith("DEF-"):
        points = [pb.matrix @ pb.bbone_segment_matrix(i).translation for i in range(6)]
        directions.extend(b - a for a, b in zip(points, points[1:]))
turn = max(a.angle(b) for a, b in zip(directions, directions[1:]))
print("Max DEF bend", math.degrees(turn))
assert turn < math.radians(6)
root.rotation_euler.x = 0.

group = bpy.data.collections.new("Tweak collision")
ctx.scene.collection.children.link(group)
mesh = bpy.data.meshes.new("Wall")
mesh.from_pydata([(-.1,-3,1), (-.1,3,1), (-.1,3,5), (-.1,-3,5)], [], [(0,1,2,3)])
wall = bpy.data.objects.new("Wall", mesh)
group.objects.link(wall)
rule.tweak_gravity = 0.
rule.tweak_collection, rule.tweak_radius = group.name, .18
for active in (True, False, True):
    rule.tweak_collision = active
    rig = generate(True)
    assert set(rig.data.bones.keys()) == names
    assert (dyn.collisions.SETTINGS in rig) == active
    assert (dyn.curve_contacts.BINDINGS in rig) == active
    assert not rule.dynamics_collision
    ctx.scene.frame_set(2)
    x = evaluate()["Tweak-Hair.003"].head.x
    print("Contact", active, x)
    assert x > .075 if active else abs(x) < .001

# No filter: only meshes with Blender physics Collision participate.
rule.tweak_collection = ""
rig = generate(True)
ctx.scene.frame_set(3)
assert abs(evaluate()["Tweak-Hair.003"].head.x) < .001
physics = wall.modifiers.new("Physics", "COLLISION")
ctx.scene.frame_set(4)
assert evaluate()["Tweak-Hair.003"].head.x > .075
assert wall.session_uid in dyn._states[rig.session_uid].contacts.cache
physics.show_viewport = False
ctx.view_layer.update()
assert wall.session_uid not in dyn._states[rig.session_uid].contacts.cache
wall.modifiers.remove(physics)
rule.tweak_collection = group.name

# Move the collider only through skinning, never by animating the object.
addon.switch_to_object_mode(ctx)
addon.select_active(ctx, meta)
bpy.ops.object.mode_set(mode="EDIT")
body = data.edit_bones.new("Body")
body.head, body.tail = (3, 0, 0), (3, 0, 1)
bpy.ops.object.mode_set(mode="OBJECT")
body_rule = props.bone_rules.add()
body_rule.bone_name = "Body"
body_rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones["Body"])
body_rule.enabled = body_rule.fk = body_rule.deform = True
body_rule.tweak = False
rig = generate()
rule = props.bone_rules[0]
wall.vertex_groups.new(name="DEF-Body").add([0, 1, 2, 3], 1., "REPLACE")
skin = wall.modifiers.new("Skin", "ARMATURE")
other = rig.copy()
ctx.scene.collection.objects.link(other)
for owner in (rig, other):
    skin.object = owner
    control = owner.pose.bones["FK-Body"]
    for frame, x in [(1, -.25), (16, .04), (32, -.25)]:
        control.location.x = x
        control.keyframe_insert("location", frame=frame)
    dyn.restart(rig)
    samples = []
    for frame in range(1, 33):
        ctx.scene.frame_set(frame)
        joint_x = evaluate()["Tweak-Hair.003"].head.x
        wall_x = wall.evaluated_get(ctx.evaluated_depsgraph_get()).data.vertices[0].co.x
        samples.append((wall_x, joint_x))
    print("TWEAK_SKIN", owner.name, samples[0], samples[15], min(j-w for w,j in samples))
    assert samples[0][0] < -.3 and samples[15][0] > -.07
    assert abs(samples[0][1]) < .001 and samples[15][1] > .11
    assert min(j-w for w,j in samples) >= .179
skin.object = rig
bpy.data.objects.remove(other, do_unlink=True)
hair = next(b.name for b in rig.data.bones if b.name.startswith("DEF-Hair"))
wall.vertex_groups.new(name=hair).add([0], .2, "REPLACE")
dyn.restart(rig)
ctx.scene.frame_set(16)
assert abs(evaluate()["Tweak-Hair.003"].head.x) < .001
wall.modifiers.remove(skin)

addon.switch_to_object_mode(ctx)
addon.select_active(ctx, meta)
layout = RecordingLayout()
addon.draw_active_bone_rule(layout, ctx, props, rule)
fields = [name for kind, name in layout.calls if kind in {"prop", "prop_search"}]
assert all(name in fields for name in ("tweak_collision", "tweak_collection", "tweak_radius"))
assert "dynamics_collision" not in fields
copy = addon.serialize_bone_rule(rule)
assert copy["tweak_collection"] == group.name and copy["tweak_collision"]
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "dependencies.dot"
    ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(path))
    assert 'color="red4"' not in path.read_text(encoding="utf-8")
bpy.ops.object.mode_set(mode="EDIT")
data.edit_bones["Hair"].tail = (6, 0, 0)
bpy.ops.object.mode_set(mode="OBJECT")
rig = generate()
assert abs(size() - 7.5) < 1e-5
addon.unregister()
print("TWEAK_COLLISION_AUTOMATIC_TANGENT_ROOT_OK")
