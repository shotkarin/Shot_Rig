"""Native Blender: sleeping, animated parents, disabled paths and manual changes."""
import sys
from pathlib import Path
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon

addon = load_addon()
dyn = sys.modules[addon.__name__ + ".dynamics"]
td = dyn.tweak_dynamics
ctx = bpy.context
scene = ctx.scene
props = scene.shot_rig_props
data = bpy.data.armatures.new("Test")
meta = bpy.data.objects.new("META-Test", data)
scene.collection.objects.link(meta)
addon.select_active(ctx, meta)
bpy.ops.object.mode_set(mode="EDIT")
for i in range(2):
    b = data.edit_bones.new(f"Tail{i}")
    b.head, b.tail = (i, 0, 0), (i, 1, 0)
bpy.ops.object.mode_set(mode="OBJECT")
addon.switch_stored_rig_context(props, meta_obj=meta)
for b in data.bones:
    rule = props.bone_rules.add()
    rule.bone_name = b.name
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, b)
    rule.enabled = rule.deform = rule.tweak = rule.tweak_dynamics = True
    rule.fk = False
    rule.smooth_bb_angle = True
    rule.bbone_segments = 5
assert bpy.ops.shot_rig.generate() == {"FINISHED"}
rig = props.rig_object
driver = bpy.data.objects.new("Animated parent", None)
scene.collection.objects.link(driver)
con = rig.pose.bones["Root"].constraints.new("COPY_LOCATION")
con.target = driver
for f, x in [(1, 0.), (3, 0.), (4, .25), (5, .45)]:
    driver.location.x = x
    driver.keyframe_insert("location", frame=f)
dyn.restart(rig)
calls = []
original = td.advance


def record(*args):
    calls.append(args[0][0].x)
    return original(*args)


td.advance = record
scene.frame_set(1)
calls.clear()
scene.frame_set(2)
scene.frame_set(3)
assert not calls, calls
scene.frame_set(4)
assert len(calls) == 2, calls
tip = rig.pose.bones["TweakE-Tail0"]
assert tip.head.x < .25
scene.frame_set(5)
assert tip.constraints[td.NAME].influence == 1.
for rule in props.bone_rules:
    rig[td.key(rule)] = 0.
rig.update_tag()
calls.clear()
scene.frame_set(6)
assert not calls and not tip.constraints[td.NAME].influence
rig[td.key(props.bone_rules[0])] = 1.
rig.update_tag()
scene.frame_set(7)
assert len(calls) == 1 and tip.constraints[td.NAME].influence == 1.
before = tip.head.copy()
tip.location.z = .1
ctx.view_layer.update()
assert tip.constraints[td.NAME].influence == 1.
assert len(calls) == 2 and (tip.head - before).length > .001
assert abs((tip.head - rig.pose.bones["TweakS-Tail0"].head).length_squared - 1.01) < 1e-5
td.advance = original
addon.unregister()
assert dyn.shot_rig_dynamics_prepare not in bpy.app.handlers.frame_change_pre
assert dyn.shot_rig_dynamics_pose_prepare not in bpy.app.handlers.depsgraph_update_pre
print("DYNAMICS_IDLE_WAKE_OK")
