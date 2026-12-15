"""Tweak-only joints deform adjacent segments without moving downstream controls."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    context = bpy.context
    data = bpy.data.armatures.new("EyelidsProbe")
    meta = bpy.data.objects.new("META-EyelidsProbe", data)
    context.collection.objects.link(meta)
    addon.select_active(context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    names = [f"Eyelids.{i:03}.L" for i in range(6)]
    heights = (0, .025, .046, .050, .047, .029, .01)
    parent = None
    for i, name in enumerate(names):
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = (i * .05, 0, heights[i]), ((i + 1) * .05, 0, heights[i + 1])
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    for name in (names[0], names[-1]):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones[name])
        rule.enabled = rule.deform = rule.tweak = True
        rule.fk = rule.ik = rule.spline_ik = rule.target = False

    def generate(fast=False):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
        return props.rig_object

    def endpoints(rig):
        context.view_layer.update()
        evaluated = rig.evaluated_get(context.evaluated_depsgraph_get())
        return {bone.name: (bone.head.copy(), bone.tail.copy()) for bone in evaluated.pose.bones}

    for subdivisions in (0, 2):
        props.bone_rules[0].subdivide = subdivisions
        rig = generate()
        org = addon.rig_org_segment_map(rig)
        deform = addon.rig_deform_segment_map(rig)
        for previous, name in zip(names, names[1:-1]):
            assert rig.data.bones[org[name][0]].parent.name == org[previous][-1]
        boundary = rig.data.bones[org[names[-1]][0]]
        assert boundary.parent.name.startswith("MCH-")
        assert boundary.parent.parent.name == org[names[-2]][-1]

        before = endpoints(rig)
        joint = rig.pose.bones["Tweak-" + names[1]]
        joint.location.x += .005
        after = endpoints(rig)
        unchanged = [*org[names[1]], *org[names[2]], *deform[names[2]], "Tweak-" + names[3]]
        for name in unchanged:
            assert all((a - b).length < 1e-6 for a, b in zip(before[name], after[name])), name
        previous_def, next_def = deform[names[0]][-1], deform[names[1]][0]
        assert (after[previous_def][1] - after[next_def][0]).length < 1e-6
        assert (after[next_def][0] - before[next_def][0]).length > .004
        first_org = rig.data.bones[org[names[2]][0]].as_pointer()
        assert generate(fast=True) == rig
        assert rig.data.bones[org[names[2]][0]].as_pointer() == first_org
        refreshed = endpoints(rig)
        for name in [previous_def, next_def, *unchanged]:
            assert all((a - b).length < 1e-6 for a, b in zip(after[name], refreshed[name])), name

    addon.unregister()
    print("TWEAK_ONLY_SHARED_JOINTS_LOCAL_WITH_AND_WITHOUT_SUBDIVIDE_OK")


if __name__ == "__main__":
    main()
