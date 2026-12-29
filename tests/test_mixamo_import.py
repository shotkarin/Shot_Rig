"""Native FBX round trip: frame offsets, Mixamo normalization and skinning."""
from pathlib import Path
import math
import sys
import tempfile

import bpy
from mathutils import Matrix, Quaternion

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_generated_system_ui import load_addon


def fixture():
    scene = bpy.context.scene
    bpy.ops.object.select_all(action="DESELECT")
    rig = bpy.data.objects.new("Mixamo", bpy.data.armatures.new("Mixamo"))
    scene.collection.objects.link(rig)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    rig.scale = (.01,) * 3
    rig.rotation_euler.x = math.pi / 2
    bpy.ops.object.mode_set(mode="EDIT")
    bones = rig.data.edit_bones
    parent = None
    for i, name in enumerate(("Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", "HeadTop_End")):
        b = bones.new("mixamorig:" + name)
        x = 5 if i >= 4 else 0
        b.head, b.tail = (x, 100 + i * 15, 0), (x, 115 + i * 15, 0)
        b.parent = parent
        parent = b
    parent = bones["mixamorig:Spine2"]
    for i, name in enumerate(("LeftArm", "LeftForeArm")):
        b = bones.new("mixamorig:" + name)
        b.head, b.tail = (15 + i * 30, 155, 0), (45 + i * 30, 155, 0)
        b.parent = parent
        parent = b
    for side, sign in (("Left", 1), ("Right", -1)):
        for i, suffix in enumerate(("Toe_End", "HandThumb4", "HandIndex4", "HandMiddle4",
                                    "HandRing4", "HandPinky4")):
            b = bones.new("mixamorig:" + side + suffix)
            b.parent = bones["mixamorig:Hips"]
            b.head, b.tail = (sign * 10, i * 5, 0), (sign * 14, i * 5, 0)
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = bpy.data.meshes.new("Skin")
    mesh.from_pydata([(0, 1, 0), (0, 1, 1.8), (.2, .5, 1.6)], [], [(0, 1, 2)])
    skin = bpy.data.objects.new("Skin", mesh)
    scene.collection.objects.link(skin)
    skin.modifiers.new("Skin", "ARMATURE").object = rig
    skin.vertex_groups.new(name="mixamorig:Hips").add([0], 1, "REPLACE")
    skin.vertex_groups.new(name="mixamorig:Head").add([1, 2], 1, "REPLACE")
    skin.select_set(True)
    hips = rig.pose.bones["mixamorig:Hips"]
    for frame in range(5):
        hips.location = (frame * 5, frame * 3, -frame * 17)
        hips.keyframe_insert("location", frame=frame)
        for name in ("Hips", "Spine2", "Neck"):
            b = rig.pose.bones["mixamorig:" + name]
            b.rotation_quaternion = Quaternion((2, 1, 0), .13 * frame)
            b.keyframe_insert("rotation_quaternion", frame=frame)
    scene.frame_start, scene.frame_end = 0, 4
    scene.frame_set(0)
    return rig


def read(path, operator, **kwargs):
    before = set(bpy.data.objects)
    assert operator(filepath=str(path), **kwargs) == {"FINISHED"}
    new = set(bpy.data.objects) - before
    obj = next(o for o in new if o.type == "ARMATURE")
    assert tuple(obj.animation_data.action.frame_range) == (1, 5)
    return obj, next(o for o in new if o.type == "MESH")


def points(mesh):
    obj = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [obj.matrix_world @ v.co for v in obj.data.vertices]


def check_straight_arm(addon, meta, mesh):
    ctx = bpy.context
    ctx.scene.frame_set(1)
    # FBX can encode the mesh unit conversion in the parent inverse rather
    # than object channels. Changing the armature must not drop this matrix.
    mesh.parent = meta
    inverse = Matrix.Rotation(math.pi / 2, 4, "X") @ Matrix.Scale(.01, 4)
    mesh.matrix_parent_inverse = inverse
    ctx.view_layer.update()
    addon.select_active(ctx, meta)
    assert bpy.ops.shot_rig.new_rig() == {"FINISHED"}
    addon.switch_to_object_mode(ctx)
    props = ctx.scene.shot_rig_props
    rule = props.bone_rules.add()
    rule.bone_name = "LeftArm"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["LeftArm"])
    rule.fk = rule.ik = rule.deform = True
    names = ("LeftArm", "LeftForeArm")
    assert addon.ik_chain_is_straight(meta, names)
    elbow = meta.data.bones["LeftForeArm"].head_local.copy()
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    assert mesh.parent == rig and mesh.matrix_parent_inverse == inverse
    for parent in (meta, rig):
        assert bpy.ops.shot_rig.switch_object() == {"FINISHED"}
        assert mesh.parent == parent and mesh.matrix_parent_inverse == inverse
    for name in ("FK-LeftForeArm", "DEF-LeftForeArm"):
        assert (rig.data.bones[name].head_local - elbow).length < 1e-5
    assert addon.ik_chain_is_straight(meta, names)
    rig[addon.ik_fk_property_key(rule)] = 1.
    rig.update_tag()
    ctx.view_layer.update()
    goal = rig.pose.bones["IK-LeftForeArm_Target"]
    matrix = goal.matrix.copy()
    matrix.translation = goal.head.lerp(rig.pose.bones["DEF-LeftArm"].head, .3)
    goal.matrix = matrix
    ctx.view_layer.update()
    assert (rig.pose.bones["DEF-LeftForeArm"].tail - goal.head).length < .001


def main():
    addon = load_addon()
    source = fixture()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mixamo.fbx"
        assert bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, add_leaf_bones=False,
                                        bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False,
                                        bake_anim_simplify_factor=0.) == {"FINISHED"}
        raw, original = read(path, bpy.ops.wm.fbx_import)
        plain, _ = read(path, bpy.ops.shot_rig.import_fbx, normalize_mixamo=False)
        rig, mesh = read(path, bpy.ops.shot_rig.import_fbx, normalize_mixamo=True)
    assert tuple(source.animation_data.action.frame_range) == (0, 4)
    addon.shift_zero_start([rig.animation_data.action])
    assert tuple(rig.animation_data.action.frame_range) == (1, 5)
    assert len(plain.data.bones) == 21 and "mixamorig:Hips" in plain.data.bones
    assert len(rig.data.bones) == 8 and "Head" in mesh.vertex_groups
    assert {b.name for b in rig.data.bones if b.use_connect} == {"Spine", "Spine1", "Spine2", "Neck"}
    assert all((b.head_local - b.parent.tail_local).length < 1e-5 for b in rig.data.bones
               if b.parent and b.name != "LeftArm")
    for f in range(1, 6):
        bpy.context.scene.frame_set(f)
        assert abs(rig.scale.x - 1) < 1e-6 and abs(rig.rotation_euler.x) < 1e-6
        expected = raw.pose.bones["mixamorig:Hips"].location * .01
        assert (rig.pose.bones["Hips"].location - expected).length < 1e-5
        error = max((a - b).length for a, b in zip(points(original), points(mesh)))
        assert error < 1e-5, (f, error)
    check_straight_arm(addon, rig, mesh)
    print("PASS: Mixamo import, frame 1, joints, end markers, animation, skin and IK")


if __name__ == "__main__":
    main()
