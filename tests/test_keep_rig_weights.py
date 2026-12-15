"""Preserve actual painted RIG groups while rebuilding compatible deformation."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_subdivide_weights import load_addon, make_meta, make_mesh, weights


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in enumerate(("Single", "Other"), 1):
        bone = meta.data.edit_bones.new(name)
        bone.head, bone.tail = (i, 0, 0), (i, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = make_mesh(meta)
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)

    def rule_for(name):
        return next(r for r in props.bone_rules if r.bone_name == name)

    for name in ("Bone", "Single", "Other"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.deform = True
        if name != "Bone":
            mesh.vertex_groups.new(name=name).add([0], .2, "REPLACE")
    rule_for("Bone").subdivide = 2
    rule_for("Bone").subdivide_weights = True

    def generate(fast=False, status="FINISHED"):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {status}, props.status_message
        return props.rig_object

    rig = generate()
    groups = addon.rig_deform_segment_map(rig)
    split = groups["Bone"]
    single, = groups["Single"]
    other, = groups["Other"]
    mesh.vertex_groups[split[0]].add([4], .7, "REPLACE")
    mesh.vertex_groups[split[1]].add([4], .4, "REPLACE")
    mesh.vertex_groups[split[2]].remove([4])
    mesh.vertex_groups[split[2]].lock_weight = True
    mesh.vertex_groups[single].add([0], .83, "REPLACE")
    protected_names = [*split, single]
    exact = {name: weights(mesh, name) for name in protected_names}
    for name in ("Bone", "Single"):
        rule = rule_for(name)
        rule.keep_rig_overrides = rule.keep_rig_weights = True

    # Hierarchy edit while preserving the original DEF identities.
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    meta.data.edit_bones["Single"].parent = meta.data.edit_bones["Other"]
    bpy.ops.object.mode_set(mode="OBJECT")
    # Conflicting source groups used to overwrite (unsplit) or redistribute (split).
    mesh.vertex_groups.new(name="Single").add([0], .25, "REPLACE")
    mesh.vertex_groups.new(name="Other").add([0], .65, "REPLACE")
    assert generate() == rig
    assert rig.data.bones[single].parent.name == other
    assert {name: weights(mesh, name) for name in protected_names} == exact
    assert abs(weights(mesh, other)[0] - .65) < 1e-6
    assert "RIG weights kept: 2 mesh/bone bindings." in props.status_message
    assert mesh.vertex_groups[split[2]].lock_weight
    mesh.vertex_groups.remove(mesh.vertex_groups["Single"])

    # Apply a single existing DEF, including cleared influences, without
    # rewriting painted RIG groups. A locked destination defers its draft.
    mesh.vertex_groups.new(name="Other").add([1], .45, "REPLACE")
    mesh.vertex_groups[other].lock_weight = True
    generate(fast=True)
    assert abs(weights(mesh, other)[0] - .65) < 1e-6 and "Other" in mesh.vertex_groups
    mesh.vertex_groups[other].lock_weight = False
    generate(fast=True)
    assert weights(mesh, other)[0] == 0 and abs(weights(mesh, other)[1] - .45) < 1e-6
    assert "Other" not in mesh.vertex_groups
    assert {name: weights(mesh, name) for name in protected_names} == exact

    # Switch to META, deliberately edit the aggregate proxy, then switch
    # back using the native operator. It must leave the protected RIG groups intact.
    assert bpy.ops.shot_rig.switch_object() == {"FINISHED"}
    mesh.vertex_groups["Bone"].add([4], .22, "REPLACE")
    assert bpy.ops.shot_rig.switch_object() == {"FINISHED"}
    assert {name: weights(mesh, name) for name in protected_names} == exact
    assert abs(weights(mesh, "Bone")[4] - .22) < 1e-6
    assert bpy.ops.shot_rig.switch_object() == {"FINISHED"}
    generate()
    assert {name: weights(mesh, name) for name in protected_names} == exact
    assert abs(weights(mesh, "Bone")[4] - .22) < 1e-6

    # Fast Regenerate preserves protected RIG groups and their pending META draft.
    assert bpy.ops.shot_rig.switch_object() == {"FINISHED"}
    generate(fast=True)
    assert {name: weights(mesh, name) for name in protected_names} == exact
    assert abs(weights(mesh, "Bone")[4] - .22) < 1e-6
    rule_for("Bone").keep_rig_weights = False
    generate(fast=True)
    assert "Bone" not in mesh.vertex_groups
    assert abs(sum(weights(mesh, name)[4] for name in split) - .22) < 1e-6
    assert weights(mesh, split[2]) == exact[split[2]]
    assert abs(weights(mesh, split[0])[4] / weights(mesh, split[1])[4] - .7 / .4) < 1e-6
    exact = {name: weights(mesh, name) for name in protected_names}
    rule_for("Bone").keep_rig_weights = True
    # Retain another META draft for the later structure-change checks.
    mesh.vertex_groups.new(name="Bone").add([4], .22, "REPLACE")

    rule_for("Bone").subdivide = 0
    old_bones = {bone.name: bone.as_pointer() for bone in rig.data.bones}
    generate(status="CANCELLED")
    assert "Protected RIG weights cannot be mapped" in props.status_message
    assert {bone.name: bone.as_pointer() for bone in rig.data.bones} == old_bones
    assert {name: weights(mesh, name) for name in protected_names} == exact
    assert abs(weights(mesh, "Bone")[4] - .22) < 1e-6

    # Opt out: the saved META proxy can now supply the collapsed deform group.
    rule_for("Bone").keep_rig_weights = False
    mesh.vertex_groups[split[2]].lock_weight = False
    generate()
    collapsed, = addon.rig_deform_segment_map(rig)["Bone"]
    assert abs(weights(mesh, collapsed)[4] - .22) < 1e-6
    assert weights(mesh, single) == exact[single]
    addon.unregister()
    print("KEEP_RIG_WEIGHTS_GENERATE_SWITCH_FAST_AND_INCOMPATIBLE_OK")


if __name__ == "__main__":
    main()
