"""Blender: one subdivided strand, local dynamics, Root, and both build paths."""
import json
import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_generated_system_ui import RecordingLayout

addon = load_addon()
dyn = sys.modules[addon.__name__ + ".dynamics"]
ui = sys.modules[addon.__name__ + ".generated_ui"]
ctx = bpy.context
scene = ctx.scene
props = scene.shot_rig_props
data = bpy.data.armatures.new("Strand")
meta = bpy.data.objects.new("META-Strand", data)
scene.collection.objects.link(meta)
addon.select_active(ctx, meta)
bpy.ops.object.mode_set(mode="EDIT")
data.edit_bones.new("Hair").tail = (0, 1, 0)
bpy.ops.object.mode_set(mode="OBJECT")
addon.switch_stored_rig_context(props, meta_obj=meta)
rule = props.bone_rules.add()
rule.bone_name = "Hair"
rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones["Hair"])
rule.fk = rule.target = False
rule.enabled = rule.deform = rule.tweak = rule.tweak_dynamics = True
rule.subdivide, rule.bbone_segments = 6, 5
rule.tweak_gravity = 1.
group = bpy.data.collections.new("Collision")
scene.collection.children.link(group)
wall = bpy.data.meshes.new("Wall")
wall.from_pydata([(-1,.94,-.04), (1,.94,-.04), (1,2,-.04), (-1,2,-.04)], [], [(0,1,2,3)])
obj = bpy.data.objects.new("Wall", wall)
group.objects.link(obj)
obj.location.z = -5
rule.tweak_collision = True
rule.tweak_collection, rule.tweak_radius = group.name, .015


def generate(fast=False):
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
    return props.rig_object


rig = generate()
root = rig.data.collections_all["Root"]
assert addon.rig_visibility_collections(rig.data)["CONTROLS"] == [root]
for visible in (False, True):
    assert bpy.ops.shot_rig.toggle_global_visibility(group="CONTROLS") == {"FINISHED"}
    assert root.is_visible == visible
    assert any(c.is_visible_effectively for c in rig.data.bones["Root"].collections) == visible

tk, fk = dyn.tweak_dynamics.key(rule), dyn.influence_key(rule)
tr, fr = map(dyn.collisions.radius_key, (tk, fk))
path = json.loads(rig[dyn.tweak_dynamics.CONFIG])[0][1]
assert len(path) == 8 and tk not in rig.pose.bones[path[0]]
joint, tip = path[3], path[-1]


def panel(name, key, radius):
    bone = rig.pose.bones[name]
    if not any(c.is_visible_effectively for c in bone.bone.collections):
        assert bpy.ops.shot_rig.toggle_global_visibility(group="TWEAK") == {"FINISHED"}
    rig.data.bones.active = bone.bone
    bone.select = True
    assert ctx.active_pose_bone == bone, (name, ctx.active_pose_bone, tuple(bone.keys()))
    props.generated_ui_active_rule_index = -1
    addon.shot_rig_context_sync_timer()
    assert props.generated_ui_active_block_kind == "SYSTEM"
    assert props.generated_ui_active_rule_index == 0
    layout = RecordingLayout()
    ui.draw_generated_ui_tree(layout, ctx, props, rig)
    assert layout.calls.count(("prop", addon.id_property_path(key))) == 2, layout.calls
    assert layout.calls.count(("prop", addon.id_property_path(radius))) == 1
    assert bone.id_properties_ui(radius).as_dict()["subtype"] == "DISTANCE"


def point(name):
    rig.update_tag()
    ctx.view_layer.update()
    return rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones[name].head.copy()


def angle():
    d = point(joint) - point(path[2])
    return math.atan2(-d.z, d.y)


