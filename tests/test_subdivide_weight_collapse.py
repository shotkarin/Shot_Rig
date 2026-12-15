"""Full Generate consolidates retired Subdivide groups without losing META edits."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_subdivide_weights import load_addon, make_mesh, make_meta, weights


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    mesh = make_mesh(meta)
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Bone"])
    rule.deform = rule.fk = True
    rule.subdivide = 2
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    segments = addon.rig_deform_segment_map(rig)["Bone"]
    assert len(segments) == 3 and all(mesh.vertex_groups.get(name) for name in segments)
    aliases = {name.removeprefix("DEF-") for name in segments}
    mask = mesh.modifiers.new("Segment Mask", "MASK")
    mask.show_viewport = False
    mask.vertex_group = segments[0]
    similar_name = mesh.vertex_groups.new(name="DEF-Bone.099")
    similar_name.add([0], .35, "REPLACE")
    addon.set_pair_vertex_group_mode(meta, rig, "META", discover=True)
    proxy = mesh.vertex_groups["Bone"]
    proxy.remove([0])
    proxy.add([1], .4, "REPLACE")
    expected = weights(mesh, "Bone")
    assert expected[0] == 0 and abs(expected[1] - .4) < 1e-6
    # The authoritative META proxy must win even if a stale destination
    # already has nonzero weights, including where the artist painted zero.
    mesh.vertex_groups.new(name="DEF-Bone").add([0, 1], .9, "REPLACE")
    rule = next(rule for rule in props.bone_rules if rule.bone_name == "Bone")
    rule.subdivide = 0
    rule.subdivide_weights = False
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    assert "1 subdivided weights consolidated" in props.status_message
    assert mask.vertex_group == "DEF-Bone"
    assert "Bone" not in addon.load_mesh_subdivide_weight_state(mesh)
    for mode, name in (("RIG", "DEF-Bone"), ("META", "Bone"), ("RIG", "DEF-Bone")):
        addon.set_pair_vertex_group_mode(meta, rig, mode, discover=True)
        assert not (set(mesh.vertex_groups.keys()) & (set(segments) | aliases))
        assert max(abs(a - b) for a, b in zip(weights(mesh, name), expected)) < 1e-6
        assert abs(weights(mesh, "DEF-Bone.099")[0] - .35) < 1e-6
    _payload, entry = addon.pair_vertex_group_entry(mesh, rig[addon.PAIR_UID_KEY])
    assert not any(b["rig"] in segments for b in entry["bindings"])
    assert "Bone" not in entry.get("subdivide_proxies", ())
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    assert "subdivided weights consolidated" not in props.status_message
    assert max(abs(a - b) for a, b in zip(weights(mesh, "DEF-Bone"), expected)) < 1e-6

    # A locked legacy weight is not overwritten or deleted by automatic repair.
    locked = mesh.vertex_groups.new(name=segments[0])
    locked.add([0], .75, "REPLACE")
    locked.lock_weight = True
    addon.record_mesh_vertex_group_bindings(
        mesh, meta, rig, (("Bone", segments[0].removeprefix("DEF-"), segments[0]),),
    )
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    assert "locked groups preserved for Bone" in props.status_message
    assert weights(mesh, segments[0])[0] == .75
    assert weights(mesh, "DEF-Bone")[0] == 0
    addon.unregister()
    print("SUBDIVIDE_COLLAPSE_META_EDIT_IDEMPOTENCE_AND_LOCKS_OK")


if __name__ == "__main__":
    main()
