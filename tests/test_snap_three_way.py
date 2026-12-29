"""Compare the evaluated span of a three-system chain under both IK Stretch states."""
from itertools import permutations
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    a = load_addon()
    c = bpy.context
    meta = make_meta()
    props = c.scene.shot_rig_props
    a.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = a.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk = rule.ik = rule.spline_ik = rule.tweak = rule.deform = True
    rule.subdivide = 1
    rule.spline_control_count = 2
    a.ensure_widget_collection(c.scene)
    rule.shape_collection = a.WGT_COLLECTION_NAME
    rule.spl_shape_object = "WGT-SimpleSphere"
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    pose = rig.pose.bones
    controls = [pose[a.spline_control_bone_name("Bone.001", i, 4)] for i in range(4)]
    for control in (controls[0], controls[-1]):
        a.multiply_custom_shape_scale(control, 1.75)
    a.switch_to_object_mode(c)
    a.select_active(c, meta)
    props.bone_rules[0].spl_shape_uniform_scale = 1.2
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert all(b.custom_shape and abs(b.custom_shape_scale_xyz.x - 1.2) < 1e-5 for b in controls)
    a.switch_to_object_mode(c)
    a.select_active(c, rig)
    bpy.ops.object.mode_set(mode="POSE")
    rule = props.bone_rules[0]
    chain = a.rule_ik_chain_names(meta, rule, props.bone_rules)
    names = a.org_segment_names_for_sources(rig, chain)
    initial = {b.name: b.matrix_basis.copy() for b in pose}
    for stretch in (False, True):
        for src, dst in permutations(("FK", "IK", "SPL"), 2):
            for b in pose:
                b.matrix_basis = initial[b.name]
            key = a.stretch_property_key(rule)
            rig[key] = stretch
            rig.update_tag()
            a.set_ik_fk_value_unkeyed(c, rig, rule, a.system_value_for_rule(rule, src))
            c.view_layer.update()
            if src == "IK":
                target = pose["IK-Bone.003_Target"]
                matrix = target.matrix.copy()
                matrix.translation += Vector((.1, .05, .6 if stretch else -.08))
                target.matrix = matrix
            elif src == "SPL":
                controls[2].location.x = .08
                if dst == "FK" or stretch:
                    matrix = controls[-1].matrix.copy()
                    matrix.translation.z += .45
                    controls[-1].matrix = matrix
            else:
                pose["FK-Bone.002"].rotation_quaternion = (.99, 0, 0, .1)
            c.view_layer.update()
            first = a.evaluated_pose_matrices(c, rig, names)
            assert bpy.ops.shot_rig.snap_chain_system(
                rule_index=0, source_system=src, target_system=dst) == {"FINISHED"}
            last = a.evaluated_pose_matrices(c, rig, names)
            assert bool(rig[key]) == stretch and a.current_chain_system(rig, rule) == dst
            error = max(a.pose_bone_visual_delta(first[n], last[n], pose[n].bone.length)[0] for n in names)
            tail = (a.org_source_tail_position(rig, chain[-1], first)
                    - a.org_source_tail_position(rig, chain[-1], last)).length
            print(src, dst, stretch, error, tail)
            assert tail < .003, (src, dst, stretch, tail)
            if dst == "FK":
                for source in chain:
                    n = "ORG-" + source
                    assert (first[n].translation - last[n].translation).length < .0001
            # A single IK target cannot express the independent spline bends.
            # Bound the intermediate error separately from the end effector.
            limit = {("IK", "FK"): .0001, ("FK", "SPL"): .025, ("IK", "SPL"): .04,
                     ("SPL", "FK"): .09, ("FK", "IK"): .12, ("SPL", "IK"): .21}
            assert error < limit[src, dst], (src, dst, stretch, error)
    a.unregister()
    print("THREE_SYSTEM_SNAP_OK")


if __name__ == "__main__":
    main()
