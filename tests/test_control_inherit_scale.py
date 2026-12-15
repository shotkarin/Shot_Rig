"""Use uniform inherited scale on RIG controls, without changing its solvers."""

import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon
from test_three_system_visibility import make_chain


def main():
    addon = load_addon()
    context = bpy.context
    meta = make_chain()
    bpy.ops.object.mode_set(mode="EDIT")
    handle = meta.data.edit_bones.new("Handle")
    handle.head, handle.tail = (0, 0.3, 0), (0, 0.3, 1)
    handle.parent = meta.data.edit_bones["Upper.L"]
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("Upper.L", "Handle"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.target = name == "Handle"
        rule.fk = rule.ik = rule.spline_ik = rule.tweak = name == "Upper.L"
        rule.deform = name == "Upper.L"
        if rule.deform:
            rule.bbone_segments = 4
            rule.bb_handles = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object

    names = (
        "Root", "FK-Upper.L", "FK-Lower.L", addon.ik_parent_bone_name("Upper.L"),
        addon.ik_target_bone_name("End.L"), addon.automatic_ik_pole_bone_name("Upper.L"),
        "CTRL-Handle", "TweakS-Upper.L",
        "BBSH-Upper.L", "BBEH-Upper.L",
    )
    for name in names:
        assert rig.data.bones[name].inherit_scale == "AVERAGE", name
    spline_controls = [b for b in rig.data.bones if b.name.startswith("SPL-")]
    assert spline_controls and all(b.inherit_scale == "AVERAGE" for b in spline_controls)
    for name in ("ORG-Upper.L", "DEF-Upper.L", "IK-Upper.L", "MCH-IKPOS-Upper.L"):
        assert rig.data.bones[name].inherit_scale == "FULL", name
    assert all(b.inherit_scale == "FULL" for b in meta.data.bones)

    fk_parent = rig.pose.bones["FK-Upper.L"]
    fk_child = rig.pose.bones["FK-Lower.L"]
    assert fk_child.parent == fk_parent
    fk_parent.scale = (2.0, 0.5, 1.5)
    fk_child.rotation_mode = "XYZ"
    fk_child.rotation_euler.x = 0.4

    def axes():
        rig.update_tag()
        context.view_layer.update()
        evaluated = rig.evaluated_get(context.evaluated_depsgraph_get())
        matrix = evaluated.pose.bones[fk_child.name].matrix.to_3x3()
        return [col.length for col in matrix.col], max(
            abs(matrix.col[i].normalized().dot(matrix.col[j].normalized()))
            for i, j in ((0, 1), (0, 2), (1, 2))
        )

    expected = math.cbrt(2.0 * 0.5 * 1.5)
    lengths, shear = axes()
    assert all(abs(length - expected) < 1e-5 for length in lengths)
    assert shear < 1e-5
    fk_child.scale.y = 1.2
    assert abs(axes()[0][1] - expected * 1.2) < 1e-5
    fk_child.scale.y = 1.0
    fk_child.bone.inherit_scale = "FULL"
    lengths, shear = axes()
    assert max(lengths) - min(lengths) > 0.1 and shear > 0.1

    addon.switch_to_object_mode(context)
    addon.select_active(context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert fk_child.bone.inherit_scale == "FULL"
    assert tuple(fk_parent.scale) == (2.0, 0.5, 1.5)
    addon.unregister()
    print("CONTROL_INHERIT_SCALE_AVERAGE_OK")


if __name__ == "__main__":
    main()
