"""Native parent/segment hierarchy and upstream tweak dependencies."""
import importlib.util
from pathlib import Path

import bpy


def main():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("org_mch_fixture", root / "tests/test_subdivide_weights.py")
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    addon = fixture.load_addon()
    meta = fixture.make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    child = meta.data.edit_bones.new("Child")
    child.head, child.tail = (0, 0, 3), (0.4, 0, 4)
    child.parent = meta.data.edit_bones["Bone"]
    bpy.ops.object.mode_set(mode="OBJECT")
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Bone"])
    rule.deform = True
    rule.tweak = True
    rule.subdivide = 2
    rig = fixture.build(addon, meta, rule)
    org = addon.rig_org_segment_map(rig)
    for source, names in org.items():
        for index, name in enumerate(names):
            bone = rig.data.bones[name]
            if index:
                assert bone.parent.name == names[index - 1], (name, bone.parent.name)
            elif source == "Child":
                assert bone.parent.name == "MCH-Bone.003", bone.parent.name
    # Constraint targets must not live below their MCH owner in the hierarchy.
    bpy.context.view_layer.update()
    before = {b.name: b.matrix.copy() for b in rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones
              if b.name.startswith(("ORG-", "FK-"))}
    tweak = rig.pose.bones["Tweak-Bone.001"]
    tweak.location.x += .05
    bpy.context.view_layer.update()
    evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    for name, matrix in before.items():
        assert max(abs(evaluated.pose.bones[name].matrix[r][c] - matrix[r][c])
                   for r in range(4) for c in range(4)) < 1e-5, name
    tweak.location.x -= .05
    bpy.context.view_layer.update()
    for bone in rig.pose.bones:
        if not bone.name.startswith("MCH-"):
            continue
        if bone.bone.get('shot_rig_tweak_interpolation', False):
            continue
        assert bone.parent.name.startswith("ORG-")
        for constraint in bone.constraints:
            target = rig.pose.bones.get(getattr(constraint, "subtarget", ""))
            if target is None:
                continue
            ancestor = target.parent
            while ancestor:
                assert ancestor != bone, (bone.name, target.name)
                ancestor = ancestor.parent
    rule.tweak = False
    rig = fixture.build(addon, meta, rule, existing_rig=rig)
    assert rig.data.bones["ORG-Child"].parent.name == "ORG-Bone.002"
    rule.tweak = True
    rule.ik = True
    rig = fixture.build(addon, meta, rule, existing_rig=rig)
    connections = [c for b in rig.pose.bones for c in b.constraints if c.name == "No Stretch Connection"]
    assert connections
    assert all(c.subtarget.startswith("ORG-") for c in connections)
    rule.ik = False
    rule.subdivide = 2
    rule.relations = True
    rule.hide_parent = True
    rule.keep_deform_bones = False
    rig = fixture.build(addon, meta, rule, existing_rig=rig)
    segments = addon.rig_org_segment_map(rig)["Bone"]
    assert len(segments) == 3, segments
    assert "Bone" not in addon.rig_deform_segment_map(rig)
    assert all(abs(rig.data.bones[name].length - 1.0) < 1e-6 for name in segments)
    addon.unregister()
    print("ORG_MCH_CHAIN_SUBDIVIDE_AND_FALLBACK_OK")


if __name__ == "__main__":
    main()
