"""Verify evaluated BB angles and system/rotation drivers in native Blender."""

import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon
from test_three_system_visibility import make_chain


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_chain()
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rules = {}
    for side in ("L", "R"):
        root = f"Upper.{side}"
        rule = props.bone_rules.add()
        assert not rule.smooth_bb_angle
        rule.bone_name = root
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[root])
        rule.include_children = rule.enabled = rule.deform = rule.tweak = True
        rule.bbone_segments = 5
        rule.smooth_bb_angle = True
        rule.bbone_segments = 1
        rule.bbone_segments = 5
        assert rule.smooth_bb_angle and not rule.bb_handles
        if side == "L":
            rule.fk = rule.ik = rule.spline_ik = True
        else:
            rule.target = True
            rule.fk = rule.ik = rule.spline_ik = False
        rules[side] = rule

    def generate(fast=False):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        return bpy.ops.shot_rig.generate(reuse_ik_angles=fast)

    assert generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object

    def guide_constraints(name):
        return {c.name.removeprefix(addon.BB_GUIDE_CONSTRAINT_PREFIX): c
                for c in rig.pose.bones[name].constraints
                if c.type == "COPY_ROTATION" and c.name.startswith(addon.BB_GUIDE_CONSTRAINT_PREFIX)}

    guide = guide_constraints("Tweak-Lower.L")
    assert set(guide) == {
        f"{mode} {point}" for mode in ("FK", "IK Position", "IK Rotation", "SPL")
        for point in ("Incoming", "Bend")
    }, {key: c.subtarget for key, c in guide.items()}
    assert guide["SPL Incoming"].subtarget == "ORG-Upper.L"
    assert guide["SPL Bend"].subtarget == "ORG-Lower.L"
    assert set(guide_constraints("Tweak-Lower.R")) == {"CTRL Incoming", "CTRL Bend"}
    key = addon.ik_fk_property_key(rules["L"])
    rotation = addon.ik_rotation_property_key(rules["L"])

    def evaluate():
        rig.update_tag()
        ctx.view_layer.update()
        return rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones

    def mode(blend, spin=0):
        rig[key], rig[rotation] = float(blend), float(spin)
        evaluate()

    for blend, spin, weights in (
        (0, 0, (1, 0, 0, 0)),
        (.25, 0, (.5, .5, 0, 0)),
        (.5, .35, (0, .65, .35, 0)),
        (.75, 1, (0, 0, .5, .5)),
        (1, 0, (0, 0, 0, 1)),
    ):
        mode(blend, spin)
        for label, weight in zip(("FK", "IK Position", "IK Rotation", "SPL"), weights):
            assert abs(guide[f"{label} Incoming"].influence - weight) < 1e-6
            assert abs(guide[f"{label} Bend"].influence - weight / 2) < 1e-6

    def handle_rotation(side):
        return evaluate()[f"BBEH-Upper.{side}"].matrix.to_quaternion()

    def fcurve_paths():
        curves = [f for f in rig.animation_data.drivers if addon.BB_GUIDE_CONSTRAINT_PREFIX in f.data_path]
        assert all(f.is_valid and f.driver.is_valid for f in curves)
        return [f.data_path for f in curves]

    def rotate(name, angle):
        bone = rig.pose.bones[name]
        bone.rotation_mode = "XYZ"
        bone.rotation_euler.x = angle

    def move(name, x, y, z):
        rig.pose.bones[name].location = (x, y, z)

    def angle_between(first, second):
        return abs(first.rotation_difference(second).angle)

    mode(0)
    rest = handle_rotation("L")
    deform = evaluate()["DEF-Upper.L"].bbone_segment_matrix(3, rest=False).copy()
    before_root = evaluate()["Root"].matrix.to_quaternion()
    rotate("Root", .6)
    root_rotation = evaluate()["Root"].matrix.to_quaternion() @ before_root.inverted()
    assert angle_between(root_rotation @ rest, handle_rotation("L")) < .001
    with_root = evaluate()["DEF-Upper.L"].bbone_segment_matrix(3, rest=False)
    assert max(abs(a - b) for row_a, row_b in zip(deform, with_root) for a, b in zip(row_a, row_b)) < 1e-5
    rotate("Root", 0)
    rotate("FK-Lower.L", .4)
    assert abs(angle_between(rest, handle_rotation("L")) - .2) < .001
    current = evaluate()["DEF-Upper.L"].bbone_segment_matrix(3, rest=False)
    assert angle_between(deform.to_quaternion(), current.to_quaternion()) > .025
    rotate("FK-Lower.L", 0)

    mode(.5)
    rest = handle_rotation("L")
    move("IK-End_Target.L", .45, -.1, .2)
    assert angle_between(rest, handle_rotation("L")) > .05
    move("IK-End_Target.L", 0, 0, 0)

    mode(1)
    rest = handle_rotation("L")
    controls = sorted(b.name for b in rig.pose.bones if b.name.startswith("SPL-Upper"))
    assert controls, tuple(b.name for b in rig.pose.bones if "SPL" in b.name)
    move(controls[-1], .45, -.1, .2)
    assert angle_between(rest, handle_rotation("L")) > .05, controls
    move(controls[-1], 0, 0, 0)

    rest = handle_rotation("R")
    rotate("CTRL-Lower.R", .4)
    assert abs(angle_between(rest, handle_rotation("R")) - .2) < .001

    # Fast Regenerate preserves the constraints and drivers without rebuilding.
    initial_paths = fcurve_paths()
    assert initial_paths and len(initial_paths) == len(set(initial_paths))
    def assert_handle_positions():
        poses = evaluate()
        for handle in poses:
            guide = handle.constraints.get("BB Auto Parent Rotation")
            anchor = handle.constraints.get("Copy Location")
            if guide and anchor:
                assert (handle.head - poses[anchor.subtarget].head).length < 1e-5, handle.name

    rig.location += Vector((2.9, -.6, .35))
    rig.rotation_euler.z = .35
    assert_handle_positions()
    handle = rig.pose.bones["BBEH-Upper.L"]
    user_constraint = handle.constraints.new("LIMIT_SCALE")
    user_constraint.name = "User setting"
    stack = handle.constraints
    stack.move(stack.find("Copy Location"), 0)
    pointer = handle.bone.as_pointer()
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    cache["bb_angle_layout"] = 2
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    assert generate(fast=True) == {"FINISHED"}, props.status_message
    assert handle.bone.as_pointer() == pointer
    assert stack.find("BB Auto Parent Rotation") < stack.find("Copy Location") < stack.find("User setting")
    assert_handle_positions()
    assert set(fcurve_paths()) == set(initial_paths)
    rules["L"].preserve_generated_constraints = True
    assert generate() == {"FINISHED"}, props.status_message
    assert set(fcurve_paths()) == set(initial_paths)
    assert len(guide_constraints("Tweak-Lower.L")) == len(guide)

    rules["L"].smooth_bb_angle = False
    assert generate(fast=True) == {"CANCELLED"}
    assert generate() == {"FINISHED"}, props.status_message
    assert not guide_constraints("Tweak-Lower.L")
    assert not fcurve_paths()
    handle = rig.data.bones["BBEH-Upper.L"]
    assert handle.use_inherit_rotation and handle.use_local_location
    assert rig.data.bones["DEF-Upper.L"].bbone_custom_handle_end == handle

    # A manual neighboring segment must not pick up an automatic tangent
    # through the shared Tweak.
    right_child = props.bone_rules.add()
    right_child.bone_name = "Lower.R"
    right_child.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Lower.R"])
    right_child.enabled = right_child.deform = right_child.tweak = right_child.target = True
    right_child.bbone_segments = 5
    assert generate() == {"FINISHED"}, props.status_message
    assert not guide_constraints("Tweak-Lower.R")
    assert not guide_constraints("BBSH-Lower.R")
    assert set(guide_constraints("BBEH-Upper.R")) == {"CTRL Incoming", "CTRL Bend"}

    # With no Tweak the same response can be applied directly to both handles.
    right_child.tweak = rules["R"].tweak = False
    right_child.smooth_bb_angle = True
    assert generate() == {"FINISHED"}, props.status_message
    assert "Tweak-Lower.R" not in rig.pose.bones
    assert set(guide_constraints("BBEH-Upper.R")) == set(guide_constraints("BBSH-Lower.R"))
    offset_handle = evaluate()["BBEH-Upper.R"].head.copy()
    offset = rig.location.copy()
    rig.location.x += 1
    assert (evaluate()["BBEH-Upper.R"].head - offset_handle).length < 1e-5
    rig.location = offset
    rest = handle_rotation("R")
    rotate("CTRL-Lower.R", .4)
    assert abs(angle_between(rest, handle_rotation("R")) - .2) < .001
    # Keep the canonical stored field so old files and copied blocks retain
    # their mode without touching the old rig's fast-refresh signature.
    for rule in (rules["L"], rules["R"]):
        stored = addon.serialize_bone_rule_storage(rule)
        copied = addon.serialize_bone_rule(rule)
        assert stored["bb_handles"] == copied["bb_handles"] == (not rule.smooth_bb_angle)
        assert "smooth_bb_angle" not in stored and "smooth_bb_angle" not in copied
    payload = json.dumps({"rules": [
        {"bone_name": "Upper.L", "bbone_segments": 5, "bb_handles": True},
        {"bone_name": "Upper.R", "bbone_segments": 5, "bb_handles": False},
    ]})
    assert addon.load_bone_rules_from_payload(props, payload, owner_meta=meta) == 2
    left, right = props.bone_rules
    assert not left.smooth_bb_angle and right.smooth_bb_angle
    right.deform = False
    right.deform = True
    assert right.smooth_bb_angle
    addon.apply_bone_rule_values(left, addon.serialize_bone_rule(right), "Upper.R", "Upper.L", meta)
    assert left.smooth_bb_angle
    print("BB_AUTOMATIC_ANGLE_FK_IK_SPL_CTRL_OK")
    addon.unregister()


if __name__ == "__main__":
    main()
