import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_multi_pair_context_performance_test",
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


def make_armature(name, bone_count=1):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for index in range(bone_count):
        bone = data.edit_bones.new(f"Bone.{index:03d}")
        bone.head = (0.0, 0.0, float(index))
        bone.tail = (0.0, 0.0, float(index + 1))
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props

    meta_a = make_armature("META-A", bone_count=40)
    rig_a = make_armature("RIG-A")
    meta_b = make_armature("META-B")
    rig_b = make_armature("RIG-B")
    module.ensure_rig_pair_identity(meta_a, rig_a)
    module.ensure_rig_pair_identity(meta_b, rig_b)
    module.switch_stored_rig_context(props, meta_a, rig_a)

    for bone in meta_a.data.bones:
        rule = props.bone_rules.add()
        rule.bone_name = bone.name
        rule.bone_uid = module.ensure_unique_bone_uid(meta_a, bone)
    props.bone_rules[0].block_label = "Pair A"
    props.bone_rules[0].custom_properties_ui_available = True
    meta_a.pose.bones["Bone.000"]["A Visibility"] = True
    rig_a.pose.bones["Bone.000"]["A Visibility"] = True
    module.set_id_property(
        rig_a,
        module.RIG_META_CUSTOM_PROPERTY_MAP_KEY,
        module.json.dumps(
            {
                "Bone.000": {
                    "bone": "Bone.000",
                    "keys": ["A Visibility"],
                }
            }
        ),
    )

    # A save used to validate the META UID once per rule, with every
    # validation scanning bpy.data.objects. It must now validate once and
    # reuse that result for the remaining rules.
    module.META_UID_VALIDATION_CACHE.clear()
    original_duplicate_lookup = module.duplicated_meta_uid_owner
    duplicate_lookup_count = 0

    def counted_duplicate_lookup(meta_obj, meta_uid):
        nonlocal duplicate_lookup_count
        duplicate_lookup_count += 1
        return original_duplicate_lookup(meta_obj, meta_uid)

    module.duplicated_meta_uid_owner = counted_duplicate_lookup
    module.save_bone_rules_to_meta(props, meta_a, force=True)
    module.duplicated_meta_uid_owner = original_duplicate_lookup
    assert duplicate_lookup_count == 1, duplicate_lookup_count

    # Store a different working set for the second pair. The Scene collection
    # intentionally holds only one pair at a time, but selecting either META in
    # Object Mode must materialize that pair's own blocks.
    module.switch_stored_rig_context(props, meta_b, rig_b)
    rule_b = props.bone_rules.add()
    rule_b.bone_name = meta_b.data.bones[0].name
    rule_b.bone_uid = module.ensure_unique_bone_uid(
        meta_b,
        meta_b.data.bones[0],
    )
    rule_b.block_label = "Pair B"
    rule_b.custom_properties_ui_available = True
    meta_b.pose.bones["Bone.000"]["B Visibility"] = True
    rig_b.pose.bones["Bone.000"]["B Visibility"] = True
    module.set_id_property(
        rig_b,
        module.RIG_META_CUSTOM_PROPERTY_MAP_KEY,
        module.json.dumps(
            {
                "Bone.000": {
                    "bone": "Bone.000",
                    "keys": ["B Visibility"],
                }
            }
        ),
    )
    module.ensure_widget_collection(bpy.context.scene)
    rule_b.shape_collection = module.WGT_COLLECTION_NAME
    module.save_bone_rules_to_meta(props, meta_b, force=True)
    module.switch_stored_rig_context(props, meta_a, rig_a)

    bpy.ops.object.select_all(action="DESELECT")
    rig_a.select_set(True)
    rig_b.select_set(True)
    bpy.context.view_layer.objects.active = rig_b
    assert module.has_ambiguous_shot_rig_selection(bpy.context)
    assert len(module.selected_shot_rig_pair_keys(bpy.context)) == 2

    # The selection sync timer must not silently replace the loaded pair with
    # whichever object Blender happens to make active in a multi-pair edit.
    module.shot_rig_context_sync_timer()
    assert props.meta_object == meta_a
    assert props.rig_object == rig_a

    bpy.ops.object.select_all(action="DESELECT")
    meta_a.select_set(True)
    rig_a.select_set(True)
    bpy.context.view_layer.objects.active = rig_a
    assert not module.has_ambiguous_shot_rig_selection(bpy.context)

    widget_sync_count = 0
    original_widget_sync = module.sync_widget_library

    def counted_widget_sync(collection):
        nonlocal widget_sync_count
        widget_sync_count += 1
        return original_widget_sync(collection)

    module.sync_widget_library = counted_widget_sync
    bpy.ops.object.select_all(action="DESELECT")
    meta_b.select_set(True)
    bpy.context.view_layer.objects.active = meta_b
    module.shot_rig_context_sync_timer()

    assert props.meta_object == meta_b
    assert props.rig_object == rig_b
    assert module.bone_rules_loaded_for_meta(props, meta_b)
    assert len(props.bone_rules) == 1
    assert props.bone_rules[0].block_label == "Pair B"
    assert widget_sync_count == 0, widget_sync_count

    bpy.ops.object.select_all(action="DESELECT")
    meta_a.select_set(True)
    bpy.context.view_layer.objects.active = meta_a
    module.shot_rig_context_sync_timer()
    assert module.bone_rules_loaded_for_meta(props, meta_a)
    assert len(props.bone_rules) == 40
    assert widget_sync_count == 0, widget_sync_count

    # Selecting either generated RIG in Object Mode must load that pair's
    # rules too. Otherwise the panel resolves custom properties through the
    # META that happened to be used last.
    bpy.ops.object.select_all(action="DESELECT")
    rig_b.select_set(True)
    bpy.context.view_layer.objects.active = rig_b
    module.shot_rig_context_sync_timer()
    assert props.meta_object == meta_b
    assert props.rig_object == rig_b
    assert module.bone_rules_loaded_for_meta(props, meta_b)
    assert props.bone_rules[0].block_label == "Pair B"
    property_bone, property_keys = module.custom_property_pose_bone_for_rule(
        rig_b,
        meta_b,
        props.bone_rules[0],
    )
    assert property_bone == rig_b.pose.bones["Bone.000"]
    assert property_keys == ["B Visibility"]

    bpy.ops.object.select_all(action="DESELECT")
    rig_a.select_set(True)
    bpy.context.view_layer.objects.active = rig_a
    module.shot_rig_context_sync_timer()
    assert props.meta_object == meta_a
    assert props.rig_object == rig_a
    assert module.bone_rules_loaded_for_meta(props, meta_a)
    assert props.bone_rules[0].block_label == "Pair A"
    property_bone, property_keys = module.custom_property_pose_bone_for_rule(
        rig_a,
        meta_a,
        props.bone_rules[0],
    )
    assert property_bone == rig_a.pose.bones["Bone.000"]
    assert property_keys == ["A Visibility"]
    module.sync_widget_library = original_widget_sync

    module.unregister()
    print("MULTI_PAIR_CONTEXT_PERFORMANCE_OK")


if __name__ == "__main__":
    main()
