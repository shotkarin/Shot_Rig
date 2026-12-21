"""Run in Blender --background --factory-startup. No input file required."""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon


def fixture():
    addon=load_addon()
    ctx=bpy.context
    props=ctx.scene.shot_rig_props
    data=bpy.data.armatures.new("Tail")
    meta=bpy.data.objects.new("META-Tail",data)
    ctx.scene.collection.objects.link(meta)
    addon.select_active(ctx,meta)
    bpy.ops.object.mode_set(mode="EDIT")
    for case in range(4):
        par=None
        for i in range(4):
            b=data.edit_bones.new(f"Tail{case}_{i}")
            b.head=(case*3,0,i)
            b.tail=(case*3,0,i+1)
            b.parent=par
            b.use_connect=bool(par and case%2)
            par=b
    bpy.ops.object.mode_set(mode="OBJECT")
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for case in range(4):
        rule=props.bone_rules.add()
        rule.bone_name=f"Tail{case}_0"
        rule.bone_uid=addon.ensure_unique_bone_uid(meta,data.bones[rule.bone_name])
        rule.include_children=rule.enabled=rule.deform=rule.fk=rule.damped_track=True
        rule.damped_track_influence=.9
        rule.tweak=case>=2
        rule.bbone_segments=5 if case>=2 else 1
    assert bpy.ops.shot_rig.generate()=={'FINISHED'},props.status_message
    rig=props.rig_object
    dyn=sys.modules[addon.__name__+'.dynamics']
    return addon, meta, rig, dyn


def main():
    addon, meta, rig, dyn = fixture()
    ctx = bpy.context
    scene = ctx.scene
    bones = rig.pose.bones
    assert len([b for b in bones if b.name.startswith("MCH-DYN-")]) == 16
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "dependencies.dot"
        ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(path))
        assert 'color="red4"' not in path.read_text(encoding="utf-8")
    root = bones["Root"]
    for frame, x in [(1, 0.), (5, .6), (9, .6), (13, 0.), (20, 0.)]:
        root.location.x = x
        root.keyframe_insert("location", frame=frame)
    source = rig.animation_data.action

    def sample(f):
        scene.frame_set(f)
        pose = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
        return [pose[f"DEF-Tail{c}_{i}"].tail.copy() for c in range(4) for i in range(4)]

    frames = range(1, 81)
    live = {f: sample(f) for f in frames}
    for i in range(0, 16, 4):
        assert live[5][i].x < live[1][i].x + .55
        assert (live[80][i+3] - live[1][i+3]).length < .001

    def compare(indices):
        return max((a-b).length for f in indices for a, b in zip(sample(f), live[f]))

    reverse = compare(reversed(frames))
    print("Reverse", reverse)
    assert reverse < 1e-5
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "tail.fbx")
        previous = set(scene.objects)
        assert bpy.ops.shot_rig.export_fbx(filepath=path, frame_start=1, frame_end=80,
                                          include_meshes=False) == {"FINISHED"}
        addon.switch_to_object_mode(ctx)
        assert bpy.ops.shot_rig.import_fbx(filepath=path) == {"FINISHED"}
        exported = next(o for o in set(scene.objects) - previous if o.type == "ARMATURE")
        assert {b.name for b in exported.data.bones if not b.parent} == {f"DEF-Tail{c}_0" for c in range(4)}
        assert set(exported.data.bones.keys()) == {
            f"DEF-Tail{c}_{i}" for c in range(4) for i in range(4)
        }
        error = 0.
        for f in frames:
            scene.frame_set(f)
            for c in range(4):
                for i in range(1, 4):
                    bone = exported.pose.bones[f"DEF-Tail{c}_{i}"]
                    pos = exported.matrix_world @ bone.head
                    error = max(error, (pos - live[f][c*4+i-1]).length)
        print("Export peak", error)
        assert error < 1e-4
        bpy.data.objects.remove(exported, do_unlink=True)
        addon.select_active(ctx, rig)
    rig.shot_rig_retarget_frame_start = 1
    rig.shot_rig_retarget_frame_end = 80
    assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="FK") == {"FINISHED"}, rig.shot_rig_retarget_status_message
    print("FK combined", dyn.is_baked(rig), compare(frames))
    assert rig.animation_data.action != source and not bpy.ops.shot_rig.bake_dynamics.poll()
    baked = compare([73, 1, 7, 19, 2, *frames])
    print("Baked", baked)
    assert baked < 1e-5
    rig.animation_data.action = source
    assert bpy.ops.shot_rig.bake_dynamics.poll()
    resumed = compare(frames)
    print("Resumed", resumed)
    assert resumed < 1e-5
    # Revisit a predicted frame after changing a key in the same Action.
    # A cold run from the same start must give the same *new* animation.
    scene.frame_set(1)
    root.location.x = -.35
    root.keyframe_insert("location", frame=5)
    edited = {f: sample(f) for f in range(1, 10)}
    assert (edited[5][0] - live[5][0]).length > .25
    dyn.restart(rig)
    for f, expected in edited.items():
        assert max((a-b).length for a,b in zip(sample(f), expected)) < 1e-5
    root.location.x = .6
    root.keyframe_insert("location", frame=5)
    dyn.restart(rig)
    assert compare(frames) < 1e-5
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    rules = scene.shot_rig_props.bone_rules
    chain_key = dyn.influence_key(rules[0])
    # This refresh intentionally keeps a manual override on the first chain.
    rules[0].keep_rig_overrides = rules[0].keep_rig_constraints = True
    rig[chain_key] = 0.
    rig.update_tag()
    rules[1].dynamics_damping = 1.
    rules[2].dynamics_stiffness = 1.
    rules[3].dynamics_gravity = 1.
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, scene.shot_rig_props.status_message
    changed = {f: sample(f) for f in frames}
    assert rig[chain_key] == 0.
    assert abs(changed[5][0].x - .6) < 1e-5
    for i in (4, 8, 12):
        assert max((live[f][i] - changed[f][i]).length for f in frames) > .001
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    for rule in rules:
        rule.keep_rig_overrides = rule.keep_rig_shapes = True
        rule.damped_track = False
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"CANCELLED"}
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, scene.shot_rig_props.status_message
    rig = scene.shot_rig_props.rig_object
    assert dyn.CONFIG not in rig and not bpy.ops.shot_rig.bake_dynamics.poll()
    assert not any(b.name.startswith("MCH-DYN-") for b in rig.data.bones)
    assert not rig.pose.bones["FK-Tail0_0"].custom_shape_transform
    addon.unregister()
    assert dyn.shot_rig_dynamics_frame not in bpy.app.handlers.frame_change_post
    assert dyn.shot_rig_dynamics_prepare not in bpy.app.handlers.frame_change_pre
    print("FK_DYNAMICS_4_TAILS_OK")


if __name__ == "__main__":
    main()