panel(joint, tk, tr)
rig.data.bones.active = rig.data.bones[path[0]]
rig.pose.bones[path[0]].select = True
props.generated_ui_active_rule_index = -1
addon.shot_rig_context_sync_timer()
assert props.generated_ui_active_rule_index == 0
props.generated_ui_active_rule_index = -1
addon.shot_rig_context_sync_timer()
assert props.generated_ui_active_rule_index == -1  # manual deselection sticks
full = angle()
assert full > .01, full
for chain, local in ((.8, .5), (1., 0.), (0., 1.), (1., 1.)):
    rig[tk], rig.pose.bones[joint][tk] = chain, local
    assert abs(angle() - full * chain * local) < 1e-5, (chain, local, angle(), full)
    assert rig.pose.bones[tip][tk] == 1.

rule.tweak_gravity = 0.
generate(True)
obj.location.z = 0
dyn.restart(rig)
scene.frame_set(2)
assert abs(point(tip).z) < 1e-5
rig.pose.bones[tip][tr] = .07
assert point(tip).z >= .0299, point(tip)
rig.pose.bones[tip][tk] = 0.
assert abs(point(tip).z) < 1e-5
rule.fk = rule.damped_track = rule.dynamics_collision = True
rule.dynamics_collection, rule.dynamics_radius = group.name, .015
generate()
panel("FK-Hair", fk, fr)
rig[tk] = 0.
rig.pose.bones["FK-Hair"][fr] = .07
assert point(tip).z >= .0299, point(tip)

rule.keep_rig_overrides = rule.keep_rig_constraints = True
rule.rig_chain_name = "Tail"
rule.tweak_radius = .025
rig[fk], rig[tk] = .6, .7
rig.pose.bones[joint][tk], rig.pose.bones[joint][tr] = .2, .08
rig.pose.bones["FK-Hair"][fk] = .4
for fast in (True, False):
    generate(fast)
    assert props.bone_rules[0].rig_chain_name == "Tail"
    assert (rig[fk], rig[tk]) == (.6, .7)
    assert rig.pose.bones[joint][tk] == .2 and rig.pose.bones["FK-Hair"][fk] == .4
    assert rig.pose.bones[joint][tr] == .08 and rig.pose.bones["FK-Hair"][fr] == .07
    assert abs(rig.pose.bones[tip][tr] - .025) < 1e-6
    assert "rig_chain_property_name" not in addon.serialize_bone_rule(props.bone_rules[0])
props.bone_rules[0].keep_rig_constraints = False
for fast in (True, False):
    props.bone_rules[0].rig_chain_name = "Temp"
    rig[tk] = rig[fk] = .5
    rig.pose.bones[joint][tk] = .2
    rig.pose.bones[joint][tr] = .35
    generate(fast)
    assert props.bone_rules[0].rig_chain_name == "Hair"
    assert rig[tk] == 1. and abs(rig[fk] - .9) < 1e-6
    assert rig.pose.bones[joint][tk] == 1. and abs(rig.pose.bones[joint][tr] - .025) < 1e-6

for frame, value in ((1, .2), (7, .8)):
    scene.frame_set(frame)
    rig.pose.bones[joint][tk] = value
    rig.pose.bones[joint][tr] = value / 10
    assert bpy.ops.shot_rig.key_controls() == {"FINISHED"}
scene.frame_set(4)
assert abs(rig.pose.bones[joint][tk] - .5) < 1e-5
assert abs(rig.pose.bones[joint][tr] - .05) < 1e-5
for fast in (True, False):
    generate(fast)
    ctx.view_layer.update()
    assert abs(rig.pose.bones[joint][tk] - .5) < 1e-5, (fast, rig.pose.bones[joint][tk])
    assert abs(rig.pose.bones[joint][tr] - .05) < 1e-5
    scene.frame_set(7)
    assert abs(rig.pose.bones[joint][tk] - .8) < 1e-5
    assert abs(rig.pose.bones[joint][tr] - .08) < 1e-5
    scene.frame_set(4)
props.bone_rules[0].tweak_collision = False
generate(True)
assert tr not in rig.pose.bones[joint]
props.bone_rules[0].tweak_dynamics = False
generate(True)
assert tk not in rig and tk not in rig.pose.bones[joint]
print("ROOT_TWEAK_FK_LOCAL_SETTINGS_KEEP_AND_KEYS_OK")
addon.unregister()
