# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Blender: source morphs, skin conversion, diagnostics and clip replacement."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_prepare_export_rig import bound_mesh, load_addon, make_chain


def main():
    a = load_addon()
    c = bpy.context
    scene = c.scene
    p = scene.shot_rig_props
    meta = make_chain()
    a.switch_stored_rig_context(p, meta_obj=meta)
    rule = p.bone_rules.add()
    rule.bone_name = "Upper.L"
    rule.bone_uid = a.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.include_children = rule.fk = rule.deform = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}
    rig = p.rig_object
    a.switch_to_object_mode(c)
    a.select_active(c, rig)
    skin = bound_mesh(scene, rig, "Skin", True)
    skin.modifiers["Skin"].use_multi_modifier = True
    skin.animation_data_create()
    mirror = skin.modifiers.new("Symmetry", "MIRROR")
    mirror.use_mirror_vertex_groups = False
    mirror.use_mirror_merge = False
    skin.modifiers.move(1, 0)
    skin.vertex_groups["DEF-Lower.L"].add((0, 1, 2), .5, "REPLACE")
    skin.vertex_groups.new(name="DEF-Upper.L").add((0, 1, 2), .5, "REPLACE")
    skin.shape_key_add(name="Basis")
    shape = skin.shape_key_add(name="SRC-автор")
    shape.data[0].co.x += .2
    shape.vertex_group = "DEF-Upper.L"
    off = bound_mesh(scene, rig, "Off", False)
    off.modifiers[0].show_viewport = False
    duplicate = bound_mesh(scene, rig, "Double", False)
    duplicate.modifiers.new("Second", "ARMATURE").object = rig
    moving = bound_mesh(scene, rig, "Moving", False)
    moving.keyframe_insert("location", frame=1)
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 1, 5

    def animate(action, value):
        rig.animation_data_create().action = action
        for frame, weight in [(1, 0.), (5, value)]:
            pb = rig.pose.bones["FK-Lower.L"]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler.y = weight * 1.4
            pb.keyframe_insert("rotation_euler", frame=frame)
            shape.value = weight
            shape.keyframe_insert("value", frame=frame)
        scene.frame_set(5)
        return rig.animation_data.action

    def check(mesh, expected):
        assert len(mesh.data.vertices) == 6 and len(mesh.modifiers) == 1
        for frame, value in [(1, 0.), (5, expected)]:
            scene.frame_set(frame)
            key = mesh.data.shape_keys.key_blocks[shape.name]
            assert abs(key.value - value) < 1e-5, (frame, key.value, value)
            assert abs(key.data[0].co.x - mesh.data.vertices[0].co.x - .1) < 1e-5
            assert abs(key.data[3].co.x - mesh.data.vertices[3].co.x + .1) < 1e-5

    for correction in (False, True):
        first = animate(None, 1.)
        first.name = f"First-{correction}"
        rig.shot_rig_export_shape_corrections = correction
        assert bpy.ops.shot_rig.prepare_export_rig() == {"FINISHED"}, p.status_message
        for reason in ("Off: Armature disabled", "Moving: Object animation", "Double: Multiple active"):
            assert reason in p.status_message, p.status_message
        out = rig.shot_rig_export_target
        mesh, = a.bound_meshes(scene, out)
        assert not mesh.modifiers[0].use_multi_modifier
        assert not mesh.modifiers[0].use_deform_preserve_volume
        check(mesh, 1.)
        assert bool(a.corrective_blocks(mesh)) == correction
        second = animate(None, .7)
        second.name = f"Second-{correction}"
        assert bpy.ops.shot_rig.add_export_action() == {"FINISHED"}, p.status_message
        check(mesh, .7)
        animate(second, .3)
        assert bpy.ops.shot_rig.add_export_action() == {"FINISHED"}, p.status_message
        clips = a.export_clips(out)
        assert len(clips) == 2
        for clip, value in zip(clips, (1., .3)):
            a.assign_clip(out.animation_data, *clip)
            check(mesh, value)
        assert skin.modifiers["Skin"].use_deform_preserve_volume and skin.modifiers["Skin"].use_multi_modifier
        assert len(skin.data.shape_keys.key_blocks) == 2 and shape.vertex_group == "DEF-Upper.L"
        with TemporaryDirectory() as folder:
            a.select_active(c, out)
            path = str(Path(folder) / "single.fbx")
            assert bpy.ops.shot_rig.export_fbx(filepath=path, include_meshes=True, all_slots=False) == {"FINISHED"}
            before = set(scene.objects)
            assert bpy.ops.shot_rig.import_fbx(filepath=path) == {"FINISHED"}
            imported, = [obj for obj in set(scene.objects)-before if obj.type == "MESH"]
            check(imported, .3)
            a.select_active(c, rig)
    print("SOURCE_SHAPES_MULTI_CLIP_AND_REIMPORT_OK")


if __name__ == "__main__":
    main()
