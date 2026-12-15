import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import json

import bpy
from mathutils import Matrix


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_vertex_group_pair_switch_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    return module


def armature_object(name):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def mesh_object(name, rig):
    data = bpy.data.meshes.new(f"{name}_Data")
    data.from_pydata([(0.0, 0.0, 0.0), (0.0, 1.0, 0.0)], [], [])
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = rig
    return obj


def group_weights(obj, name):
    group = obj.vertex_groups[name]
    return [
        next(
            (
                item.weight
                for item in vertex.groups
                if item.group == group.index
            ),
            0.0,
        )
        for vertex in obj.data.vertices
    ]


def main():
    module = load_addon()
    meta = armature_object("META-PairWeights")
    rig = armature_object("RIG-PairWeights")
    meta.matrix_world = Matrix.Translation((2.0, -1.0, 0.5))
    module.ensure_rig_pair_identity(meta, rig)
    rig[module.RIG_DEFORM_SEGMENT_MAP_KEY] = json.dumps({
        "Bone": ["DEF-Bone.001", "DEF-Bone.002"],
    })
    mesh = mesh_object("PairWeights", rig)
    mesh.parent = rig
    initial_world = mesh.matrix_world.copy()
    modifier_only_mesh = mesh_object("ModifierOnly", rig)
    modifier_only_world = modifier_only_mesh.matrix_world.copy()
    first = mesh.vertex_groups.new(name="DEF-Bone.001")
    first.add([0], 1.0, "REPLACE")
    second = mesh.vertex_groups.new(name="DEF-Bone.002")
    second.add([1], 1.0, "REPLACE")
    user_group = mesh.vertex_groups.new(name="DEF-User")
    user_group.add([0, 1], 0.25, "REPLACE")
    expected_first = group_weights(mesh, "DEF-Bone.001")
    expected_second = group_weights(mesh, "DEF-Bone.002")
    expected_user = group_weights(mesh, "DEF-User")

    # Legacy files retain the old unsegmented binding after subdivision.
    # It must never treat the aggregate META proxy as another segment.
    module.record_mesh_vertex_group_bindings(mesh, meta, rig, [
        ("Bone", "Bone", "DEF-Bone"),
        ("Bone", "Bone.001", "DEF-Bone.001"),
        ("Bone", "Bone.002", "DEF-Bone.002"),
    ], mode="RIG")
    for _ in range(8):
        module.set_pair_vertex_group_mode(meta, rig, "META")
        module.set_pair_vertex_group_mode(meta, rig, "RIG")
        assert group_weights(mesh, "DEF-Bone.001") == expected_first
        assert group_weights(mesh, "DEF-Bone.002") == expected_second
        assert group_weights(mesh, "DEF-User") == expected_user

    result = module.set_pair_vertex_group_mode(
        meta,
        rig,
        "META",
        discover=True,
    )
    bpy.context.view_layer.update()
    assert not result["conflicts"], result
    assert mesh.vertex_groups.get("Bone.001") is not None
    assert mesh.vertex_groups.get("Bone.002") is not None
    assert mesh.vertex_groups.get("DEF-Bone.001") is None
    assert mesh.vertex_groups.get("Bone") is not None
    assert group_weights(mesh, "Bone") == [1.0, 1.0]
    assert mesh.parent == meta
    assert mesh.modifiers["Armature"].object == meta
    expected_meta_world = meta.matrix_world @ rig.matrix_world.inverted() @ initial_world
    assert mesh.matrix_world == expected_meta_world
    # A modifier-only binding moves between spaces without adding a parent.
    assert modifier_only_mesh.parent is None
    assert modifier_only_mesh.modifiers["Armature"].object == meta
    expected_modifier_only_world = (
        meta.matrix_world @ rig.matrix_world.inverted() @ modifier_only_world
    )
    assert modifier_only_mesh.matrix_world == expected_modifier_only_world
    assert group_weights(mesh, "Bone.001") == expected_first
    assert group_weights(mesh, "Bone.002") == expected_second
    assert group_weights(mesh, "DEF-User") == expected_user

    result = module.set_pair_vertex_group_mode(meta, rig, "RIG")
    bpy.context.view_layer.update()
    assert not result["conflicts"], result
    assert group_weights(mesh, "DEF-Bone.001") == expected_first
    assert mesh.vertex_groups.get("Bone") is None
    assert mesh.parent == rig
    assert mesh.modifiers["Armature"].object == rig
    assert mesh.matrix_world == initial_world
    assert modifier_only_mesh.parent is None
    assert modifier_only_mesh.modifiers["Armature"].object == rig
    assert modifier_only_mesh.matrix_world == modifier_only_world

    # Editing the temporary META source group is transferred back across the
    # existing subdivided segment ratios, without flattening those ratios.
    result = module.set_pair_vertex_group_mode(meta, rig, "META")
    assert not result["conflicts"], result
    proxy = mesh.vertex_groups["Bone"]
    proxy.add([0], 0.5, "REPLACE")
    # Re-entering META must not replace fresh paint with stale segment totals.
    module.set_pair_vertex_group_mode(meta, rig, "META")
    assert group_weights(mesh, "Bone")[0] == .5
    result = module.set_pair_vertex_group_mode(meta, rig, "RIG")
    assert not result["conflicts"], result
    assert mesh.vertex_groups.get("Bone") is None
    assert abs(
        group_weights(mesh, "DEF-Bone.001")[0]
        + group_weights(mesh, "DEF-Bone.002")[0]
        - 0.5
    ) < 1e-6
    assert group_weights(mesh, "DEF-Bone.002") == expected_second
    assert group_weights(mesh, "DEF-User") == expected_user

    # Rounding the aggregate to Blender's float precision is not a paint edit.
    # Even painting a neighboring vertex must leave this segment pair bit-exact.
    segments = ("DEF-Bone.001", "DEF-Bone.002")
    for name, value in zip(segments, (0.07561193406581879, 2.3412729206029326e-05)):
        mesh.vertex_groups[name].add([0], value, "REPLACE")
    original = [group_weights(mesh, name)[0] for name in segments]
    for painted in (0.75, 0.25):
        module.set_pair_vertex_group_mode(meta, rig, "META")
        mesh.vertex_groups["Bone"].add([1], painted, "REPLACE")
        module.set_pair_vertex_group_mode(meta, rig, "RIG")
        assert [group_weights(mesh, name)[0] for name in segments] == original
        assert group_weights(mesh, segments[1])[1] == painted

    conflict = mesh.vertex_groups.new(name="Bone.001")
    conflict.add([0], 0.75, "REPLACE")
    result = module.set_pair_vertex_group_mode(meta, rig, "META")
    assert result["conflicts"], result
    assert mesh.vertex_groups.get("DEF-Bone.001") is not None
    assert mesh.vertex_groups.get("Bone.001") is not None
    assert mesh.vertex_groups.get("Bone.002") is not None
    assert group_weights(mesh, "DEF-User") == expected_user

    print("META/RIG vertex-group naming regression passed")


if __name__ == "__main__":
    main()
