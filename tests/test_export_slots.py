"""Blender -b --factory-startup --python-exit-code 1 -P tests/test_export_slots.py."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_subdivide_weights import make_meta
from test_retarget_bake_ui import generate


def main():
    addon = load_addon()
    context = bpy.context
    scene = context.scene
    props = scene.shot_rig_props
    meta = make_meta()
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Bone"])
    rule.deform = rule.fk = True
    rig = generate(addon, meta, props)
    addon.switch_to_object_mode(context)
    addon.select_active(context, rig)
    # An unlinked recovery copy can still point back at the live RIG.
    # It must not replace the export buttons with the META orientation panel.
    backup = addon.meta_recovery_backup_for_rig(rig)
    assert backup is not None
    backup.shot_rig_orientation_target = rig
    assert addon.orientation_context_meta(context) is None
    assert addon.retarget_context_rig(context) == rig
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 1, 5

    def clip(name, motion=0.):
        rig.animation_data_create().action = None
        rig.location.x = 2.
        for frame, x in [(1, 0.), (5, 1.)]:
            if motion:
                rig.location.x = 2. + x * motion
                rig.keyframe_insert("location", frame=frame)
            bone = rig.pose.bones["FK-Bone"]
            bone.location.x = x
            bone.keyframe_insert("location", frame=frame)
        rig.animation_data.action.name = name
        scene.frame_set(5)

    prepare = bpy.ops.shot_rig.prepare_export_rig
    append = bpy.ops.shot_rig.add_export_action
    clip("Walk")
    assert prepare() == {"FINISHED"}, props.status_message
    output = rig.shot_rig_export_target
    data = output.animation_data
    act = data.action
    assert act.name == "Walk.001" and rig.animation_data.action.name == "Walk"
    assert data.action_slot.name_display == "Walk"
    rig.shot_rig_export_target = None
    clip("Jump")
    assert append() == {"FINISHED"}, props.status_message
    assert rig.shot_rig_export_target == output
    clips = addon.export_clips(output)
    assert [s.name_display for _, s in clips] == ["Walk", "Jump"]
    assert [a.name for a, _ in clips] == ["Walk.001","Jump.001"]
    assert not any(addon.object_motion(*clip) for clip in clips)
    assert append() == {"FINISHED"} and addon.export_clips(output) == clips
    handles = [(a.name,s.handle) for a,s in clips]
    rig.shot_rig_retarget_frame_end = 3
    source = rig.name
    assert bpy.ops.ed.undo_push(message="Before overwrite") == {"FINISHED"}
    assert append() == {"FINISHED"}
    assert bpy.ops.ed.undo_push(message="After overwrite") == {"FINISHED"}
    for op, end in [(bpy.ops.ed.undo, 5), (bpy.ops.ed.redo, 3)]:
        assert op() == {"FINISHED"}
        scene = context.scene
        props = scene.shot_rig_props
        rig = bpy.data.objects[source]
        output = rig.shot_rig_export_target
        data = output.animation_data
        act = data.action
        clips = addon.export_clips(output)
        assert [(a.name,s.handle) for a,s in clips] == handles
        assert addon.slot_range(*clips[0]) == (1,5)
        assert addon.slot_range(*clips[1]) == (1,end)
    rig.shot_rig_retarget_frame_end = 5
    assert prepare() == {"FINISHED"}
    other = rig.shot_rig_export_target
    assert other != output
    rig.shot_rig_export_target = None
    clip("Move", 4.)
    assert append() == {"CANCELLED"} and len(addon.export_clips(output)) == 2
    rig.shot_rig_export_target = output
    assert bpy.ops.ed.undo_push(message="Before new clip") == {"FINISHED"}
    assert append() == {"FINISHED"}, props.status_message
    assert len(other.animation_data.action.slots) == 1
    assert data.action != act and data.action_slot.name_display == "Move"
    assert bpy.ops.ed.undo_push(message="After new clip") == {"FINISHED"}
    source = rig.name
    assert bpy.ops.ed.undo() == {"FINISHED"}
    assert len(addon.export_clips(bpy.data.objects[source].shot_rig_export_target)) == 2
    assert bpy.ops.ed.redo() == {"FINISHED"}
    scene = context.scene
    rig = bpy.data.objects[source]
    output = rig.shot_rig_export_target
    data = output.animation_data
    act = data.action
    assert len(addon.export_clips(output)) == 3
    clip("Stop")
    assert append() == {"FINISHED"}
    for index in (2, 0, 2, 1, 2, 3, 2):
        act, slot = addon.export_clips(output)[index]
        addon.assign_clip(data, act, slot)
        curves = [f for f in addon.iter_action_fcurves(act, data.action_slot)
                  if f.data_path == "location" and f.array_index == 0]
        assert len(curves) == 1 and len(curves[0].keyframe_points) == (5 if index == 2 else 1)
        for f in (1, 3, 5):
            scene.frame_set(f)
            expected = 2. + (f - 1 if index == 2 else 0.)
            assert abs(output.matrix_world.translation.x - expected) < 1e-5, (index, f, output.location)
    addon.select_active(context, output)
    with TemporaryDirectory(prefix="shotrig_motion_") as folder:
        path = str(Path(folder) / "Motion.fbx")
        # Reject a non-DEF preview before writing a partial FBX.
        assert "Root" not in output.data.bones
        root = output.data.bones[0]
        original_name = root.name
        root.name = "Root"
        assert bpy.ops.shot_rig.export_fbx(filepath=path) == {"CANCELLED"}
        assert not Path(path).exists()
        root.name = original_name
        from io_scene_fbx import export_fbx_bin, parse_fbx
        original = export_fbx_bin.fbx_animations
        observed = []
        def watch_export(*_args):
            observed.append(export_fbx_bin.fbx_animations is original)

        bpy.app.handlers.frame_change_post.append(watch_export)
        try:
            assert bpy.ops.shot_rig.export_fbx(filepath=path, all_slots=True, include_meshes=False) == {"FINISHED"}
        finally:
            bpy.app.handlers.frame_change_post.remove(watch_export)
        assert observed and all(observed)
        document, _ = parse_fbx.parse(path)
        takes, = [element for element in document.elems if element.id == b"Takes"]
        assert [node.props[0] for node in takes.elems if node.id == b"Take"] == [b"Walk", b"Jump", b"Move", b"Stop"]
        assert data.action_slot.name_display == "Move"
        assert bpy.ops.shot_rig.export_fbx(filepath=path, all_slots=False, include_meshes=False) == {"FINISHED"}
        before = set(scene.objects)
        assert bpy.ops.shot_rig.import_fbx(filepath=path) == {"FINISHED"}
        imported, = set(scene.objects) - before
        assert set(imported.data.bones.keys()) == set(output.data.bones.keys())
        for f in (1, 3, 5):
            scene.frame_set(f)
            assert abs(imported.matrix_world.translation.x - (1. + f)) < 1e-5, imported.matrix_world
    with TemporaryDirectory(prefix="shotrig_save_") as folder:
        path = str(Path(folder) / "actions.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path,check_existing=False)
        bpy.ops.wm.open_mainfile(filepath=path)
        out = bpy.data.objects[source].shot_rig_export_target
        assert [s.name_display for a,s in addon.export_clips(out)] == ["Walk","Jump","Move","Stop"]
    addon.unregister()
    print("EXPORT_SLOT_MOTION_SELECTION_UNDO_OK")


if __name__ == "__main__":
    main()
