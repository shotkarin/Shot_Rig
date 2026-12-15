"""Shared armature: a moving, deforming collider and a middle-of-link impact."""
from pathlib import Path
import math
import sys
import tempfile

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
from test_fk_dynamics import fixture


addon, meta, rig, dyn = fixture()
ctx = bpy.context
scene = ctx.scene
props = scene.shot_rig_props
addon.switch_to_object_mode(ctx)
group = bpy.data.collections.new("Shoulder")
scene.collection.children.link(group)
addon.select_active(ctx, meta)
rule = props.bone_rules[0]
rule.dynamics_collision = True
rule.dynamics_collection = group.name
rule.dynamics_radius = .035
props.bone_rules[1].damped_track = False
assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object
addon.switch_to_object_mode(ctx)
bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=.18, location=(.38,0.,.54))
body = ctx.object
group.objects.link(body)
mesh = body.data
body.shape_key_add(name="Basis")
key = body.shape_key_add(name="Shoulder Flex")
for v in key.data:
    v.co.x *= 1.26
    v.co.z *= .86
body.vertex_groups.new(name="DEF-Tail1_0").add(list(range(len(mesh.vertices))), 1., "REPLACE")
mod = body.modifiers.new("Body Rig","ARMATURE")
mod.object = rig
control = rig.pose.bones["FK-Tail1_0"]
for f, x, amount in [(1,0.,0.),(18,-.245,0.),(35,-.245,1.),(50,-.22,.55),(72,0.,0.)]:
    control.location.x = x
    control.keyframe_insert("location",frame=f)
    key.value = amount
    key.keyframe_insert("value",frame=f)
dyn.restart(rig)
gaps, xs, deflection, drifts, sharp = [], [], [], [], []
for f in range(1,73):
    scene.frame_set(f)
    graph = ctx.evaluated_depsgraph_get()
    r = rig.evaluated_get(graph)
    sphere = body.evaluated_get(graph)
    pts = [sphere.matrix_world @ v.co for v in sphere.data.vertices]
    xs.append(min(v.x for v in pts))
    tree = BVHTree.FromPolygons(pts, [tuple(p.vertices) for p in sphere.data.polygons])
    b = r.pose.bones["DEF-Tail0_0"]
    start, end = r.matrix_world @ b.head, r.matrix_world @ b.tail
    if tree.ray_cast(start, (end-start).normalized(), (end-start).length)[0] is not None:
        sharp.append(f)
    gap = min(tree.find_nearest(start.lerp(end, i/256))[3] for i in range(257))
    gaps.append(gap)
    deflection.append(end.x)
    if f in (1,18,35,50,72):
        print("CONTACT",f,xs[-1],end[:],gap)
    for _ in range(2):
        ctx.view_layer.update()
    current = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones["DEF-Tail0_0"].tail
    drifts.append((current-end).length)
world = dyn._states[rig.session_uid].contacts
print("minimum clearance", min(gaps), "crossings", sharp, "max stationary drift", max(drifts))
assert body.session_uid in world.cache
assert min(xs) < -.08 and max(xs) > .18
assert not sharp and min(deflection) < -.18 and max(drifts) < .00001
assert min(gaps) >= .0349
assert abs(deflection[-1]) < .02
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "dependencies.dot"
    ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(path))
    assert 'color="red4"' not in path.read_text(encoding="utf-8")
print("SKIN CONTACT NO CYCLES OK")
addon.unregister()
