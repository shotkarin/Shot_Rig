import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import uuid

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_retarget_set_paste_stability_test",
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


def make_armature(name, bone_names):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for index, bone_name in enumerate(bone_names):
        bone = data.edit_bones.new(bone_name)
        bone.head = (index * 2.0, 0.0, 0.0)
        bone.tail = (index * 2.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def activate(module, rig):
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    bpy.context.scene.shot_rig_props.retarget_owner_object = rig


def add_rule(module, rig, owner, target, constraint_type, influence):
    rule = rig.shot_rig_retarget_rules.add()
    rule.uid = uuid.uuid4().hex
    rule.owner_bone = owner
    rule.target_bone = target
    rule.constraint_type = constraint_type
    rule.influence = influence
    module.sync_retarget_constraint(rule, None)
    return rule


def rule_for_owner(rig, owner):
    return next(
        rule
        for rule in rig.shot_rig_retarget_rules
        if rule.owner_bone == owner
    )


def main():
    module = load_addon()
    source = make_armature("RIG-PasteSource", ("A", "B", "D"))
    source_target = make_armature("PasteSourceTarget", ("TA", "TB", "TD"))
    destination = make_armature("RIG-PasteDestination", ("A", "B", "C"))
    destination_target = make_armature(
        "PasteDestinationTarget",
        ("TA", "TB", "TC"),
    )
    replacement_target = make_armature(
        "PasteReplacementTarget",
        ("TA", "TB", "TC"),
    )

    activate(module, source)
    source.shot_rig_retarget_target = source_target
    add_rule(module, source, "A", "TA", "COPY_LOCATION", 0.25)
    source_b = add_rule(
        module,
        source,
        "B",
        "TB",
        "COPY_ROTATION",
        0.50,
    )
    source_b.enabled = False
    add_rule(module, source, "D", "TD", "COPY_SCALE", 0.75)
    assert "FINISHED" in bpy.ops.shot_rig.copy_retarget_set()
    assert len(module.RETARGET_RULE_SET_CLIPBOARD["blocks"]) == 3
    assert (
        module.RETARGET_RULE_SET_CLIPBOARD["source_target"]
        == source_target.name
    )

    activate(module, destination)
    destination.shot_rig_retarget_target = destination_target
    existing_a = add_rule(
        module,
        destination,
        "A",
        "TA",
        "COPY_LOCATION",
        0.95,
    )
    existing_b = add_rule(
        module,
        destination,
        "B",
        "TB",
        "COPY_SCALE",
        0.80,
    )
    existing_c = add_rule(
        module,
        destination,
        "C",
        "TC",
        "COPY_TRANSFORMS",
        1.0,
    )
    destination.shot_rig_retarget_active_index = 2
    existing_a_pointer = existing_a.as_pointer()
    existing_a_constraint = destination.pose.bones["A"].constraints.get(
        module.retarget_constraint_name(existing_a.uid)
    )
    existing_a_constraint_pointer = existing_a_constraint.as_pointer()
    replaced_b_constraint = destination.pose.bones["B"].constraints.get(
        module.retarget_constraint_name(existing_b.uid)
    )
    replaced_b_constraint_pointer = replaced_b_constraint.as_pointer()

    for _iteration in range(20):
        assert "FINISHED" in bpy.ops.shot_rig.paste_retarget_set()
        assert len(destination.shot_rig_retarget_rules) == 3
        assert rule_for_owner(destination, "A").as_pointer() == existing_a_pointer
        assert destination.pose.bones["A"].constraints.get(
            module.retarget_constraint_name(existing_a.uid)
        ).as_pointer() == existing_a_constraint_pointer
        assert rule_for_owner(destination, "C").uid == existing_c.uid
        assert replaced_b_constraint.as_pointer() == replaced_b_constraint_pointer
        assert replaced_b_constraint.mute
        assert replaced_b_constraint.name.startswith(
            module.RETIRED_RETARGET_CONSTRAINT_PREFIX
        )
        assert destination.shot_rig_retarget_rules[
            destination.shot_rig_retarget_active_index
        ].owner_bone == "C"

    pasted_a = rule_for_owner(destination, "A")
    pasted_b = rule_for_owner(destination, "B")
    assert abs(pasted_a.influence - 0.25) < 1e-6
    assert pasted_b.constraint_type == "COPY_ROTATION"
    assert pasted_b.target_bone == "TB"
    assert not pasted_b.enabled
    assert destination.pose.bones["B"].constraints.get(
        module.retarget_constraint_name(pasted_b.uid)
    ).mute
    assert all(
        constraint.target == destination_target
        for pose_bone in destination.pose.bones
        for constraint in pose_bone.constraints
        if constraint.name.startswith("Shot_Rig Retarget [")
    )
    destination.shot_rig_retarget_target = replacement_target
    assert all(
        constraint.target == replacement_target
        for rule in destination.shot_rig_retarget_rules
        for constraint in (
            destination.pose.bones[rule.owner_bone].constraints.get(
                module.retarget_constraint_name(rule.uid)
            ),
        )
        if constraint is not None
    )
    assert rule_for_owner(destination, "B").target_bone == "TB"
    assert "D" in destination.shot_rig_retarget_status_message

    bulk_bones = tuple(f"Control-{index:02d}" for index in range(21))
    bulk_targets = tuple(f"Target-{index:02d}" for index in range(21))
    bulk_source = make_armature("RIG-BulkSource", bulk_bones)
    bulk_source_target = make_armature("BulkSourceTarget", bulk_targets)
    bulk_destination = make_armature("RIG-BulkDestination", bulk_bones)
    activate(module, bulk_source)
    bulk_source.shot_rig_retarget_target = bulk_source_target
    for owner_bone, target_bone in zip(bulk_bones, bulk_targets):
        add_rule(
            module,
            bulk_source,
            owner_bone,
            target_bone,
            "COPY_TRANSFORMS",
            1.0,
        )
    assert "FINISHED" in bpy.ops.shot_rig.copy_retarget_set()
    activate(module, bulk_destination)
    for _iteration in range(10):
        assert "FINISHED" in bpy.ops.shot_rig.paste_retarget_set()
        assert len(bulk_destination.shot_rig_retarget_rules) == 21

    module.unregister()
    print("RETARGET_SET_PASTE_STABILITY_OK")


if __name__ == "__main__":
    main()
