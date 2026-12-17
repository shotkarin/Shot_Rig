"""Blender native regression: a single META bone, no FK rig, sixteen dynamic links."""

import importlib
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_generated_system_ui import RecordingLayout


addon = load_addon()
dyn = importlib.import_module(addon.__name__ + ".dynamics")
td = dyn.tweak_dynamics
ctx = bpy.context
scene = ctx.scene
props = scene.shot_rig_props
data = bpy.data.armatures.new("Whip")
meta = bpy.data.objects.new("META-Whip", data)
scene.collection.objects.link(meta)
addon.select_active(ctx, meta)
bpy.ops.object.mode_set(mode="EDIT")
bone = data.edit_bones.new("Tail")
bone.head, bone.tail = (0, 0, 0), (0, 1, 0)
bpy.ops.object.mode_set(mode="OBJECT")
addon.switch_stored_rig_context(props, meta_obj=meta)
rule = props.bone_rules.add()
rule.bone_name = "Tail"
rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones["Tail"])
assert not rule.tweak_dynamics
rule.enabled = rule.deform = rule.tweak = rule.tweak_dynamics = True
rule.fk = False
rule.bbone_segments, rule.subdivide = 5, 15
assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object
bones = rig.pose.bones
root = bones["Root"]
root.rotation_mode = "XYZ"
for frame, angle in ((1, 0), (2, -math.pi / 2), (60, -math.pi / 2)):
    root.rotation_euler.z = angle
    root.keyframe_insert("rotation_euler", frame=frame)
dyn.restart(rig)
key = td.key(rule)
assert key in rig and rig[key] == 1.
assert addon.serialize_bone_rule(rule)["tweak_dynamics"]
assert len(td.Chains(rig).driven) == 16
assert not any(b.name.startswith("FK-") for b in bones)
layout = RecordingLayout()
ui = importlib.import_module(addon.__name__ + ".generated_ui")
ui.draw_generated_ui_tree(layout, ctx, props, rig)
assert ("prop", addon.id_property_path(key)) in layout.calls, layout.calls


def sample(frame):
    scene.frame_set(frame)
    pose = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
    chain = [b for b in pose if b.name.startswith("DEF-")]
    assert len(chain) == 16
    assert max(abs(b.length * 16 - 1) for b in chain) < 1e-4
    return [b.tail.copy() for b in chain]


def error(frames):
    return max((a - b).length for f in frames for a, b in zip(sample(f), live[f]))


live = {f: sample(f) for f in range(1, 61)}
jump = (live[1][-1] - live[2][-1]).length
assert 0.1 < jump < 0.3
assert live[2][0].x * 16 > live[2][-1].x
assert (live[60][-1] - Vector((1, 0, 0))).length < .0001
assert error(reversed(live)) < .00001
original = rig.animation_data.action
rig.shot_rig_retarget_frame_start = 1
rig.shot_rig_retarget_frame_end = 60
assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}
assert dyn.is_baked(rig) and error(live) < .00001
rig.animation_data.action = original
rig[key] = 0.
rig.update_tag()
assert abs((sample(1)[-1] - sample(2)[-1]).length - math.sqrt(2)) < .0001
print("Single bone tip jump", jump)

rig[key] = .65
rig.update_tag()
tweak = bones["Tweak-Tail.006"]
tweak.location.z = .03
manual = tweak.location.copy()
names = set(rig.data.bones.keys())
for enabled in (True, False, True):
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    rule.tweak_gravity = 1.
    rule.tweak_dynamics = enabled
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert props.rig_object == rig and names == set(rig.data.bones.keys())
    assert tweak.location == manual
    assert (td.CONFIG in rig) == enabled and (dyn.CONFIG in rig) == enabled
    if enabled:
        scene.frame_set(1)
        tip = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones["TweakE-Tail"].head
        assert tip.z < -.1, tip[:]
    else:
        assert not any(td.NAME in b.constraints for b in bones)

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "graph.dot"
    ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(path))
    assert 'color="red4"' not in path.read_text(encoding="utf-8")
addon.unregister()
print("TWEAK_DYNAMICS_OK")
