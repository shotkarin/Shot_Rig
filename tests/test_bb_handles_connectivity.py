"""BB handles exist in both angle modes without overriding META connectivity."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    context = bpy.context
    data = bpy.data.armatures.new("BB_Connectivity")
    meta = bpy.data.objects.new("META-BB_Connectivity", data)
    context.collection.objects.link(meta)
    addon.select_active(context, meta)
    # META Connected, actual gap, preserve angle, subdivisions, Tweak.
    cases = {
        "Handled": (True, 0.0, True, 0, False),
        "Auto": (False, 0.0, False, 0, False),
        "Gap": (False, 0.25, False, 0, True),
        "SplitHandled": (True, 0.0, True, 2, True),
        "SplitAuto": (False, 0.0, False, 2, True),
        "Single": (False, 0.0, False, 0, False),
    }
    bpy.ops.object.mode_set(mode="EDIT")
    for x, (name, (connected, gap, _handles, _split, _tweak)) in enumerate(cases.items()):
        parent = data.edit_bones.new(f"Base-{name}")
        parent.head, parent.tail = (x, 0, 0), (x, 0, 1)
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = (x, 0, 1 + gap), (x + 0.1, 0.1, 2)
        bone.parent = parent
        bone.use_connect = connected
    root = data.edit_bones.new("Independent")
    root.head, root.tail = (0, 1, 0), (0, 2, 0)
    bpy.ops.object.mode_set(mode="OBJECT")
    meta.pose.bones["Gap"].lock_location = (True, False, False)
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for bone in data.bones:
        rule = props.bone_rules.add()
        rule.bone_name = bone.name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, bone)
        rule.deform, rule.fk = True, True
        rule.ik = rule.spline_ik = rule.target = rule.tweak = False
        if bone.name in cases:
            _connected, _gap, handles, split, tweak = cases[bone.name]
            rule.tweak = tweak
            rule.subdivide = split
            rule.bbone_segments = 1 if bone.name == "Single" else 4
            rule.bb_handles = handles
        elif bone.name == "Independent":
            rule.bbone_segments = 4
            rule.bb_handles = False

    def generate():
        assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
        return props.rig_object

    def control_connections(rig):
        return {bone.name: bone.use_connect for bone in rig.data.bones
                if bone.name.startswith(("FK-", "ORG-", "MCH-", "Tweak"))
                and not bone.get("shot_rig_tweak_interpolation")}

    def check(rig, source, preserve):
        segments = addon.rig_deform_segment_map(rig)[source]
        original = data.bones[source]
        expected_locks = (True,) * 3 if original.use_connect else tuple(meta.pose.bones[source].lock_location)
        assert tuple(rig.pose.bones[f"FK-{source}"].lock_location) == expected_locks
        for i, name in enumerate(segments):
            bone = rig.data.bones[name]
            handles = source != "Single"
            assert bone.use_connect == (i > 0 or original.use_connect), name
            assert (bone.bbone_custom_handle_start is not None) == handles, name
            assert (bone.bbone_custom_handle_end is not None) == handles, name
            assert bone.bbone_handle_type_start == ("TANGENT" if handles else "AUTO"), name
            assert bone.bbone_handle_type_end == ("TANGENT" if handles else "AUTO"), name
            if handles:
                for handle in (bone.bbone_custom_handle_start, bone.bbone_custom_handle_end):
                    assert not handle.use_connect
                    sampled = bool(handle.get("shot_rig_subdivide_curve_handle"))
                    assert handle.inherit_scale == ("NONE" if sampled else "AVERAGE")
                    assert handle.use_local_location == (preserve or sampled)
                    assert handle.use_inherit_rotation == (preserve or sampled)
                    if sampled:
                        assert not preserve and handle.parent.get("shot_rig_subdivide_curve")
            assert (bone.head_local - original.head_local.lerp(original.tail_local, i / len(segments))).length < 1e-6
            assert (bone.tail_local - original.head_local.lerp(original.tail_local, (i + 1) / len(segments))).length < 1e-6

    rig = generate()
    for source, (_connected, _gap, handles, split, _tweak) in cases.items():
        assert len(addon.rig_deform_segment_map(rig)[source]) == split + 1
        check(rig, source, handles)
    check(rig, "Independent", False)
    assert rig.data.bones["DEF-Independent"].parent.name == "Root"
    previous_controls = control_connections(rig)

    def move_head(source):
        fk = rig.pose.bones[f"FK-{source}"]
        name = f"DEF-{source}"
        for bone in rig.pose.bones:
            bone.select = bone == fk
        rig.data.bones.active = fk.bone
        before = addon.evaluated_pose_matrices(context, rig, (name,))[name].translation
        assert bpy.ops.transform.translate(value=(0.05, 0, 0), orient_type="GLOBAL") == {"FINISHED"}
        after = addon.evaluated_pose_matrices(context, rig, (name,))[name].translation
        return (after - before).length

    assert abs(move_head("Auto") - 0.05) < 1e-6
    assert move_head("Handled") < 1e-6

    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    next(rule for rule in props.bone_rules if rule.bone_name == "Handled").bb_handles = False
    next(rule for rule in props.bone_rules if rule.bone_name == "SplitAuto").bb_handles = True
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"CANCELLED"}
    rig = generate()
    check(rig, "Handled", False)
    check(rig, "SplitAuto", True)
    assert control_connections(rig) == previous_controls
    assert all(data.bones[name].use_connect == case[0] for name, case in cases.items())
    addon.unregister()
    print("BB_HANDLES_CONNECTIVITY_OK")


if __name__ == "__main__":
    main()
