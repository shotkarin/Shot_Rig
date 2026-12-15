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
    return root.bone.length * root.custom_shape_scale_xyz.x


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
