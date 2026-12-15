"""Native Blender: two interior controls, FK/IK/SPL, reversed anchor and fast refresh."""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_three_system_visibility import make_chain

addon = load_addon()
ctx = bpy.context
props = ctx.scene.shot_rig_props
meta = make_chain()
addon.switch_stored_rig_context(props, meta_obj=meta)
group = bpy.data.collections.new("Collision")
ctx.scene.collection.children.link(group)
mesh = bpy.data.meshes.new("Wall")
mesh.from_pydata([(-.115,-3,-1), (-.115,3,-1), (-.115,3,5), (-.115,-3,5)], [], [(0,1,2,3)])
wall = bpy.data.objects.new("Wall", mesh)
group.objects.link(wall)
for side in ("L", "R"):
    rule = props.bone_rules.add()
    rule.bone_name = "Upper." + side
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.include_children = rule.enabled = rule.deform = rule.tweak = True
    rule.fk = rule.damped_track = True
    rule.bbone_segments = 5
    rule.smooth_bb_angle = True
    rule.subdivide = 2
    rule.dynamics_collision = True
    rule.dynamics_radius = .08
    rule.dynamics_collection = group.name
    rule.keep_rig_overrides = rule.keep_rig_constraints = True
    if side == "L":
        rule.ik = rule.spline_ik = True
    else:
        rule.switch_direction = True

assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object
bones = rig.pose.bones
switch = addon.ik_fk_property_key(props.bone_rules[0])
dyn = sys.modules[addon.__name__ + ".dynamics"]
name = dyn.curve_contacts.NAME
assert name not in bones["TweakS-Upper.L"].constraints
assert name not in bones["TweakE-End.R"].constraints
assert name in bones["TweakS-Upper.R"].constraints
tweak = bones["Tweak-Upper.001.L"]
tweak.location.x = -.072
manual = tweak.location.copy()
factor = dyn.influence_key(props.bone_rules[0])
for blend, enabled in ((0., True), (.5, False), (1., False), (0., True)):
    rig[switch] = blend
    rig.update_tag()
    ctx.view_layer.update()
    assert (tweak.constraints[name].to_min_x > .01) == enabled
    assert tweak.location == manual
for influence in (0., 1.):
    rig[factor] = influence
    rig.update_tag()
    ctx.view_layer.update()
    assert (tweak.constraints[name].to_min_x > .01) == bool(influence)
    assert tweak.location == manual

with tempfile.TemporaryDirectory() as temp:
    graph = Path(temp) / "dependencies.dot"
    ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(graph))
    assert 'color="red4"' not in graph.read_text(encoding="utf-8")

for enabled in (False, True, True):
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    for rule in props.bone_rules:
        rule.dynamics_collision = enabled
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert sum(con.name.startswith(name) for b in bones for con in b.constraints) == (18 if enabled else 0)
    assert (dyn.curve_contacts.BINDINGS in rig) == enabled
    assert tweak.location == manual

addon.unregister()
print("CURVE_CONTACTS_SYSTEM_SWITCH_ANCHORS_REFRESH_OK")

