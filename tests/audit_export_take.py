"""Run on Shot_Rig_Example.blend; pass --out DIR for engine fixtures."""
from pathlib import Path
import sys
import bpy
from io_scene_fbx import parse_fbx, export_fbx_bin

sys.path.insert(0, str(Path(__file__).parent))
from audit_example_export_rig import load_addon, snapshot, compare


def verify_file(path, name):
    root, _ = parse_fbx.parse(str(path))
    sections = {node.id: node.elems for node in root.elems}
    objects = sections[b"Objects"]
    stacks = [node.props[1].split(b"\x00")[0] for node in objects if node.id == b"AnimationStack"]
    takes = [node.props[0] for node in sections[b"Takes"] if node.id == b"Take"]
    assert stacks == takes == [name.encode()], (stacks, takes, name)
    root_id, = [node.props[0] for node in objects if node.id == b"Model"
                and node.props[1].split(b"\x00")[0] == b"Root"]
    assert not any(c.props[0] == b"OP" and c.props[2] == root_id for c in sections[b"Connections"])


def main():
    directory = Path(sys.argv[sys.argv.index("--out") + 1])
    directory.mkdir(exist_ok=True, parents=True)
    addon = load_addon()
    ctx = bpy.context
    scene = ctx.scene
    rig = bpy.data.objects["RIG-Shot_Rig"]
    addon.switch_to_object_mode(ctx)
    addon.set_pair_vertex_group_mode(bpy.data.objects["META-Shot_Rig"], rig, "RIG", discover=True)
    rig.hide_set(False)
    source = bpy.data.actions.get("RIG-Shot_RigAction") or rig.animation_data.action
    assert source and source.slots, "The example RIG needs an Action with a slot"
    rig.animation_data.action = source
    rig.animation_data.action_slot = source.slots[0]
    for key in rig.keys():
        if key.startswith(("shot_rig_ik_fk_", "shot_rig_stretch_")):
            rig[key] = True if "stretch" in key else 1.0
    rig.update_tag()
    root = rig.pose.bones["Root"]
    for frame, x in ((1, 0), (54, .7), (107, 0)):
        root.location.x = x
        root.keyframe_insert("location", frame=frame)
    names = [b.name for b in rig.data.bones if b.name.startswith("DEF-") and b.use_deform]
    writer = export_fbx_bin.fbx_animations
    for case, action in (("WithAction", source), ("NoAction", None)):
        addon.select_active(ctx, rig)
        scene.frame_set(1)
        rig.animation_data.action = action
        expected = action.slots[0].name_display if action and action.slots[0].name_display != rig.name else (
            action.name if action else rig.name)
        frames = range(1, 108 if action else 25)
        reference = {f:snapshot(rig, names, [], ctx, f) for f in frames}
        path = directory / (case + ".fbx")
        assert bpy.ops.shot_rig.export_fbx(filepath=str(path), frame_start=1, frame_end=frames.stop-1,
            correct_mesh=bool(action)) == {"FINISHED"}, scene.shot_rig_props.status_message
        assert export_fbx_bin.fbx_animations is writer
        assert rig.animation_data.action == action
        verify_file(path, expected)
        before = set(scene.objects)
        assert bpy.ops.shot_rig.import_fbx(filepath=str(path)) == {"FINISHED"}
        imported = set(scene.objects) - before
        arm, = [o for o in imported if o.type == "ARMATURE"]
        meshes = [o for o in imported if o.type == "MESH"]
        shapes = sum(len(o.data.shape_keys.key_blocks)-1 for o in meshes if o.data.shape_keys)
        anim = arm.animation_data
        curves = [f for f in addon.iter_action_fcurves(anim.action, anim.action_slot) if 'pose.bones["Root"]' in f.data_path]
        metrics = compare(reference, {f:snapshot(arm, names, [], ctx, f) for f in frames})
        print("TAKE", case, expected, anim.action.name, len(arm.data.bones), len(meshes),
              shapes, len(curves), "max joint position error", metrics[0], flush=True)
        assert len(meshes) == 3 and bool(shapes) == bool(action)
        assert not curves and metrics[0][0] < 3e-5
        assert anim.action.name == expected or anim.action.name.startswith(expected + ".")
        assert [b.name for b in arm.data.bones if not b.parent] == ["Root"]
        assert addon.export_targets(rig, arm) == {
            source: chain[0] for source, chain in addon.rig_deform_segment_map(rig).items()
        }
    addon.unregister()


if __name__ == "__main__":
    main()
