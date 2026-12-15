"""Check the semicircle and its availability as a generated Bone Shape."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import create_meta, load_addon


def main():
    addon = load_addon()
    meta = create_meta()
    context = bpy.context
    widgets = addon.ensure_widget_collection(context.scene)
    circle = widgets.objects["WGT-Circle"]
    half = widgets.objects["WGT-CircleHalf"]
    assert half.matrix_basis == circle.matrix_basis
    assert len(half.data.vertices) == 9
    assert len(half.data.edges) == 8 and not half.data.polygons
    assert tuple(sorted(tuple(edge.vertices) for edge in half.data.edges)) == tuple(
        (i, i + 1) for i in range(8)
    )
    for vertex, source in zip(half.data.vertices, circle.data.vertices):
        assert (vertex.co - source.co).length < 1e-6
    assert half.data.vertices[4].co.z == 0.5

    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Body"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Body"])
    rule.target = True
    rule.shape_collection = widgets.name
    assert "WGT-CircleHalf" in {item[0] for item in addon.tgt_shape_object_items(rule, context)}
    rule.tgt_shape_object = "WGT-CircleHalf"
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    assert props.rig_object.pose.bones["CTRL-Body"].custom_shape == half
    addon.unregister()
    print("WGT_CIRCLE_HALF_GEOMETRY_AND_ASSIGNMENT_OK")


if __name__ == "__main__":
    main()
