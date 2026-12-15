import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_conditional_parent_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    return module


def new_meta(name, roots=1):
    armature = bpy.data.armatures.new(f"{name}_Data")
    meta = bpy.data.objects.new(name, armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for root_index in range(roots):
        x = root_index * 2.0
        root_name = "Body" if root_index == 0 else f"Body{root_index + 1}"
        root = armature.edit_bones.new(root_name)
        root.head = (x, 0.0, 0.0)
        root.tail = (x, 0.0, 1.0)
        if root_index != 0:
            continue
        middle = armature.edit_bones.new("Middle")
        middle.head = root.tail
        middle.tail = (x + 0.25, 0.0, 2.0)
        middle.parent = root
        end = armature.edit_bones.new("End")
        end.head = middle.tail
        end.tail = (x + 0.25, 0.0, 3.0)
        end.parent = middle
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_rule(module, props, meta, bone_name, *, target=False, ik=False, remove_parent=False):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule.enabled = True
    rule.deform = not target
    rule.target = target
    rule.fk = not target and not ik
    rule.ik = ik
    rule.spline_ik = False
    rule.tweak = False
    rule.relations = remove_parent
    rule.remove_parent = remove_parent
    return rule


def clear_scene_armatures():
    bpy.ops.object.mode_set(mode="OBJECT") if bpy.context.object else None
    for obj in list(bpy.data.objects):
        if obj.type == "ARMATURE":
            bpy.data.objects.remove(obj, do_unlink=True)


def set_channel_settings(pose_bone, rotation_mode):
    pose_bone.rotation_mode = rotation_mode
    pose_bone.lock_location = (True, False, True)
    pose_bone.lock_rotation = (False, True, False)
    pose_bone.lock_scale = (True, False, False)
    pose_bone.lock_rotation_w = True
    pose_bone.lock_rotations_4d = False


def assert_channel_settings(source, destination):
    assert destination.rotation_mode == source.rotation_mode
    assert tuple(destination.lock_location) == tuple(source.lock_location), (
        source.name,
        destination.name,
        tuple(source.lock_location),
        tuple(destination.lock_location),
    )
    assert tuple(destination.lock_rotation) == tuple(source.lock_rotation)
    assert tuple(destination.lock_scale) == tuple(source.lock_scale)
    assert destination.lock_rotation_w == source.lock_rotation_w
    assert destination.lock_rotations_4d == source.lock_rotations_4d


def assert_rest_transform(source, destination):
    assert (destination.head_local - source.head_local).length < 0.000001
    assert (destination.tail_local - source.tail_local).length < 0.000001
    assert max(
        abs(destination.matrix_local[row][column] - source.matrix_local[row][column])
        for row in range(4)
        for column in range(4)
    ) < 0.000001


def assert_parent_transform(source, destination, switch_direction=False):
    source_vector = source.tail_local - source.head_local
    expected_head = (
        source.tail_local if switch_direction else source.head_local
    )
    expected_tail = expected_head + source_vector
    assert (destination.head_local - expected_head).length < 0.000001
    assert (destination.tail_local - expected_tail).length < 0.000001
    assert (
        destination.vector.normalized() - source_vector.normalized()
    ).length < 0.000001
    assert max(
        abs(
            destination.matrix_local[row][column]
            - source.matrix_local[row][column]
        )
        for row in range(3)
        for column in range(3)
    ) < 0.000001


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props
    module.IS_UPDATING_RULE_DEPENDENCIES = True

    meta = new_meta("META-Single")
    meta.location = (2.0, -1.0, 0.5)
    props.meta_object = meta
    set_channel_settings(meta.pose.bones["Body"], "ZYX")
    add_rule(module, props, meta, "Body", target=True)
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Single",
        props.bone_rules,
    )
    assert tuple(round(value, 6) for value in rig.location) == (0.0, 0.0, 0.0)
    assert "CTRL-Body" in rig.data.bones
    assert "CTRL-Body_Parent" not in rig.data.bones
    assert rig.data.bones["CTRL-Body"].parent.name == "Root"
    assert_channel_settings(
        meta.pose.bones["Body"],
        rig.pose.bones["CTRL-Body"],
    )

    props.bone_rules.clear()
    clear_scene_armatures()
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    meta = new_meta("META-IK")
    props.meta_object = meta
    set_channel_settings(meta.pose.bones["Body"], "YZX")
    set_channel_settings(meta.pose.bones["End"], "XZY")
    add_rule(module, props, meta, "Body", ik=True)
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-IK",
        props.bone_rules,
    )
    parent = rig.data.bones["CTRL-Body_Parent"]
    assert_parent_transform(meta.data.bones["Body"], parent)
    pole_name = module.automatic_ik_pole_bone_name("Body")
    assert rig.data.bones[pole_name].parent == parent
    # A standalone target without a separate FK successor keeps its space.
    assert rig.data.bones[module.ik_target_bone_name("End")].parent.name == "Root"
    parent_pose = rig.pose.bones[module.ik_parent_bone_name("Body")]
    assert tuple(parent_pose.lock_location) == (True, True, True)
    assert tuple(parent_pose.lock_rotation) == (True, True, True)
    assert parent_pose.lock_rotation_w
    assert tuple(parent_pose.lock_scale) == (False, False, False)
    pole_pose = rig.pose.bones[pole_name]
    assert tuple(pole_pose.lock_location) == (False, False, False)
    assert tuple(pole_pose.lock_rotation) == (True, True, True)
    assert pole_pose.lock_rotation_w
    assert tuple(pole_pose.lock_scale) == (True, True, True)
    assert_channel_settings(
        meta.pose.bones["Body"],
        rig.pose.bones["IK-Body"],
    )
    assert_channel_settings(
        meta.pose.bones["End"],
        rig.pose.bones[module.ik_target_bone_name("End")],
    )

    # A disconnected IK start still has a working parent, pole and solver;
    # the extra visible base isn't needed to supply their Root space.
    module.switch_to_object_mode(bpy.context)
    module.select_active(bpy.context, meta)
    bpy.ops.object.mode_set(mode="EDIT")
    for name in ("Middle", "End"):
        bone = meta.data.edit_bones[name]
        bone.head.x += 0.4
        bone.tail.x += 0.4
    bpy.ops.object.mode_set(mode="OBJECT")
    offset_rig = module.build_rig_from_meta(bpy.context, meta, "RIG-IK-Offset", props.bone_rules)
    assert "CTRL-Body_Parent" not in offset_rig.data.bones
    assert offset_rig.data.bones[pole_name].parent.name == "Root"
    assert any(c.type == "IK" and c.pole_subtarget == pole_name for b in offset_rig.pose.bones for c in b.constraints)

    props.bone_rules.clear()
    clear_scene_armatures()
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    meta = new_meta("META-Multiple", roots=2)
    props.meta_object = meta
    set_channel_settings(meta.pose.bones["Body"], "XYZ")
    set_channel_settings(meta.pose.bones["Body2"], "ZYX")
    add_rule(module, props, meta, "Body")
    add_rule(module, props, meta, "Body2")
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Multiple",
        props.bone_rules,
    )
    for source_name in ("Body", "Body2"):
        assert f"CTRL-{source_name}_Parent" not in rig.data.bones
        child = rig.data.bones[f"ORG-{source_name}"]
        assert child.parent.name == "Root"
        assert rig.data.bones[f"FK-{source_name}"].parent.name == "Root"
        assert_channel_settings(
            meta.pose.bones[source_name],
            rig.pose.bones[f"FK-{source_name}"],
        )

    # Switch Direction still has its hidden original-orientation proxy, but
    # switching a completely isolated FK root must not create another CTRL.
    next(rule for rule in props.bone_rules if rule.bone_name == "Body2").switch_direction = True
    isolated = module.build_rig_from_meta(bpy.context, meta, "RIG-Isolated-SD", props.bone_rules)
    assert "CTRL-Body2_Parent" not in isolated.data.bones
    assert isolated.data.bones["MCH-Body2_SD"].parent.name == "Root"
    assert isolated.data.bones["FK-Body2"].parent.name == "MCH-Body2_SD"

    props.bone_rules.clear()
    clear_scene_armatures()
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    meta = new_meta("META-MixedTargetRoots", roots=3)
    props.meta_object = meta
    bpy.ops.object.mode_set(mode="EDIT")
    shared = meta.data.edit_bones["Body2"]
    shared.head = meta.data.edit_bones["Body"].tail.copy()
    shared.tail = shared.head + (meta.data.edit_bones["Body"].x_axis * 0.5)
    bpy.ops.object.mode_set(mode="OBJECT")
    body_rule = add_rule(module, props, meta, "Body")
    body_rule.switch_direction = True
    add_rule(module, props, meta, "Body2", target=True)
    add_rule(module, props, meta, "Body3", target=True)
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    stats = module.preview_generation_statistics(meta, props.bone_rules)
    rig = module.build_rig_from_meta(
        bpy.context, meta, "RIG-MixedTargetRoots", props.bone_rules
    )
    assert_parent_transform(meta.data.bones["Body"], rig.data.bones["CTRL-Body_Parent"], switch_direction=True)
    assert rig.data.bones["CTRL-Body2"].parent.name == "CTRL-Body2_Parent"
    assert "CTRL-Body3_Parent" not in rig.data.bones
    assert rig.data.bones["CTRL-Body3"].parent.name == "Root"
    assert stats["tgt"] == sum(bone.name.startswith("CTRL-") for bone in rig.data.bones)

    props.bone_rules.clear()
    clear_scene_armatures()
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    meta = new_meta("META-RemoveParent", roots=2)
    props.meta_object = meta
    add_rule(module, props, meta, "Body", remove_parent=True)
    add_rule(module, props, meta, "Body2")
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rig = module.build_rig_from_meta(
        bpy.context, meta, "RIG-RemoveParent", props.bone_rules
    )
    assert "CTRL-Body_Parent" not in rig.data.bones
    assert rig.data.bones["DEF-Body"].parent.name == "Root"
    assert rig.data.bones["FK-Body"].parent is None

    module.unregister()
    print("CONDITIONAL_BASE_PARENT_TEST_OK")


if __name__ == "__main__":
    main()
