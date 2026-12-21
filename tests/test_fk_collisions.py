"""Native Blender: evaluated surfaces, paused edits, feedback, bake and playback."""
from pathlib import Path
import math
import sys
import tempfile
import time

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_fk_dynamics import fixture
from test_generated_system_ui import RecordingLayout


def make_surface(group, name, z, divisions=1):
    mesh = bpy.data.meshes.new(name)
    n = divisions + 1
    verts = [(-1. + 6. * x / divisions, -2. + 4. * y / divisions, 0.)
             for y in range(n) for x in range(n)]
    faces = [(i, i+1, i+n+1, i+n) for y in range(divisions)
             for x in range(divisions) for i in [y*n+x]]
    mesh.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new(name, mesh)
    group.objects.link(obj)
    obj.location.z = z
    obj.shape_key_add(name="Basis")
    edge = obj.shape_key_add(name="Raise edge")
    for v in edge.data:
        v.co.z = v.co.x * .12
    return obj, edge


def setup(divisions=1):
    addon, meta, rig, dyn = fixture()
    ctx = bpy.context
    scene = ctx.scene
    props = scene.shot_rig_props
    outer = bpy.data.collections.new("Collision")
    scene.collection.children.link(outer)
    nested = bpy.data.collections.new("Proxies")
    outer.children.link(nested)
    body, edge = make_surface(nested, "Body", -1.7, divisions)
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    rule = props.bone_rules[0]
    rule.dynamics_gravity = .75
    rule.dynamics_collision = True
    rule.dynamics_collection = outer.name
    rule.dynamics_radius = .04
    panel = RecordingLayout()
    addon.draw_active_bone_rule(panel, ctx, props, rule)
    fields = [name.removeprefix("shot_rig_block_") for kind, name in panel.calls if kind.startswith("prop")]
    i = fields.index("dynamics_gravity")
    assert fields[i+1:i+5] == ["dynamics_fields","dynamics_collision","dynamics_collection","dynamics_radius"], fields
    assert addon.serialize_bone_rule(rule)["dynamics_collection"] == outer.name
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    rig.rotation_euler.y = math.pi / 2
    rig.update_tag()
    for f, z, value in [(1,-2.1,0.), (20,-.35,0.), (40,-.35,1.), (60,-.65,.3), (80,-2.1,0.)]:
        body.location.z = z
        body.keyframe_insert("location", frame=f)
        edge.value = value
        edge.keyframe_insert("value", frame=f)
    dyn.restart(rig)
    scene.frame_set(1)
    return addon, meta, rig, dyn, body, edge


def sample(ctx, rig, body):
    graph = ctx.evaluated_depsgraph_get()
    r = rig.evaluated_get(graph)
    mesh = body.evaluated_get(graph)
    origin, vx, vy = (mesh.matrix_world @ mesh.data.vertices[i].co
                      for i in (0, 1, len(mesh.data.vertices)-1))
    normal = (vx-origin).cross(vy-origin).normalized()
    points = []
    for i in range(4):
        b = r.pose.bones["DEF-Tail0_" + str(i)]
        start, end = r.matrix_world @ b.head, r.matrix_world @ b.tail
        assert abs((end-start).length - 1.) < .00002, (i, start, end)
        if points:
            assert (points[-1] - start).length < .00002, (i, start, points)
        points.extend((start, end))
    return min((p-origin).dot(normal) for p in points), points


