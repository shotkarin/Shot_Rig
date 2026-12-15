import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import math

import bpy
from mathutils import Vector


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_spline_subdivide_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    return module


def make_meta():
    armature = bpy.data.armatures.new("META-SPL-Test_Data")
    meta = bpy.data.objects.new("META-SPL-Test", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    points = (
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 0.0, 1.0), (0.75, 0.0, 2.0)),
        ((0.75, 0.0, 2.0), (0.25, 0.0, 3.0)),
        ((0.25, 0.0, 3.0), (0.25, 0.0, 4.0)),
    )
    parent = None
    for name, (head, tail) in zip(("A", "B", "C", "End"), points):
        bone = armature.edit_bones.new(name)
        bone.head = head
        bone.tail = tail
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_rule(module, props, meta, bone_name, **values):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(meta, meta.data.bones[bone_name])
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.enabled = True
    rule.include_children = False
    rule.children_depth = 0
    for key, value in values.items():
        setattr(rule, key, value)
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    return rule


def main():
    module = load_addon()
    widget_mesh = bpy.data.meshes.new("WGT-SimpleSphere_Data")
    widget = bpy.data.objects.new("WGT-SimpleSphere", widget_mesh)
    widget_collection = bpy.data.collections.new("SPL-Test-Widgets")
    bpy.context.scene.collection.children.link(widget_collection)
    widget_collection.objects.link(widget)
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    root_rule = add_rule(
        module,
        props,
        meta,
        "A",
        deform=True,
        tweak=False,
        fk=True,
        ik=True,
        spline_ik=True,
        spline_control_count=4,
        subdivide=2,
        target=False,
    )
    root_rule.shape_collection = widget_collection.name
    root_rule.spl_shape_object = widget.name
    root_rule.spl_shape_rotation = (math.pi / 2.0, 0.0, 0.0)
    add_rule(
        module,
        props,
        meta,
        "End",
        deform=True,
        tweak=False,
        fk=True,
        ik=False,
        spline_ik=False,
        subdivide=0,
        target=False,
    )

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-SPL-Test",
        props.bone_rules,
    )
    for source in ("A", "B", "C"):
        for suffix in ("", ".001", ".002"):
            assert f"ORG-{source}{suffix}" in rig.data.bones
        for index, (def_suffix, org_suffix) in enumerate(
            zip((".001", ".002", ".003"), ("", ".001", ".002"))
        ):
            constraint = rig.pose.bones[f"DEF-{source}{def_suffix}"].constraints.get(
                "ORG Copy Transforms"
            )
            assert constraint is not None
            assert constraint.subtarget == f"ORG-{source}{org_suffix}", (
                source,
                index,
                constraint.subtarget,
            )

    spline_constraint = rig.pose.bones["ORG-C.002"].constraints.get(
        "SPL Copy Transforms"
    )
    assert spline_constraint is not None
    assert spline_constraint.chain_count == 9

    count = root_rule.spline_control_count + 2
    controls = [
        rig.pose.bones[module.spline_control_bone_name("A", index, count)]
        for index in range(count)
    ]
    assert abs(controls[0].custom_shape_scale_xyz.x / controls[1].custom_shape_scale_xyz.x - 1.75) < 1e-5
    assert abs(controls[-1].custom_shape_scale_xyz.x / controls[-2].custom_shape_scale_xyz.x - 1.75) < 1e-5
    assert abs(controls[0].custom_shape_rotation_euler.x - math.pi / 2.0) < 1e-5

    end_control = rig.data.bones[controls[-1].name]
    assert (end_control.head_local - meta.data.bones["End"].head_local).length < 1e-5
    assert abs(end_control.length - meta.data.bones["End"].length) < 1e-5

    curve = bpy.data.objects[module.spline_curve_object_name(rig.name, "A")]
    curve_points = [
        Vector(point.co[:3])
        for point in curve.data.splines[0].bezier_points
    ]
    assert curve.data.splines[0].type == "BEZIER"
    assert len(curve_points) == count
    start = meta.data.bones["A"].head_local
    finish = meta.data.bones["C"].tail_local
    straight_second = start.lerp(finish, 1.0 / (count - 1))
    assert (curve_points[1] - straight_second).length > 0.05
    assert (curve_points[0] - start).length < 1e-5
    assert (curve_points[-1] - finish).length < 1e-5

    rig[module.ik_fk_property_key(root_rule)] = 1.0
    bpy.context.view_layer.update()
    rest_errors = []
    for source in ("A", "B", "C"):
        for suffix in ("", ".001", ".002"):
            pose_bone = rig.pose.bones[f"ORG-{source}{suffix}"]
            rest_bone = rig.data.bones[f"ORG-{source}{suffix}"]
            rest_errors.extend((
                (pose_bone.head - rest_bone.head_local).length,
                (pose_bone.tail - rest_bone.tail_local).length,
            ))
    print("SPL_REST_MAX_ERROR", max(rest_errors))
    assert max(rest_errors) < 0.2

    before_heads = {
        name: rig.pose.bones[name].head.copy()
        for name in (
            "ORG-A.001",
            "ORG-A.002",
            "ORG-B",
            "ORG-B.001",
            "ORG-B.002",
            "ORG-C",
            "ORG-C.001",
        )
    }
    controls[2].location.x += 0.75
    bpy.context.view_layer.update()
    changed_bones = sum(
        (rig.pose.bones[name].head - head).length > 0.01
        for name, head in before_heads.items()
    )
    assert changed_bones >= 3

    root_rule.spline_control_count = 0
    rig_zero = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-SPL-Zero-Middle",
        props.bone_rules,
    )
    zero_controls = [
        name
        for name in rig_zero.pose.bones.keys()
        if name.startswith("SPL-A")
    ]
    assert len(zero_controls) == 2
    zero_curve = bpy.data.objects[
        module.spline_curve_object_name(rig_zero.name, "A")
    ]
    assert len(zero_curve.data.splines[0].bezier_points) == 2
    rig_zero[module.ik_fk_property_key(root_rule)] = 1.0
    bpy.context.view_layer.update()
    zero_rest_errors = []
    for source in ("A", "B", "C"):
        for suffix in ("", ".001", ".002"):
            pose_bone = rig_zero.pose.bones[f"ORG-{source}{suffix}"]
            rest_bone = rig_zero.data.bones[f"ORG-{source}{suffix}"]
            zero_rest_errors.extend((
                (pose_bone.head - rest_bone.head_local).length,
                (pose_bone.tail - rest_bone.tail_local).length,
            ))
    print("SPL_ZERO_REST_MAX_ERROR", max(zero_rest_errors))
    assert max(zero_rest_errors) < 0.5

    print("SPLINE_SUBDIVIDE_OK")


if __name__ == "__main__":
    main()
