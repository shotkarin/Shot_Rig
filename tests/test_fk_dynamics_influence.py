"""Native Blender: FK-only UI, animated influence, legacy data and world gravity."""
import json
import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_fk_dynamics import fixture
from test_generated_system_ui import RecordingLayout


addon, meta, rig, dyn = fixture()
ui = sys.modules[addon.__name__ + ".generated_ui"]
ctx = bpy.context
scene = ctx.scene
props = scene.shot_rig_props
key = dyn.influence_key(props.bone_rules[0])
name = "FK-Tail0_0"
bone = rig.pose.bones[name]
assert key in rig and abs(rig[key] - .9) < 1e-6 and bone[key] == 1.
assert key not in rig.pose.bones["FK-Tail1_0"]
rig.data.bones.active = bone.bone
bone.select = True
layout = RecordingLayout()
ui.draw_generated_ui_tree(layout, ctx, props, rig)
assert layout.calls.count(("prop", addon.id_property_path(key))) == 2, layout.calls
assert not any("set_chain_system" in str(call) for call in layout.calls)
assert sum(dyn.INFLUENCE_PREFIX in str(call) for call in layout.calls) == 5

# Recreate a 0.60.0 rig. Update the scalar settings and migrate without rebuilding.
links = json.loads(rig[dyn.CONFIG])
for link in links:
    del rig.pose.bones[link[0]][link[3]]
    link[3] = .9
del rig[key]
rig[dyn.CONFIG] = json.dumps(links)
dyn.restart(rig)
scene.frame_set(2)
addon.switch_to_object_mode(ctx)
addon.select_active(ctx, meta)
props.bone_rules[0].dynamics_gravity = 1.
layout = RecordingLayout()
addon.draw_active_bone_rule(layout, ctx, props, props.bone_rules[0])
fields = {field.removeprefix("shot_rig_block_") for kind, field in layout.calls if kind == "prop"}
assert "damped_track_influence" not in fields
assert {"dynamics_gravity", "dynamics_stiffness", "dynamics_damping"} <= fields, fields
copy = addon.serialize_bone_rule(props.bone_rules[0])
assert copy["dynamics_gravity"] == 1. and copy["damped_track"]
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
bone = rig.pose.bones[name]
assert key in rig and key in bone
rig.rotation_euler.y = math.pi / 2
rig[key] = 1.
rig.update_tag()
dyn.restart(rig)
scene.frame_set(1)


def angle():
    ctx.view_layer.update()
    posed = rig.evaluated_get(ctx.evaluated_depsgraph_get())
    b = posed.pose.bones["DEF-Tail0_0"]
    axis = posed.matrix_world.to_3x3() @ (b.tail - b.head)
    return math.degrees(math.atan2(-axis.z, axis.x))


full = math.degrees(math.atan(180. / (4. + 26. * .45) ** 2))
print("Gravity, expected / actual:", full, angle())
assert abs(angle() - full) < .001
for chain, local in ((.8, .5), (1., 0.), (0., 1.), (1., 1.)):
    rig[key], bone[key] = chain, local
    rig.update_tag()
    value = angle()
    print("Influence", chain, local, value)
    assert abs(value - full * chain * local) < .001
    assert rig.pose.bones["FK-Tail0_1"][key] == 1.

for frame, chain, local in ((1, 0., 1.), (11, 1., .5)):
    scene.frame_set(frame)
    rig[key], bone[key] = chain, local
    rig.update_tag()
    assert bpy.ops.shot_rig.key_controls() == {"FINISHED"}, props.status_message

samples = {}
for f in range(1, 12):
    scene.frame_set(f)
    samples[f] = angle()
    assert abs(samples[f] - full * rig[key] * bone[key]) < .001
assert abs(samples[6] - full * .5 * .75) < .001
print("Animated", samples[1], samples[6], samples[11])
dyn.bake(ctx, rig, 1, 11)
assert dyn.is_baked(rig)
assert not list(dyn.live_bone_factors(rig))
for f in (7, 1, 5, 11):
    scene.frame_set(f)
    assert abs(angle() - samples[f]) < .001
addon.unregister()
print("FK_DYNAMICS_INFLUENCE_OK")
