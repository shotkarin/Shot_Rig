"""Native Blender regression for shared Tweak isolation on Only Children."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_generated_system_ui import load_addon


def make_rig(addon, case):
    ctx = bpy.context
    addon.switch_to_object_mode(ctx)
    data = bpy.data.armatures.new(case)
    meta = bpy.data.objects.new(f"META-{case}", data)
    ctx.scene.collection.objects.link(meta)
    addon.select_active(ctx, meta)
    bpy.ops.object.mode_set(mode="EDIT")

    def make_bone(name, head, tail, parent=None):
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = data.edit_bones[parent]

    make_bone("Upper", (0, 0, 0), (0, 1, 0))
    separate = case == "Separate"
    make_bone("Bridge", (.2 if separate else 0, 1, 0), (.5, 1.4, 0), "Upper")
    make_bone("Branch", (.5, 1.4, 0) if separate else (0, 1, 0), (-.3, 2, 0), "Bridge")
    make_bone("Finger", (-.3, 2, 0), (-.5, 2.5, .2), "Branch")
    bpy.ops.object.mode_set(mode="OBJECT")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in ("Upper", "Bridge", "Branch", "Finger"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
        rule.deform, rule.fk = True, name != "Branch" or case == "DrivenBranch"
        rule.tweak = not (case == "NoDownstreamTweak" and name in {"Branch", "Finger"})
        if name == "Bridge" and case != "Visible":
            rule.relations = True
            rule.hide_parent = True
            rule.keep_deform_bones = case == "KeepDeform"
            rule.subdivide = 2 if case == "Split" else 0
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    return meta, props.rig_object


def owned_copy_locations(rig):
    return {b.name: c for b in rig.pose.bones if b.name.startswith("MCH-")
            for c in b.constraints if c.type == "COPY_LOCATION" and c.target == rig}


def matrices(rig, names):
    bpy.context.view_layer.update()
    evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return {name: evaluated.pose.bones[name].matrix.copy() for name in names}


def main():
    addon = load_addon()
    meta, rig = make_rig(addon, "Isolate")
    locations = owned_copy_locations(rig)
    assert {name for name, c in locations.items() if c.mute} == {"MCH-Bridge"}
    copy = locations["MCH-Bridge"]
    assert copy.subtarget == locations["MCH-Branch"].subtarget
    assert rig.pose.bones["MCH-Bridge"].constraints["Stretch To"].mute is False
    assert rig.data.bones["ORG-Branch"].parent.name == "MCH-Bridge"
    assert "DEF-Bridge" not in rig.data.bones
    own_joint = locations["MCH-Finger"].subtarget
    tracked = ("ORG-Branch", own_joint, "DEF-Branch")
    before = matrices(rig, tracked)
    control = rig.pose.bones[copy.subtarget]
    control.location.x += .05
    after = matrices(rig, tracked)
    for name in tracked[:2]:
        assert max(abs(after[name][i][j] - before[name][i][j])
                   for i in range(4) for j in range(4)) < 1e-5, name
    assert (after["DEF-Branch"].translation - before["DEF-Branch"].translation).length > .04
    control.location.x -= .05
    copy_pointer = copy.as_pointer()
    addon.switch_to_object_mode(bpy.context)
    addon.select_active(bpy.context, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}
    copy = owned_copy_locations(rig)["MCH-Bridge"]
    assert copy.mute and copy.as_pointer() == copy_pointer

    # Generate the same fixture with the legacy constraint to verify the
    # comparison against an independently built Blender dependency graph.
    build_mch_constraints = addon.add_mch_constraints

    def legacy_constraints(bone, target, start, end, *, isolate_start=False):
        build_mch_constraints(bone, target, start, end)

    addon.add_mch_constraints = legacy_constraints
    try:
        _meta, legacy_rig = make_rig(addon, "Legacy")
    finally:
        addon.add_mch_constraints = build_mch_constraints
    legacy_copy = owned_copy_locations(legacy_rig)["MCH-Bridge"]
    assert not legacy_copy.mute
    legacy_tracked = (*tracked, "MCH-Bridge", legacy_copy.subtarget)
    before_legacy = matrices(legacy_rig, legacy_tracked)
    legacy_rig.pose.bones[legacy_copy.subtarget].location.x += .05
    after_legacy = matrices(legacy_rig, legacy_tracked)
    legacy_drift = {name: (after_legacy[name].translation - before_legacy[name].translation).length
                    for name in legacy_tracked}
    assert legacy_drift[own_joint] > .001, legacy_drift

    for case in ("KeepDeform", "Visible", "Separate", "NoDownstreamTweak", "DrivenBranch", "Split"):
        _meta, rig = make_rig(addon, case)
        assert not any(c.mute for c in owned_copy_locations(rig).values()), case
        if case == "KeepDeform":
            assert "DEF-Bridge" in rig.data.bones
        if case == "DrivenBranch":
            assert rig.pose.bones["ORG-Branch"].constraints.get("FK Copy Transforms")
    addon.unregister()
    print("HIDDEN_TWEAK_ISOLATION_AND_FAST_REFRESH_OK")


if __name__ == "__main__":
    main()
