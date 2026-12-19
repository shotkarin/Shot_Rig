import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import math

import bpy


ADDON_PATH = (
    Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"
)


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_three_system_visibility_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    return module


def make_chain():
    armature = bpy.data.armatures.new("META-Visibility_Data")
    meta = bpy.data.objects.new("META-Visibility", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for side_index, side in enumerate(("L", "R")):
        parent = None
        base_x = float(side_index) * 2.0
        for index, base_name in enumerate(("Upper", "Lower", "End")):
            bone = armature.edit_bones.new(f"{base_name}.{side}")
            x_head = base_x + (0.2 if index >= 2 else 0.0)
            x_tail = base_x + (0.2 if index >= 1 else 0.0)
            bone.head = (x_head, 0.0, float(index))
            bone.tail = (x_tail, 0.0, float(index + 1))
            bone.parent = parent
            bone.use_connect = parent is not None
            parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def collection_visible(module, rig, name):
    collection = module.find_bone_collection(rig.data, name)
    assert collection is not None, name
    return collection.is_visible


def main():
    module = load_addon()
    meta = make_chain()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    for side in ("L", "R"):
        bone_name = f"Upper.{side}"
        rule = props.bone_rules.add()
        rule.bone_name = bone_name
        rule.bone_uid = module.ensure_unique_bone_uid(
            meta,
            meta.data.bones[bone_name],
        )
        rule.rig_chain_name = f"Arm.{side}"
        rule.enabled = True
        rule.include_children = True
        rule.children_depth = 0
        rule.deform = False
        rule.tweak = False
        rule.fk = True
        rule.ik = True
        rule.spline_ik = True

    errors = module.validate_rules(meta, props.bone_rules)
    assert not errors, errors
    module.save_bone_rules_to_meta(props, meta, force=True)
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Visibility",
        props.bone_rules,
    )
    props.rig_object = rig
    configurations = sorted(
        (
            str(key)[:-len("_blend")],
            str(rig.get(key)),
        )
        for key in rig.keys()
        if str(key).startswith("shot_rig_visibility_")
        and str(key).endswith("_blend")
    )
    assert len(configurations) == 2, configurations
    if not props.bone_rules:
        assert module.load_bone_rules_from_meta(props, meta) == 2
    for key in tuple(rig.keys()):
        if str(key).endswith(("_fk_bones", "_ik_bones", "_spl_bones")):
            del rig[key]
    module.IK_FK_VISIBILITY_CACHE.pop(rig.as_pointer(), None)
    assert module.ensure_runtime_visibility_bone_lists(
        rig,
        meta,
        props.bone_rules,
    )
    assert all(
        rig.get(f"{prefix}_{system_name}_bones", "")
        for prefix, _property_key in configurations
        for system_name in ("fk", "ik", "spl")
    )
    stale_prefix, _stale_property = configurations[0]
    complete_spl_names = str(
        rig.get(f"{stale_prefix}_spl_bones", "")
    ).splitlines()
    assert len(complete_spl_names) >= 2, complete_spl_names
    rig[f"{stale_prefix}_spl_bones"] = complete_spl_names[0]
    assert module.ensure_runtime_visibility_bone_lists(
        rig,
        meta,
        props.bone_rules,
    )
    assert str(rig.get(f"{stale_prefix}_spl_bones", "")).splitlines() == complete_spl_names
    for system_name, bone_prefix in (
        ("fk", module.FK_PREFIX),
        ("ik", module.IK_PREFIX),
        ("spl", module.SPL_PREFIX),
    ):
        configured_names = {
            name
            for prefix, _property_key in configurations
            for name in str(
                rig.get(f"{prefix}_{system_name}_bones", "")
            ).splitlines()
            if name
        }
        visible_collection_names = {
            bone.name
            for collection in rig.data.collections_all
            if collection.name == system_name.upper()
            for bone in collection.bones
            if bone.name.startswith(bone_prefix)
        }
        assert visible_collection_names <= configured_names, (
            system_name,
            visible_collection_names - configured_names,
        )
    for prefix, _property_key in configurations:
        for bone_name in str(
            rig.get(f"{prefix}_spl_bones", "")
        ).splitlines():
            pose_bone = rig.pose.bones[bone_name]
            if pose_bone.custom_shape is not None:
                assert abs(
                    pose_bone.custom_shape_rotation_euler.x
                    - math.pi * 0.5
                ) < 0.000001
    module.switch_to_object_mode(bpy.context)
    module.select_active(bpy.context, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    bpy.ops.object.mode_set(mode="POSE")
    for system in ("fk", "ik", "spl"):
        for prefix, prop in configurations:
            module.set_factor_id_property(rig, prop, {"fk": 0., "ik": .5, "spl": 1.}[system])
            module.update_ik_fk_collection_visibility(rig)
            name = rig[prefix + "_" + system + "_bones"].splitlines()[0]
            rig.pose.bones[name].select = True
            rig.data.bones.active = rig.data.bones[name]
            module.shot_rig_context_sync_timer()
            index = props.generated_ui_active_rule_index
            assert index >= 0 and module.ik_fk_property_key(props.bone_rules[index]) == prop, (name,index)
    rig.data.bones.active = rig.data.bones["Root"]
    rig.pose.bones["Root"].select = True
    module.shot_rig_context_sync_timer()
    assert props.generated_ui_active_rule_index == index
    bpy.ops.object.mode_set(mode="OBJECT")
    expected = {
        0.0: (True, False, False),
        0.25: (True, True, True),
        0.5: (False, True, False),
        0.75: (True, True, True),
        1.0: (False, False, True),
    }
    for value, visibility in expected.items():
        for _prefix, property_key in configurations:
            module.set_factor_id_property(rig, property_key, value)
        module.update_ik_fk_collection_visibility(rig)
        actual = tuple(
            collection_visible(module, rig, name)
            for name in ("FK", "IK", "SPL")
        )
        configured_bone_names = tuple(
            tuple(
                name
                for name in str(
                    next(
                        (
                            rig.get(f"{prefix}_{system_name}_bones", "")
                            for prefix, _property_key in configurations
                        ),
                        "",
                    )
                ).splitlines()
                if name
            )
            for system_name in ("fk", "ik", "spl")
        )
        assert all(configured_bone_names), configured_bone_names
        actual_bones = tuple(
            all(not rig.data.bones[name].hide for name in bone_names)
            for bone_names in configured_bone_names
        )
        print(
            "THREE_SYSTEM_VISIBILITY",
            value,
            actual,
            actual_bones,
        )
        assert actual == visibility, (value, actual, visibility)
        assert actual_bones == visibility, (
            value,
            actual_bones,
            visibility,
            configured_bone_names,
        )

    for _prefix, property_key in configurations:
        module.set_factor_id_property(rig, property_key, 0.5)
    module.update_ik_fk_collection_visibility(rig)
    for collection_name in ("FK", "IK", "SPL"):
        module.set_bone_collection_visible(
            module.find_bone_collection(rig.data, collection_name),
            True,
        )
    for prefix, _property_key in configurations:
        for system_name in ("fk", "ik", "spl"):
            for bone_name in str(
                rig.get(f"{prefix}_{system_name}_bones", "")
            ).splitlines():
                rig.data.bones[bone_name].hide = False
    module.update_ik_fk_collection_visibility(rig)
    assert tuple(
        collection_visible(module, rig, name)
        for name in ("FK", "IK", "SPL")
    ) == (False, True, False)
    for prefix, _property_key in configurations:
        actual_state = tuple(
            all(
                not rig.data.bones[name].hide
                for name in str(
                    rig.get(f"{prefix}_{system_name}_bones", "")
                ).splitlines()
                if name
            )
            for system_name in ("fk", "ik", "spl")
        )
        assert actual_state == (False, True, False), (
            prefix,
            actual_state,
        )

    assert rig.as_pointer() in module.IK_FK_VISIBILITY_CACHE
    module.shot_rig_undo_post(None)
    assert rig.as_pointer() not in module.IK_FK_VISIBILITY_CACHE

    mixed_visibility = (
        (0.0, (True, False, False)),
        (0.5, (False, True, False)),
    )
    for (prefix, property_key), (value, _expected_state) in zip(
        configurations,
        mixed_visibility,
    ):
        module.set_factor_id_property(rig, property_key, value)
    module.update_ik_fk_collection_visibility(rig)
    assert tuple(
        collection_visible(module, rig, name)
        for name in ("FK", "IK", "SPL")
    ) == (True, True, False)
    for (prefix, _property_key), (_value, expected_state) in zip(
        configurations,
        mixed_visibility,
    ):
        actual_state = tuple(
            all(
                not rig.data.bones[name].hide
                for name in str(
                    rig.get(f"{prefix}_{system_name}_bones", "")
                ).splitlines()
                if name
            )
            for system_name in ("fk", "ik", "spl")
        )
        assert actual_state == expected_state, (
            prefix,
            actual_state,
            expected_state,
        )

    module.shot_rig_resume_after_undo()
    module.switch_to_object_mode(bpy.context)
    module.select_active(bpy.context, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    assert bpy.ops.shot_rig.toggle_global_visibility(group="CONTROLS") == {"FINISHED"}
    for _prefix, property_key in configurations:
        module.set_factor_id_property(rig, property_key, 1.0)
    module.update_ik_fk_collection_visibility(rig)
    assert not collection_visible(module, rig, "SPL")
    assert bpy.ops.shot_rig.toggle_global_visibility(group="CONTROLS") == {"FINISHED"}
    assert collection_visible(module, rig, "SPL")
    assert not collection_visible(module, rig, "FK")
    assert not collection_visible(module, rig, "IK")

    # A legacy file can have an incomplete generated binding list. Repair it
    # once on pair activation, even before the next frame change.
    del rig[module.VISIBILITY_LAYOUT_VERSION_KEY]
    del rig[f"{stale_prefix}_spl_bones"]
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    assert rig[module.VISIBILITY_LAYOUT_VERSION_KEY] == module.VISIBILITY_LAYOUT_VERSION
    assert str(rig[f"{stale_prefix}_spl_bones"]).splitlines() == complete_spl_names

    def forbidden(*_args):
        raise AssertionError("Visibility binding lists were rebuilt while changing frames")

    module.ensure_runtime_visibility_bone_lists = forbidden
    assert not module.migrate_runtime_visibility_layout(rig, meta, props.bone_rules)
    timeline = ((1, 0.0), (10, 0.5), (20, 1.0))
    for frame, blend in timeline:
        bpy.context.scene.frame_set(frame)
        for _prefix, key in configurations:
            module.set_factor_id_property(rig, key, blend)
            module.keyframe_rig_system_property(rig, key)
    for frame, blend in (*timeline, *reversed(timeline)):
        bpy.context.scene.frame_set(frame)
        assert tuple(collection_visible(module, rig, name) for name in ("FK", "IK", "SPL")) == expected[blend]

    module.unregister()
    print("THREE_SYSTEM_VISIBILITY_TEST_OK")


if __name__ == "__main__":
    main()
