"""Generate real Blender rigs and measure per-vertex skin weights."""
from itertools import product
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_spline_subdivide import make_meta
from test_subdivide_weights import load_addon, weights


def main():
    addon = load_addon()
    ctx = bpy.context
    cases = [("FK", n, t, bb) for n, t, bb in product((0, 1, 3), (False, True), (False, True))]
    cases += [(mode, n, t, t) for mode, n, t in product(("Deform", "IK", "SPL", "FK/IK/SPL"), (0, 2), (False, True))]
    max_error = 0.0
    for mode, subdivide, tweak, handles in cases:
        label = (mode, subdivide, tweak, handles)
        addon.switch_to_object_mode(ctx)
        old_objects = set(bpy.data.objects)
        bpy.ops.object.select_all(action="DESELECT")
        meta = make_meta()
        props = ctx.scene.shot_rig_props
        addon.switch_stored_rig_context(props, meta_obj=meta)
        for name in ("A", "End"):
            rule = props.bone_rules.add()
            rule.bone_name = name
            rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
            addon.mark_rule_owner(rule, meta)
            rule.deform = True
            if name == "A":
                rule.subdivide = subdivide
                rule.tweak = tweak
                rule.bbone_segments = 5 if handles else 1
                rule.bb_handles = handles
                rule.fk = mode in {"FK", "FK/IK/SPL"}
                rule.ik = mode in {"IK", "FK/IK/SPL"}
                rule.spline_ik = mode in {"SPL", "FK/IK/SPL"}
                rule.spline_control_count = 3
        data = bpy.data.meshes.new("Skin_Data")
        fractions = (0., .125, .25, .375, .5, .625, .75, .875, 1.)
        data.from_pydata([(x, y, z) for z in fractions for x, y in ((-.15, .1), (.15, -.1))], [], [])
        skin = bpy.data.objects.new("Skin", data)
        ctx.collection.objects.link(skin)
        modifier = skin.modifiers.new("Armature", "ARMATURE")
        modifier.object = meta
        source = skin.vertex_groups.new(name="A")
        second = skin.vertex_groups.new(name="End")
        mask = skin.vertex_groups.new(name="User Mask")
        a_expected, end_expected = [], []
        for v in data.vertices:
            a = 0.0 if v.index == 7 else .18 + .6 * v.co.z
            b = 0.0 if v.index == 7 else (1.0 if v.index % 2 == 0 else .86) - a
            if a:
                source.add([v.index], a, "REPLACE")
            if b:
                second.add([v.index], b, "REPLACE")
            mask.add([v.index], .23, "REPLACE")
            a_expected.append(a)
            end_expected.append(b)

        def generate():
            addon.switch_to_object_mode(ctx)
            addon.select_active(ctx, meta)
            assert bpy.ops.shot_rig.generate() == {"FINISHED"}, (label, props.status_message)
            return props.rig_object

        def compare(rig, n):
            nonlocal max_error
            assert modifier.object == rig and modifier.use_vertex_groups, label
            names = addon.rig_deform_segment_map(rig).get("A", ("DEF-A",))
            assert len(names) == n + 1, (label, names)
            assert all(rig.data.bones[name].use_deform for name in (*names, "DEF-End")), (label, names)
            arrays = [weights(skin, name) for name in names]
            intended = set((*names, "DEF-End"))
            deform = {g.index for g in skin.vertex_groups if (bone := rig.data.bones.get(g.name)) and bone.use_deform}
            weighted = {assignment.group for v in data.vertices for assignment in v.groups if assignment.weight > 1e-7}
            assert {skin.vertex_groups[index].name for index in deform & weighted} == intended, label
            end = weights(skin, "DEF-End")
            masks = weights(skin, "User Mask")
            for vertex, (actual, a, b) in enumerate(zip(zip(*arrays), a_expected, end_expected)):
                total = sum(w.weight for w in data.vertices[vertex].groups if w.group in deform)
                error = max(abs(sum(actual) - a), abs(end[vertex] - b), abs(masks[vertex] - .23), abs(total - a - b))
                assert error < 2e-6, (label, vertex, actual, a, b, total)
                max_error = max(error, max_error)
            if n:
                assert arrays[0][0] > .17 and arrays[-1][-1] > .77, (label, arrays)
                assert all(array[0] == 0 for array in arrays[1:]), label
                assert all(array[-1] == 0 for array in arrays[:-1]), label
                # On this straight source bone, the boundary of the first
                # two segments must blend their influences equally.
                if n in (1, 3):
                    vertex = 2 * fractions.index(1 / (n + 1))
                    assert all(abs(array[vertex] - a_expected[vertex] / 2) < 2e-6 for array in arrays[:2]), label
                    assert all(array[vertex] == 0 for array in arrays[2:]), label
            return arrays

        rig = generate()
        initial = compare(rig, subdivide)

        def compare_with_initial(rig):
            actual = compare(rig, subdivide)
            delta = max(abs(a-b) for before, after in zip(initial, actual) for a, b in zip(before, after))
            assert delta < 2e-6, (label, "segment distribution changed", delta)

        tweak_count = sum(b.name.startswith(("Tweak-A", "TweakS-A", "TweakE-A")) for b in rig.pose.bones)
        assert bool(tweak_count) == tweak, (label, tweak_count)
        assert any(b.name.startswith(("BBSH-A", "BBEH-A")) for b in rig.pose.bones) == handles, label
        assert any(b.name.startswith("IK-A") for b in rig.pose.bones) == (mode in {"IK", "FK/IK/SPL"}), label
        assert any(b.name.startswith("SPL-A") for b in rig.pose.bones) == (mode in {"SPL", "FK/IK/SPL"}), label
        if tweak and subdivide:
            assert tweak_count > 1, (label, tweak_count)
        for _ in range(2):
            addon.set_pair_vertex_group_mode(meta, rig, "META")
            assert max(abs(a-b) for a,b in zip(weights(skin, "A"), a_expected)) < 2e-6, label
            addon.set_pair_vertex_group_mode(meta, rig, "RIG")
            compare_with_initial(rig)
        compare_with_initial(generate())
        if mode == "FK" and subdivide == 3:
            # Rebuild with a different split count and then without a split.
            for count in (1, 0):
                rule = next(item for item in props.bone_rules if item.bone_name == "A")
                rule.subdivide = count
                compare(generate(), count)
        print("SKIN_MATRIX_OK", label, "vertices", len(data.vertices), flush=True)
        addon.switch_to_object_mode(ctx)
        addon.switch_stored_rig_context(props)
        for obj in set(bpy.data.objects) - old_objects:
            bpy.data.objects.remove(obj, do_unlink=True)

    print("SKIN_MATRIX_CASES", len(cases), "MAX_ABS_WEIGHT_ERROR", max_error, flush=True)
    addon.unregister()


if __name__ == "__main__":
    main()
