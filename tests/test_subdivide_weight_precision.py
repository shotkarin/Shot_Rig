"""Native conservation, authoritative META repaint and repeatability checks."""
import importlib.util
from pathlib import Path

import bpy


def main():
    path = Path(__file__).with_name("test_subdivide_weights.py")
    spec = importlib.util.spec_from_file_location("weight_precision_fixture", path)
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    addon = fixture.load_addon()
    meta = fixture.make_meta()
    mesh = fixture.make_mesh(meta)
    # Include a second influence: redistribution must not normalize or change it.
    mesh.vertex_groups["Bone"].add(list(range(9)), .37, "REPLACE")
    mesh.vertex_groups.new(name="Other").add(list(range(9)), .63, "REPLACE")
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Bone"])
    rule.deform = True
    rule.fk = True
    rule.subdivide = 2
    rig = fixture.build(addon, meta, rule)
    addon.set_pair_vertex_group_mode(meta, rig, "RIG")
    names = addon.rig_deform_segment_map(rig)["Bone"]

    def redistribute():
        result = addon.redistribute_mesh_subdivide_source_weights(mesh, rig, "Bone", names, names)
        assert not result["warning"], result

    def totals(expected):
        arrays = [fixture.weights(mesh, name) for name in names]
        assert all(abs(sum(values) - expected) < 1e-6 for values in zip(*arrays))
        assert all(abs(w - .63) < 1e-6 for w in fixture.weights(mesh, "Other"))

    redistribute()
    totals(.37)
    first = [fixture.weights(mesh, name) for name in names]
    for _ in range(5):
        redistribute()
        totals(.37)
    assert first == [fixture.weights(mesh, name) for name in names]
    # Repainting META with previous DEF weights still present must replace,
    # not add .2 to the old .37 (the old bug produced .57).
    mesh.vertex_groups.new(name="Bone").add(list(range(9)), .2, "REPLACE")
    redistribute()
    totals(.2)
    # Parking META alongside the rig must not change any segment's weights.
    before = [fixture.weights(mesh, name) for name in names]
    meta.location.z = -10.0
    bpy.context.view_layer.update()
    redistribute()
    assert before == [fixture.weights(mesh, name) for name in names]
    # Relative mesh-to-RIG transforms do matter. Check distribution, not just sums.
    mesh.location.z = .25
    mesh.scale = (1.2, .8, 1.5)
    bpy.context.view_layer.update()
    redistribute()
    totals(.2)
    assert fixture.weights(mesh, names[-1])[4] > 0.05
    # Locked segment remains exact while the residual is redistributed.
    locked = mesh.vertex_groups[names[0]]
    locked.lock_weight = True
    before = fixture.weights(mesh, names[0])
    redistribute()
    totals(.2)
    assert before == fixture.weights(mesh, names[0])

    # A vertex painted for the first time on META has no saved segment ratios.
    # Switching back must put it on the RIG-side end segment, not the parked META end.
    locked.lock_weight = False
    mesh.location = (0, 0, 0)
    mesh.scale = (1, 1, 1)
    rig.location.z = 4.0
    # Modifier-only meshes do not follow the object transform of the rig.
    # Keep vertex 8 at the chain tip before switching to the parked META.
    mesh.location.z = rig.location.z
    bpy.context.view_layer.update()
    addon.refresh_pair_vertex_group_bindings(meta, rig, mark_all_generated=True)
    for name in names:
        mesh.vertex_groups[name].remove([8])
    addon.set_pair_vertex_group_mode(meta, rig, "META")
    mesh.vertex_groups["Bone"].add([8], .37, "REPLACE")
    addon.set_pair_vertex_group_mode(meta, rig, "RIG")
    assert abs(fixture.weights(mesh, names[-1])[8] - .37) < 1e-6
    assert all(fixture.weights(mesh, name)[8] == 0.0 for name in names[:-1])
    addon.unregister()
    print("SUBDIVIDE_WEIGHT_CONSERVATION_REPAINT_REPEAT_LOCKS_OK")


if __name__ == "__main__":
    main()
