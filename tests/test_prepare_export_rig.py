"""Exercise the new export operator in native Blender on a generated rig."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_three_system_visibility import make_chain


def bound_mesh(scene, rig, name, preserve_volume):
    data = bpy.data.meshes.new(name)
    data.from_pydata([(.1, -.15, 1.45), (.1, .1, 1.55), (-.1, 0, 1.7)], [], [(0, 1, 2)])
    mesh = bpy.data.objects.new(name, data)
    scene.collection.objects.link(mesh)
    mesh.parent = rig
    group = mesh.vertex_groups.new(name="DEF-Lower.L")
    group.add((0, 1, 2), 1.0, "REPLACE")
    armature = mesh.modifiers.new("Skin", "ARMATURE")
    armature.object = rig
    armature.use_deform_preserve_volume = preserve_volume
    return mesh


def main():
    addon = load_addon()
    context = bpy.context
    scene = context.scene
    props = scene.shot_rig_props
    meta = make_chain()
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Upper.L"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk = rule.ik = rule.deform = rule.tweak = True
    rule.include_children = True
    rule.bbone_segments = 3
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    assert bpy.ops.shot_rig.prepare_export_rig.poll()
    mesh = bound_mesh(scene, rig, "LinearSkin", False)
    bound_mesh(scene, rig, "DualQuaternionSkin", True)
    addon.switch_to_object_mode(context)
    addon.select_active(context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    rig[addon.ik_fk_property_key(rule)] = 1.0
    rig[addon.stretch_property_key(rule)] = True
    target = rig.pose.bones["IK-End_Target.L"]
    root = rig.pose.bones["Root"]
    target.rotation_mode = "XYZ"
    for frame, x, extend in ((3, .0, .0), (6, -.2, .8), (9, .3, .55)):
        target.location = (x, extend, .2 * x)
        target.rotation_euler = (x, 0.0, 1.2 * x)
        target.keyframe_insert("location", frame=frame)
        target.keyframe_insert("rotation_euler", frame=frame)
        root.location = (.5 * x, 0.0, .1 * (frame - 3))
        root.keyframe_insert("location", frame=frame)
    source_action = rig.animation_data.action
    source_action.name = "Прыжок.003"
    bone_names = [bone.name for bone in rig.data.bones if bone.use_deform and bone.name.startswith("DEF-")]
    source_topology = [(b.name, b.parent.name if b.parent else "", b.use_connect) for b in rig.data.bones]
    original_mods = tuple(mesh.modifiers)
    original_groups = [g.name for g in mesh.vertex_groups]
    original_curves = [(f.data_path, f.array_index, [tuple(p.co) for p in f.keyframe_points])
                       for f in addon.iter_action_fcurves(source_action, rig.animation_data.action_slot)]
    rig.shot_rig_retarget_only_selected = True  # Export always takes the complete skeleton.
    assert not rig.shot_rig_export_shape_corrections
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 3, 9
    scene.frame_set(5, subframe=.25)
    assert bpy.ops.ed.undo_push(message="Before Create Preview") == {"FINISHED"}
    assert bpy.ops.shot_rig.prepare_export_rig() == {"FINISHED"}, props.status_message
    assert context.mode == "POSE" and context.active_object == rig
    assert scene.frame_current == 5 and scene.frame_subframe == .25
    assert "Preserve Volume" in props.status_message
    output = bpy.data.objects[f"EXPORT-{addon.get_base_name(rig.name)}"]
    skin = bpy.data.objects["EXPORT-LinearSkin"]
    assert not bpy.data.objects["EXPORT-DualQuaternionSkin"].modifiers["Skin"].use_deform_preserve_volume
    assert bpy.data.objects["DualQuaternionSkin"].modifiers["Skin"].use_deform_preserve_volume
    assert skin.data != mesh.data and skin.parent == output and skin.modifiers["Skin"].object == output
    assert [g.name for g in mesh.vertex_groups] == original_groups and tuple(mesh.modifiers) == original_mods
    assert [g.name for g in skin.vertex_groups] == original_groups and skin.data.shape_keys is None
    expected_parents = {name: next((p.name for p in rig.data.bones[name].parent_recursive if p.name in bone_names), "Root")
                        for name in bone_names}
    expected_parents["Root"] = None
    assert {bone.name: bone.parent.name if bone.parent else None for bone in output.data.bones} == expected_parents
    assert not output.data.bones["Root"].use_deform
    assert output.data.bones["Root"].hide and not root.bone.hide
    assert not any('pose.bones["Root"]' in f.data_path for f in addon.iter_action_fcurves(
        output.animation_data.action, output.animation_data.action_slot))
    collection = output.users_collection[0]
    assert collection.name == output.name
    assert all(not b.use_connect for b in output.data.bones) and all(not b.constraints for b in output.pose.bones)
    assert rig.animation_data.action == source_action and output.animation_data.action is not source_action
    assert original_curves == [(f.data_path, f.array_index, [tuple(p.co) for p in f.keyframe_points])
                               for f in addon.iter_action_fcurves(source_action, rig.animation_data.action_slot)]
    assert source_topology == [(b.name, b.parent.name if b.parent else "", b.use_connect) for b in rig.data.bones]
    assert tuple(output.animation_data.action.frame_range) == (3, 9)
    def errors(export_rig, export_mesh):
        joint_error = mesh_error = 0.0
        for frame in range(3, 10):
            scene.frame_set(frame)
            dg = context.evaluated_depsgraph_get()
            ref, prepared = rig.evaluated_get(dg), export_rig.evaluated_get(dg)
            for name in bone_names:
                bone, baked = ref.pose.bones[name], prepared.pose.bones[name]
                joint_error = max(joint_error, (bone.head - baked.head).length, (bone.tail - baked.tail).length)
            a, b = mesh.evaluated_get(dg), export_mesh.evaluated_get(dg)
            mesh_error = max(mesh_error, max(((a.matrix_world @ x.co) - (b.matrix_world @ y.co)).length
                                             for x, y in zip(a.data.vertices, b.data.vertices, strict=True)))
        return joint_error, mesh_error

    joints, plain_error = errors(output, skin)
    assert joints < 2e-5
    rig.shot_rig_export_shape_corrections = True
    before_corrective = set(scene.objects)
    assert bpy.ops.shot_rig.prepare_export_rig() == {"FINISHED"}, props.status_message
    new_objects = set(scene.objects) - before_corrective
    corrected = next(obj for obj in new_objects if obj.type == "ARMATURE")
    corrected_skin = next(obj for obj in new_objects if obj.name.startswith("EXPORT-LinearSkin"))
    assert set(corrected.data.bones.keys()) == set(expected_parents)
    assert tuple(corrected.users_collection) == (collection,)
    assert tuple(corrected_skin.users_collection) == (collection,)
    assert corrected_skin.data.shape_keys.animation_data.action and mesh.data.shape_keys is None
    joints, corrected_error = errors(corrected, corrected_skin)
    assert joints < 2e-5 and corrected_error < plain_error * .1, (joints, corrected_error, plain_error)
    for frame in range(3, 10):
        scene.frame_set(frame)
        dg = context.evaluated_depsgraph_get()
        a, b = output.evaluated_get(dg), corrected.evaluated_get(dg)
        for name in bone_names:
            assert a.pose.bones[name].matrix == b.pose.bones[name].matrix
    scene.frame_start, scene.frame_end = 1, 21
    scene.frame_set(5, subframe=.25)
    before_direct = set(scene.objects), set(bpy.data.collections), set(bpy.data.actions)
    with TemporaryDirectory(prefix="shotrig_export_menu_") as folder:
        path = str(Path(folder) / "Animation.fbx")
        assert bpy.ops.shot_rig.export_fbx(filepath=path, frame_start=5, frame_end=7, include_meshes=False,
                                         correct_mesh=True) == {"FINISHED"}, props.status_message
        assert Path(path).stat().st_size > 0
        from audit_export_take import verify_file
        verify_file(path, source_action.name)
    assert before_direct == (set(scene.objects), set(bpy.data.collections), set(bpy.data.actions))
    assert context.mode == "POSE" and context.active_object == rig
    assert (scene.frame_start, scene.frame_end, scene.frame_current, scene.frame_subframe) == (1, 21, 5, .25)
    count = len(bpy.data.collections)
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 10, 4
    if rig.shot_rig_retarget_frame_start > rig.shot_rig_retarget_frame_end:
        assert bpy.ops.shot_rig.prepare_export_rig() == {"CANCELLED"}
        assert len(bpy.data.collections) == count
    addon.switch_to_object_mode(context)
    addon.select_active(context, output)
    assert not bpy.ops.shot_rig.prepare_export_rig.poll()
    source_name, export_name, corrected_name, corrected_mesh_name = rig.name, output.name, corrected.name, corrected_skin.name
    assert bpy.ops.ed.undo_push(message="After Create Preview") == {"FINISHED"}
    assert bpy.ops.ed.undo() == {"FINISHED"}
    assert bpy.data.objects.get(export_name) is None
    assert bpy.data.objects.get(corrected_name) is None
    assert bpy.data.objects[source_name].animation_data.action is not None
    assert bpy.ops.ed.redo() == {"FINISHED"}
    assert bpy.data.objects[export_name].animation_data.action is not None
    assert bpy.data.objects["EXPORT-LinearSkin"].modifiers["Skin"].object == bpy.data.objects[export_name]
    assert bpy.data.objects[corrected_mesh_name].data.shape_keys.animation_data.action is not None
    addon.unregister()
    print("PREPARE_EXPORT_RIG_SKELETON_LINEAR_SKIN_AND_SOURCE_ISOLATION_OK")


if __name__ == "__main__":
    main()
