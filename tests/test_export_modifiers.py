# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native FBX round trips with live, disabled and baked modifiers."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from test_prepare_export_rig import bound_mesh, load_addon, make_chain


def main():
    a = load_addon()
    for tweak in (False, True):
        bpy.context.window.scene = bpy.data.scenes.new("Round trip")
        round_trip(a, tweak)
    print("EXPORT_MODIFIER_ROUNDTRIP_OK")


def round_trip(a, tweak):
    mods = sys.modules[a.__name__ + ".export_modifiers"]
    c = bpy.context
    scene = c.scene
    p = scene.shot_rig_props
    meta = make_chain()
    a.switch_stored_rig_context(p, meta_obj=meta)
    rule = p.bone_rules.add()
    rule.bone_name = "Upper.L"
    rule.bone_uid = a.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.include_children = rule.fk = rule.deform = True
    rule.tweak = tweak
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}
    rig = p.rig_object
    a.switch_to_object_mode(c)
    skin = bound_mesh(scene, rig, "Mesh", False)
    skin["private_note"] = "not for FBX"
    mirror = skin.modifiers.new("Symmetry", "MIRROR")
    mirror.use_mirror_merge = mirror.use_mirror_vertex_groups = False
    skin.modifiers.move(1, 0)
    sub = skin.modifiers.new("Детали", "SUBSURF")
    sub.levels = 1
    smooth = skin.modifiers.new("Smooth", "SMOOTH")
    smooth.factor = .2
    skin.shape_key_add(name="Basis")
    shape = skin.shape_key_add(name="Morph")
    shape.data[0].co.z += .2
    for frame in (1, 3):
        shape.value = (frame - 1) / 2
        shape.keyframe_insert("value", frame=frame)
        bone = rig.pose.bones["FK-Lower.L"]
        bone.location.x = .1 * frame
        bone.keyframe_insert("location", frame=frame)
    rig.shot_rig_retarget_frame_start, rig.shot_rig_retarget_frame_end = 1, 3

    def coords(obj):
        dg = c.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        # FBX rebuilds edges in a different order. Compare corresponding
        # polygon corners, including the vertices created along those edges.
        points = np.array([ev.matrix_world @ v.co for v in ev.data.vertices])
        return points[[loop.vertex_index for loop in ev.data.loops]]

    with TemporaryDirectory() as folder:
        path = str(Path(folder) / "mods.fbx")
        for apply, preserve in ((False, True), (True, True), (True, False)):
            a.select_active(c, rig)
            rig.shot_rig_apply_modifiers = apply
            rig.shot_rig_preserve_modifier_settings = preserve
            # Moving a shared Tweak joint stretches the parent. Its child's
            # local shear requires mesh corrections in a TRS-only FBX.
            rig.shot_rig_export_shape_corrections = apply or tweak
            assert bpy.ops.shot_rig.prepare_export_rig() == {"FINISHED"}, p.status_message
            output = rig.shot_rig_export_target
            mesh, = a.bound_meshes(scene, output)
            assert (len(mesh.data.vertices) > 6) == apply
            rig.shot_rig_apply_modifiers = not apply
            assert bpy.ops.shot_rig.add_export_action() == {"FINISHED"}, p.status_message
            a.select_active(c, output)
            assert bpy.ops.shot_rig.export_fbx(filepath=path, all_slots=False) == {"FINISHED"}, p.status_message
            for restore in (True, False):
                old = set(scene.objects)
                assert bpy.ops.shot_rig.import_fbx(filepath=path, restore_modifier_settings=restore) == {"FINISHED"}
                obj, = [o for o in set(scene.objects) - old if o.type == "MESH"]
                assert "private_note" not in obj and (mods.PROPERTY in obj) == preserve
                stack = list(obj.modifiers)
                if preserve and restore:
                    assert [m.type for m in stack] == ["MIRROR", "ARMATURE", "SUBSURF", "SMOOTH"]
                    assert not stack[0].show_viewport and not stack[0].show_render
                    assert stack[2].name == "Детали" and stack[2].levels == 1
                    assert stack[2].show_viewport != apply and stack[3].show_render != apply
                    assert abs(stack[3].factor - .2) < 1e-6
                else:
                    assert [m.type for m in stack] == ["ARMATURE"]
                for frame in (1, 2, 3):
                    scene.frame_set(frame)
                    assert abs(obj.data.shape_keys.key_blocks["Morph"].value - shape.value) < 1e-5
                    if apply or (restore and preserve):
                        np.testing.assert_allclose(coords(obj), coords(skin), atol=1e-5)
                obj[mods.PROPERTY] = '[{"type":"NODES","name":"Unsafe","before":true,"baked":false,"values":{}}]'
                assert mods.restore(c, obj) and list(obj.modifiers) == stack
    assert len(skin.modifiers) == 4 and len(skin.data.vertices) == 3


if __name__ == "__main__":
    main()