def main():
    addon, meta, rig, dyn, body, edge = setup(15)
    ctx = bpy.context
    scene = ctx.scene
    state = dyn._states[rig.session_uid]
    print("Surfaces", len(state.contacts.cache), "Driven", sorted(state.contacts.driven)[:8])
    assert len(state.contacts.cache) == 1
    assert "DEF-Tail0_0" in state.contacts.driven
    assert "Root" not in state.contacts.driven
    times, live, gaps = [], {}, []
    for f in range(1,81):
        t = time.perf_counter()
        scene.frame_set(f)
        gap, live[f] = sample(ctx, rig, body)
        times.append(1000*(time.perf_counter() - t))
        gaps.append(gap)
        if f in (1, 20, 40, 60, 80):
            print("Pose", f, gap, live[f][-1][:])
    print("CONTACT", min(gaps), "bad frames", [i+1 for i,g in enumerate(gaps) if g < .03998],
          "mean/p95 ms", sum(times)/len(times), sorted(times)[75])
    assert .03998 <= min(gaps) < .041
    assert (live[40][-1] - live[20][-1]).length > .3

    def compare(indices):
        error = 0.
        for f in indices:
            scene.frame_set(f)
            _, actual = sample(ctx, rig, body)
            error = max(error, max((a-b).length for a,b in zip(actual,live[f])))
        return error

    reverse = compare(range(80,0,-1))
    print("Reverse",reverse)
    assert reverse < .00002
    action = dyn.bake(ctx, rig, 1, 80)
    baked = compare([72, 24, 2, 1, *range(1,81)])
    print("Baked",baked)
    assert baked < .00002
    rig.animation_data.action = None
    bpy.data.actions.remove(action)
    body.animation_data_clear()
    body.data.shape_keys.animation_data_clear()
    body.location.z = -.3
    edge.value = 0.
    scene.frame_set(4)
    gap, before = sample(ctx, rig, body)
    assert gap >= .03998
    body.location.z = -.19
    ctx.view_layer.update()
    gap, moved = sample(ctx, rig, body)
    print("Paused transform", gap)
    assert gap >= .03998 and (moved[-1]-before[-1]).length > .09
    edge.value = 1.
    ctx.view_layer.update()
    gap, morphed = sample(ctx, rig, body)
    print("Paused deformation", gap)
    assert gap >= .03998 and (morphed[-1]-moved[-1]).length > .3
    for scale in ((1.2, 1.2, 1.2), (1.3, .8, 1.1), (-1.3, .8, 1.1)):
        body.scale = scale
        body.rotation_euler.y = -.03
        ctx.view_layer.update()
        # Mirroring reverses the winding of the independent reference plane.
        if scale[0] > 0.:
            assert sample(ctx, rig, body)[0] >= .03998
        else:
            assert min(p.z for p in sample(ctx, rig, body)[1]) >= -.7
    body.rotation_euler.y = 0.
    body.scale = (1., 1., 1.)
    body.location.z = -.4
    edge.value = 0.
    scene.render.fps = 60
    steady = []
    for f in range(1,151):
        scene.frame_set(f)
        if f > 90:
            steady.append(sample(ctx, rig, body)[1])
    jitter = max((a-b).length for row in steady for a,b in zip(row,steady[-1]))
    print("Stationary jitter", jitter)
    assert jitter < .00001
    bad, _ = make_surface(body.users_collection[0], "Hair", -.1)
    bad.vertex_groups.new(name="DEF-Tail0_0").add([0,1,2,3], 1., "REPLACE")
    bad.modifiers.new("Armature", "ARMATURE").object = rig
    scene.frame_set(5)
    world = dyn._states[rig.session_uid].contacts
    assert bad.session_uid not in world.cache
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "dependencies.dot"
        ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(path))
        assert 'color="red4"' not in path.read_text(encoding="utf-8")
    print("No dependency cycles")
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    props = scene.shot_rig_props
    props.bone_rules[0].dynamics_collection = ""
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}
    body.modifiers.new("Physics", "COLLISION")
    scene.frame_set(6)
    assert sample(ctx, rig, body)[0] >= .03998
    assert set(dyn._states[rig.session_uid].contacts.cache) == {body.session_uid}
    body.collision.use = False
    scene.frame_set(7)
    assert not dyn._states[rig.session_uid].contacts.cache
    body.collision.use = True
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    props.bone_rules[0].dynamics_collection = "Missing collection"
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}
    scene.frame_set(8)
    assert not dyn._states[rig.session_uid].contacts.cache
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    props.bone_rules[0].dynamics_collision = False
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert dyn.collisions.SETTINGS not in rig
    scene.frame_set(9)
    assert sample(ctx,rig,body)[0] < -.25
    addon.unregister()
    print("FK_COLLISION_OK")


if __name__ == "__main__":
    main()
