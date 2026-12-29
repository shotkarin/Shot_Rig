"""Connected is a META edit choice; IK Stretch must not gate FK translation."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    a = load_addon()
    c = bpy.context
    scene = c.scene
    p = scene.shot_rig_props
    m = make_meta()
    a.switch_stored_rig_context(p, meta_obj=m)
    q = p.bone_rules.add()
    q.bone_name = "Bone.001"
    q.bone_uid = a.ensure_unique_bone_uid(m, m.data.bones[q.bone_name])
    q.fk = q.ik = q.spline_ik = q.deform = True
    q.bbone_segments = 5
    q.smooth_bb_angle = True
    q.spline_control_count = 2
    for tweak in (False, True):
        for split in (0, 1):
            a.switch_to_object_mode(c)
            a.select_active(c, m)
            bpy.ops.object.mode_set(mode="EDIT")
            for b in m.data.edit_bones:
                b.use_connect = b.parent is not None
            bpy.ops.object.mode_set(mode="OBJECT")
            q = p.bone_rules[0]
            q.tweak = tweak
            q.subdivide = split
            assert bpy.ops.shot_rig.generate() == {"FINISHED"}, p.status_message
            r = p.rig_object
            r.animation_data_create().action = None
            q = p.bone_rules[0]
            b = r.pose.bones["FK-Bone.002"]
            assert not any(b.lock_location)
            b.rotation_mode = "XYZ"
            key = a.stretch_property_key(q)
            r[a.ik_fk_property_key(q)] = 0.
            for f, x in ((1, 0.), (11, .1)):
                scene.frame_set(f)
                b.location.x = x
                b.rotation_euler = (x, -2*x, 3*x)
                b.scale = (1 + x, 1 - x, 1 + 2*x)
                b.keyframe_insert(data_path="location")
                b.keyframe_insert(data_path="rotation_euler")
                b.keyframe_insert(data_path="scale")
            for f in (1, 7, 11):
                r[key] = f == 7
                r.keyframe_insert(data_path=a.id_property_path(key), frame=f)
            org = r.pose.bones["ORG-Bone.002"]
            deform = r.pose.bones[a.rig_deform_segment_map(r)["Bone.002"][0]]
            for f in (1, 6, 7, 10, 11, 6):
                scene.frame_set(f)
                assert bool(r[key]) == (7 <= f < 11)
                if f == 6:
                    assert abs(b.location.x - .05) < 1e-5
                x = b.location.x
                for actual, expected in ((b.rotation_euler, (x, -2*x, 3*x)),
                                         (b.scale, (1 + x, 1 - x, 1 + 2*x))):
                    assert max(abs(u-v) for u, v in zip(actual, expected)) < 1e-5
                assert max(abs(u-v) for row, ref in zip(org.matrix, b.matrix)
                           for u, v in zip(row, ref)) < 1e-5
                for bone in (org, deform):
                    assert (bone.head - b.head).length < 1e-5, (tweak, split, f, bone.name, bone.head, b.head)
                assert not org.constraints["No Stretch Connection"].influence
                assert not org.constraints["Root Copy Scale"].influence
            # A change in the flag alone is not a structural edit.
            a.switch_to_object_mode(c)
            a.select_active(c, m)
            bpy.ops.object.mode_set(mode="EDIT")
            for bone in m.data.edit_bones:
                bone.use_connect = False
            bpy.ops.object.mode_set(mode="OBJECT")
            assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, p.status_message
            assert not m.data.bones["Bone.002"].use_connect
    a.unregister()
    print("FK_JOINT_MOTION_OK")


if __name__ == "__main__":
    main()
