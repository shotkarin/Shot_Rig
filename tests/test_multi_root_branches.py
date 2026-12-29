"""Several coincident META heads, including non-deforming branch starts."""
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion

sys.path.insert(0, str(Path(__file__).parent))
from test_conditional_base_parent import add_rule, load_addon


def check(addon, count):
    ctx = bpy.context
    props = ctx.scene.shot_rig_props
    addon.switch_to_object_mode(ctx)
    name = f"Joint{count}"
    meta = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    ctx.collection.objects.link(meta)
    addon.select_active(ctx, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    roots = ("Hip.L", "Hip.R", "Hips", "Spine", "Reverse", "Spacer", "Abdomen")[:count]
    for i, source in enumerate(roots):
        bone = meta.data.edit_bones.new(source)
        bone.head = (0, .1, .6)
        bone.tail = ((i - 2) * .2, .5, .15 * i)
        if source in ("Hip.L", "Hip.R"):
            leg = meta.data.edit_bones.new("Leg" + source[-2:])
            leg.parent = bone
            leg.head = bone.tail
            leg.tail = (bone.tail.x, .6, -.5)
            leg.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    assert bpy.ops.shot_rig.new_rig() == {"FINISHED"}
    for source in roots:
        rule = add_rule(addon, props, meta, source)
        if source in ("Hip.L", "Hip.R", "Spacer"):
            rule.fk = rule.deform = False
            rule.tweak = source != "Spacer"
            if rule.tweak:
                add_rule(addon, props, meta, "Leg" + source[-2:])
        if source == "Reverse":
            rule.switch_direction = True
        if source == "Abdomen":
            # Alphabetically first, but the joint must stay with a visible branch.
            rule.relations = rule.hide_generated = True
            rule.switch_parent = False
            rule.exclude_hidden_def = True
    assert addon.preview_generation_statistics(meta, props.bone_rules)["tgt"] == 1
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    pose = rig.pose.bones
    assert [b.name for b in pose if b.name.startswith("CTRL-")] == ["CTRL-Hips_Parent"]
    joint = pose["CTRL-Hips_Parent"]
    assert joint.parent.name == "Root"
    assert not joint.bone.hide and any(c.is_visible_effectively for c in joint.bone.collections)
    joint.location = (.2, .3, -.1)
    joint.rotation_quaternion = Quaternion((1, 2, 3), .45)
    ctx.view_layer.update()
    delta = joint.matrix @ joint.bone.matrix_local.inverted()
    for source in roots:
        b = pose[("MCH-" if source == "Spacer" else "ORG-") + source]
        assert joint in b.parent_recursive, b.name
        assert (b.head - delta @ b.bone.head_local).length < 1e-5, b.name
    for source in ("Leg.L", "Leg.R", *roots[2:]):
        if source in ("Spacer", "Abdomen"):
            continue
        b = pose["DEF-" + source]
        assert b.parent.name == "Root", b.name
        assert (b.head - delta @ b.bone.head_local).length < 1e-5, b.name
        assert (b.tail - delta @ b.bone.tail_local).length < 1e-5, b.name
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    print("SHARED_BRANCHES_OK", count)


if __name__ == "__main__":
    module = load_addon()
    for size in (3, 4, 6, 7):
        check(module, size)
    module.unregister()
