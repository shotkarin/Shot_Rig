import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_subdivide_weights_test",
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
    armature = bpy.data.armatures.new("META-Weights_Data")
    meta = bpy.data.objects.new("META-Weights", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = armature.edit_bones.new("Bone")
    bone.head = (0.0, 0.0, 0.0)
    bone.tail = (0.0, 0.0, 3.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def make_mesh(meta):
    mesh = bpy.data.meshes.new("CylinderLike_Data")
    mesh.from_pydata(
        [(0.0, 0.0, index * 0.375) for index in range(9)],
        [],
        [],
    )
    obj = bpy.data.objects.new("CylinderLike", mesh)
    bpy.context.scene.collection.objects.link(obj)
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = meta
    group = obj.vertex_groups.new(name="Bone")
    group.add(list(range(9)), 1.0, "REPLACE")
    return obj


def weights(obj, group_name):
    group = obj.vertex_groups.get(group_name)
    assert group is not None, group_name
    return [
        next(
            (
                assignment.weight
                for assignment in vertex.groups
                if assignment.group == group.index
            ),
            0.0,
        )
        for vertex in obj.data.vertices
    ]


def assert_source_totals(obj, group_names):
    arrays = [weights(obj, name) for name in group_names]
    for vertex_weights in zip(*arrays):
        assert abs(sum(vertex_weights) - 1.0) < 1e-5, vertex_weights


def build(module, meta, rule, existing_rig=None):
    return module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Weights",
        [rule],
        existing_rig=existing_rig,
    )


def main():
    module = load_addon()
    meta = make_meta()
    mesh_obj = make_mesh(meta)
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta

    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Bone"],
    )
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    rule.ik = False
    rule.spline_ik = False

    assert not rule.subdivide_weights
    rule.subdivide = 2
    assert rule.subdivide_weights
    rule.subdivide_weights = False
    rule.subdivide = 3
    assert not rule.subdivide_weights
    rule.subdivide = 0
    rule.subdivide = 2
    assert rule.subdivide_weights

    rig = build(module, meta, rule)
    result = module.redistribute_subdivide_weights(meta, rig, [rule])
    names = ["DEF-Bone.001", "DEF-Bone.002", "DEF-Bone.003"]
    assert result["objects"] == 1, result
    assert all(mesh_obj.vertex_groups.get(name) for name in names)
    assert mesh_obj.vertex_groups.get("Bone") is None
    assert mesh_obj.vertex_groups.get("DEF-Bone") is None
    assert_source_totals(mesh_obj, names)
    assert weights(mesh_obj, names[0])[0] > 0.999
    assert weights(mesh_obj, names[-1])[-1] > 0.999
    assert 0.0 < weights(mesh_obj, names[0])[3] < 1.0
    assert 0.0 < weights(mesh_obj, names[1])[3] < 1.0

    locked_group = mesh_obj.vertex_groups[names[0]]
    locked_group.lock_weight = True
    locked_before = weights(mesh_obj, names[0])
    rule.subdivide = 1
    rig = build(module, meta, rule, existing_rig=rig)
    result = module.redistribute_subdivide_weights(meta, rig, [rule])
    assert not result["warnings"], result
    assert weights(mesh_obj, names[0]) == locked_before
    assert mesh_obj.vertex_groups.get("DEF-Bone.003") is None
    assert_source_totals(mesh_obj, ["DEF-Bone.001", "DEF-Bone.002"])

    rule.subdivide = 0
    rig = build(module, meta, rule, existing_rig=rig)
    result = module.redistribute_subdivide_weights(meta, rig, [rule])
    assert not result["warnings"], result
    assert weights(mesh_obj, names[0]) == locked_before
    assert mesh_obj.vertex_groups.get("DEF-Bone.002") is None
    assert_source_totals(mesh_obj, ["DEF-Bone.001", "DEF-Bone"])

    print("Subdivide weight redistribution regression passed")


if __name__ == "__main__":
    main()
