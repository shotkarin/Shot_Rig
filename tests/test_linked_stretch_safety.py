import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import os
import tempfile

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_linked_stretch_safety_test",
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


def make_meta():
    armature = bpy.data.armatures.new("META-LinkStretch_Data")
    meta = bpy.data.objects.new("META-LinkStretch", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parent = None
    points = (
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 0.0, 1.0), (0.35, 0.0, 2.0)),
        ((0.35, 0.0, 2.0), (0.35, 0.0, 3.0)),
    )
    for index, (head, tail) in enumerate(points):
        bone = armature.edit_bones.new(f"Bone.{index + 1:03d}")
        bone.head = head
        bone.tail = tail
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def driver_for(rig, data_path):
    return rig.animation_data.drivers.find(data_path)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Bone.001"],
    )
    rule.enabled = True
    rule.include_children = True
    rule.fk = True
    rule.ik = True
    rule.stretch_ik = False
    follow_rule = props.bone_rules.add()
    follow_rule.bone_name = "Bone.003"
    follow_rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Bone.003"],
    )
    follow_rule.enabled = True
    follow_rule.include_children = True
    follow_rule.fk = True
    follow_rule.ik = False
    follow_rule.stretch_ik = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    module.mark_rule_owner(rule, meta)
    module.mark_rule_owner(follow_rule, meta)
    props.loaded_meta_name = meta.name
    module.LOADED_META_OBJECTS[props.id_data.as_pointer()] = meta

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-LinkStretch",
        props.bone_rules,
    )
    module.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    module.load_bone_rules_from_rig(props, rig, meta)
    rule = next(candidate for candidate in props.bone_rules if candidate.ik)
    module.ensure_rig_pair_identity(meta, rig)
    module.IS_SWITCHING_RIG_CONTEXT = True
    props.rig_object = rig
    module.IS_SWITCHING_RIG_CONTEXT = False

    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="POSE")

    # Stretch-capable ORG bones are prepared once during generation. Runtime
    # toggling must never require an Edit Mode change on a Library Override.
    for name in ("Bone.002", "Bone.003"):
        assert not rig.data.bones[f"ORG-{name}"].use_connect

    stretch_key = module.stretch_property_key(rule)
    for name in ("Bone.001", "Bone.002"):
        ik_bone = rig.pose.bones[f"IK-{name}"]
        ik_driver = driver_for(rig, ik_bone.path_from_id("ik_stretch"))
        assert ik_driver is not None and ik_driver.is_valid
        copy_scale = rig.pose.bones[f"ORG-{name}"].constraints[
            "Root Copy Scale"
        ]
        scale_driver = driver_for(
            rig,
            copy_scale.path_from_id("influence"),
        )
        assert scale_driver is not None and scale_driver.is_valid
        assert not copy_scale.mute
    for name in ("Bone.002", "Bone.003"):
        connection = rig.pose.bones[f"ORG-{name}"].constraints[
            "No Stretch Connection"
        ]
        connection_driver = driver_for(
            rig,
            connection.path_from_id("influence"),
        )
        assert connection_driver is not None and connection_driver.is_valid

    rig[module.ik_fk_property_key(rule)] = 1.0
    target = rig.pose.bones[module.ik_target_bone_name("Bone.002")]
    target.location.z += 3.0
    rig.update_tag()
    bpy.context.view_layer.update()
    baseline_tail = rig.pose.bones["ORG-Bone.003"].tail.copy()
    assert (
        rig.pose.bones["ORG-Bone.003"].head
        - rig.pose.bones["ORG-Bone.002"].tail
    ).length < 1e-5
    assert (
        rig.pose.bones["ORG-Bone.003"].head - target.head
    ).length > 0.5

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.stretch_ik = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    assert module.apply_ik_stretch(bpy.context, rule, props)
    bpy.context.view_layer.update()
    stretched_tail = rig.pose.bones["ORG-Bone.003"].tail.copy()
    assert (stretched_tail - baseline_tail).length > 0.5
    assert (
        rig.pose.bones["ORG-Bone.003"].head - target.head
    ).length < 1e-4
    assert rig[stretch_key] is True
    for name in ("Bone.001", "Bone.002"):
        assert abs(rig.pose.bones[f"IK-{name}"].ik_stretch - 0.05) < 1e-6
        assert abs(
            rig.pose.bones[f"ORG-{name}"].constraints[
                "Root Copy Scale"
            ].influence
            - 1.0
        ) < 1e-6

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.stretch_ik = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    assert module.apply_ik_stretch(bpy.context, rule, props)
    bpy.context.view_layer.update()
    restored_tail = rig.pose.bones["ORG-Bone.003"].tail.copy()
    assert (restored_tail - baseline_tail).length < 1e-5
    assert (
        rig.pose.bones["ORG-Bone.003"].head
        - rig.pose.bones["ORG-Bone.002"].tail
    ).length < 1e-5
    assert rig[stretch_key] is False

    module.unregister()
    source_path = os.path.join(
        tempfile.gettempdir(),
        "shot_rig_link_safe_stretch.blend",
    )
    try:
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.wm.save_as_mainfile(filepath=source_path, check_existing=False)
        bpy.ops.wm.read_factory_settings(use_empty=True)

        with bpy.data.libraries.load(source_path, link=True) as (
            data_from,
            data_to,
        ):
            assert "RIG-LinkStretch" in data_from.objects
            data_to.objects = ["RIG-LinkStretch"]
        linked_rig = data_to.objects[0]
        bpy.context.scene.collection.objects.link(linked_rig)
        override_rig = linked_rig.override_hierarchy_create(
            bpy.context.scene,
            bpy.context.view_layer,
            do_fully_editable=True,
        )
        assert override_rig.override_library is not None
        assert override_rig.data.library is not None

        # Changing only the overridable custom property must evaluate the
        # linked drivers; no armature Edit Mode operation is involved.
        property_path = f'["{stretch_key}"]'
        bpy.context.scene.frame_set(1)
        override_rig[stretch_key] = False
        override_rig.keyframe_insert(property_path, frame=1)
        bpy.context.scene.frame_set(10)
        override_rig[stretch_key] = True
        override_rig.keyframe_insert(property_path, frame=10)
        override_rig.update_tag()
        bpy.context.view_layer.update()
        for name in ("Bone.001", "Bone.002"):
            assert abs(
                override_rig.pose.bones[f"IK-{name}"].ik_stretch - 0.05
            ) < 1e-6
        assert not override_rig.data.bones["ORG-Bone.002"].use_connect

        bpy.context.scene.frame_set(1)
        bpy.context.view_layer.update()
        assert override_rig[stretch_key] is False
        assert abs(
            override_rig.pose.bones["IK-Bone.002"].ik_stretch
        ) < 1e-6
        bpy.context.scene.frame_set(10)
        bpy.context.view_layer.update()
        assert override_rig[stretch_key] is True
        assert abs(
            override_rig.pose.bones["IK-Bone.002"].ik_stretch - 0.05
        ) < 1e-6
    finally:
        if os.path.exists(source_path):
            os.remove(source_path)

    print("LINKED_STRETCH_SAFETY_OK")


if __name__ == "__main__":
    main()
