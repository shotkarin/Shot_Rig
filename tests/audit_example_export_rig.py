"""Round-trip Shot_Rig_Example.blend via temporary FBX; never save the blend."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon


def snapshot(rig, bone_names, meshes, context, frame):
    context.scene.frame_set(frame)
    graph = context.evaluated_depsgraph_get()
    evaluated = rig.evaluated_get(graph)
    bones = {}
    for name in bone_names:
        bone = evaluated.pose.bones[name]
        bones[name] = (bone.head.copy(), bone.matrix @ bone.bone.matrix_local.inverted())
    points = []
    for mesh in meshes:
        obj = mesh.evaluated_get(graph)
        points.append([obj.matrix_world @ vertex.co for vertex in obj.data.vertices])
    return bones, points


def compare(original, imported):
    head, pose, skin = (0.0, 0), (0.0, 0), (0.0, 0)
    for frame, (bones, meshes) in original.items():
        result, points = imported[frame]
        for name, (location, matrix) in bones.items():
            new_location, new_matrix = result[name]
            head = max(head, ((location - new_location).length, frame))
            pose = max(pose, (max(abs(a - b) for r1, r2 in zip(matrix, new_matrix) for a, b in zip(r1, r2)), frame))
        for reference, actual in zip(meshes, points, strict=True):
            error = max(((a - b).length for a, b in zip(reference, actual, strict=True)), default=0.0)
            skin = max(skin, (error, frame))
    return head, pose, skin


def exported_mesh(objects, source):
    base = f"EXPORT-{source.name}"
    # The provided scene can already contain earlier `EXPORT-…` copies.
    # Blender assigns new numeric suffixes independently on each export.
    return min((obj for obj in objects if obj.type == "MESH" and (
        obj.name == base or (obj.name.startswith(base + ".") and obj.name[len(base) + 1:].isdigit())
    )), key=lambda obj: (len(obj.name), obj.name))


def fbx_round_trip(context, addon, rig, output, sources, copies, names, reference, frames, path, corrections):
    scene = context.scene
    addon.select_active(context, rig)
    scene.frame_set(frames.start)
    original_objects = set(scene.objects)
    original_collections = set(bpy.data.collections)
    original_actions = set(bpy.data.actions)
    assert bpy.ops.shot_rig.export_fbx(
        filepath=path, frame_start=frames.start, frame_end=frames.stop-1, correct_mesh=corrections,
    ) == {"FINISHED"}, scene.shot_rig_props.status_message
    assert context.active_object == rig and list(context.selected_objects) == [rig]
    assert set(scene.objects) == original_objects and set(bpy.data.collections) == original_collections
    assert set(bpy.data.actions) == original_actions
    results = {}
    for operator in (bpy.ops.wm.fbx_import, bpy.ops.import_scene.fbx):
        previous = set(scene.objects)
        assert operator(filepath=path, anim_offset=0.0) == {"FINISHED"}
        objects = set(scene.objects) - previous
        imported = next(obj for obj in objects if obj.type == "ARMATURE")
        assert imported.name.startswith("EXPORT-") and not imported.name.startswith("EXPORT-RIG-")
        assert set(imported.data.bones.keys()) == set(names) | {"Root"}
        assert all((bone.parent.name if bone.parent else None) ==
                   (output.data.bones[bone.name].parent.name if output.data.bones[bone.name].parent else None)
                   for bone in imported.data.bones)
        imported_meshes = [exported_mesh(objects, mesh) for mesh in sources]
        expected = [max(0, len(mesh.data.shape_keys.key_blocks) - 1) if mesh.data.shape_keys else 0 for mesh in copies]
        imported_shapes = [max(0, len(mesh.data.shape_keys.key_blocks) - 1) if mesh.data.shape_keys else 0
                           for mesh in imported_meshes]
        assert imported_shapes == expected, (expected, imported_shapes)
        assert all(m.data.shape_keys.animation_data.action for m in imported_meshes if m.data.shape_keys)
        metrics = compare(reference, {f: snapshot(imported, names, imported_meshes, context, f) for f in frames})
        assert metrics[0][0] < 3e-5, metrics
        results[operator.idname()] = metrics
        for obj in objects:
            bpy.data.objects.remove(obj, do_unlink=True)
    return results


def main():
    addon = load_addon()
    context = bpy.context
    scene = context.scene
    blend = Path(bpy.data.filepath)
    digest = sha256(blend.read_bytes()).digest()
    rig = bpy.data.objects["RIG-Shot_Rig"]
    action = bpy.data.actions["RIG-Shot_RigAction"]
    addon.switch_to_object_mode(context)
    addon.set_pair_vertex_group_mode(bpy.data.objects["META-Shot_Rig"], rig, "RIG", discover=True)
    rig.hide_set(False)
    addon.select_active(context, rig)
    rig.animation_data.action = action
    rig.animation_data.action_slot = action.slots[0]
    system_keys = [key for key in rig.keys() if key.startswith("shot_rig_ik_fk_")]
    stretch_keys = [key for key in rig.keys() if key.startswith("shot_rig_stretch_")]
    assert system_keys and stretch_keys
    for key in system_keys:
        rig[key] = 1.0
    frames = range(1, 108)
    scene.frame_start, scene.frame_end = frames.start, frames.stop - 1
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = frames.start, frames.stop - 1
    names = [b.name for b in rig.data.bones if b.use_deform and b.name.startswith("DEF-")]
    topo = {b.name: next((p.name for p in b.parent_recursive if p.name in names), "Root")
            for b in rig.data.bones if b.name in names}
    topo["Root"] = None
    meshes = [o for o in scene.objects if o.type == "MESH" and any(
        m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
    # FBX transfers the base skin: compare the mesh before the final subdivision.
    for obj in meshes:
        for modifier in obj.modifiers:
            if modifier.type == "SUBSURF":
                modifier.show_viewport = False
    with TemporaryDirectory(prefix="shotrig_export_audit_") as tmp:
        for stretch in (False, True):
            for key in stretch_keys:
                rig[key] = stretch
            rig.update_tag()
            reference = {f: snapshot(rig, names, meshes, context, f) for f in frames}
            off = None
            for corrections in (False, True):
                addon.select_active(context, rig)
                rig.shot_rig_export_shape_corrections = corrections
                previous = set(scene.objects)
                assert bpy.ops.shot_rig.prepare_export_rig() == {"FINISHED"}, scene.shot_rig_props.status_message
                prepared = set(scene.objects) - previous
                output = next(o for o in prepared if o.type == "ARMATURE")
                copies = [exported_mesh(prepared, mesh) for mesh in meshes]
                assert {b.name: b.parent.name if b.parent else None for b in output.data.bones} == topo
                assert all(not b.use_connect and b.bbone_segments == 1 for b in output.data.bones)
                shape_count = sum(len(mesh.data.shape_keys.key_blocks) - 1 if mesh.data.shape_keys else 0 for mesh in copies)
                assert bool(shape_count) == (corrections and stretch)
                path = str(Path(tmp) / f"RoundTrip_{stretch}_{corrections}.fbx")
                result = fbx_round_trip(context, addon, rig, output, meshes, copies, names, reference, frames, path, corrections)
                print("DEF_EXPORT", "stretch", stretch, "correctives", corrections,
                      "bones", len(names), "shapes", shape_count, "(head, pose matrix, skin)", result, flush=True)
                if not corrections:
                    off = result
                elif stretch:
                    assert all(result[key][2][0] < off[key][2][0] * .1 for key in result), (off, result)
                    assert shape_count <= 15
                    assert max(metrics[2][0] for metrics in result.values()) < .000299, result
                else:
                    assert max(metrics[2][0] for metrics in result.values()) < 2e-5, result
                assert rig.animation_data.action == action and all(mesh.data.shape_keys is None for mesh in meshes)
                for obj in prepared:
                    bpy.data.objects.remove(obj, do_unlink=True)
    assert sha256(blend.read_bytes()).digest() == digest
    addon.unregister()


if __name__ == "__main__":
    main()
