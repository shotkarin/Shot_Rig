import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_collection_visibility_test",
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


def main():
    module = load_addon()
    data = bpy.data.armatures.new("META-Visibility_Data")
    meta = bpy.data.objects.new("META-Visibility", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = data.edit_bones.new("Body")
    bone.head = (0.0, 0.0, 0.0)
    bone.tail = (0.0, 1.0, 0.0)
    hand_bone = data.edit_bones.new("Hand")
    hand_bone.head = (1.0, 0.0, 0.0)
    hand_bone.tail = (1.0, 1.0, 0.0)
    bpy.ops.object.mode_set(mode="OBJECT")

    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Body"
    rule.bone_uid = module.ensure_unique_bone_uid(meta, data.bones["Body"])
    rule.enabled = True
    rule.collection_group = "Body"
    rule.deform = True
    rule.fk = True
    rule.tweak = True
    rule.bbone_segments = 4
    rule.bb_handles = True
    hand_rule = props.bone_rules.add()
    hand_rule.bone_name = "Hand"
    hand_rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        data.bones["Hand"],
    )
    hand_rule.enabled = True
    hand_rule.collection_group = "Body"
    hand_rule.subcollection_group = "Hand"
    hand_rule.deform = True
    hand_rule.fk = True
    hand_rule.tweak = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Visibility",
        props.bone_rules,
    )
    assert module.find_bone_collection(rig.data, "Root") is not None
    assert module.find_bone_collection(rig.data, "ROOT") is None
    body_collection = module.find_bone_collection(rig.data, "Body")

    # Empty Subcollection retains the legacy Collection-based naming, while a
    # populated Subcollection creates an isolated system branch under the same
    # parent Collection.
    assert rule.subcollection_group == ""
    legacy_fk = module.find_bone_collection(rig.data, "FK-Body")
    hand_group = module.find_bone_collection(rig.data, "Hand")
    hand_fk = module.find_bone_collection(rig.data, "FK-Hand")
    hand_def = module.find_bone_collection(rig.data, "DEF-Hand")
    assert legacy_fk is not None
    assert hand_group is not None
    assert hand_fk is not None
    assert hand_def is not None
    assert legacy_fk.parent == body_collection
    assert hand_group.parent == body_collection
    assert hand_fk.parent == hand_group
    assert hand_def.parent == hand_group
    hand_group.parent = None
    assert hand_group.parent is None
    module.ensure_bone_collection(
        rig.data,
        "Hand",
        "Body",
        cache={"Hand": hand_group, "Body": body_collection},
    )
    assert hand_group.parent == body_collection

    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    module.switch_to_object_mode(bpy.context)
    module.select_active(bpy.context, rig)
    groups = module.rig_visibility_collections(rig.data)
    assert set(groups) == {"DEF", "TWEAK", "BB", "HIDDEN", "CONTROLS"}
    assert all(body_collection not in group for group in groups.values())
    assert all(collection.is_visible for collection in groups["DEF"])
    assert not any(collection.is_visible for collection in groups["HIDDEN"])

    def toggle(kind):
        assert bpy.ops.shot_rig.toggle_global_visibility(group=kind) == {"FINISHED"}

    for mode in ("OBJECT", "EDIT", "POSE"):
        bpy.ops.object.mode_set(mode=mode)
        toggle("DEF")
        assert not any(collection.is_visible for collection in groups["DEF"])
        assert hand_fk.is_visible and body_collection.is_visible
        toggle("DEF")
        assert all(collection.is_visible for collection in groups["DEF"])

    tweak = rig.data.collections_all["TWEAK-Body"]
    bb = rig.data.collections_all["BB-Body"]
    assert tweak in groups["TWEAK"] and bb in groups["BB"]
    # A pre-0.53.9 rig can have mixed settings. Preserve them until the first click.
    prefix = module.BONE_TYPE_VISIBILITY_KEY
    rig[prefix + "TWEAK_BB"] = False
    module.initialize_rig_collection_visibility(rig)
    assert not tweak.is_visible and not bb.is_visible
    toggle("BB")
    module.initialize_rig_collection_visibility(rig)
    assert not tweak.is_visible and bb.is_visible
    del rig[prefix + "TWEAK_BB"]
    rig[prefix + "TWEAK"] = True
    rig[prefix + "BB"] = False
    module.initialize_rig_collection_visibility(rig)
    assert tweak.is_visible and not bb.is_visible
    toggle("BB")
    assert bb.is_visible and tweak.is_visible
    toggle("TWEAK")
    assert bb.is_visible and not tweak.is_visible
    toggle("BB")
    assert not any(collection.is_visible for collection in groups["TWEAK"] + groups["BB"])
    assert all(collection.is_visible for collection in groups["DEF"]) and hand_fk.is_visible
    toggle("HIDDEN")
    assert all(collection.is_visible for collection in groups["HIDDEN"])
    assert body_collection.is_visible

    assert bpy.ops.shot_rig.toggle_local_collection(collection_name="Body", visible=False) == {"FINISHED"}
    assert not body_collection.is_visible and hand_def.is_visible
    toggle("DEF")
    toggle("DEF")
    assert not body_collection.is_visible and hand_def.is_visible

    # Toggle overrides survive a full rebuild on the same armature.
    bpy.ops.object.mode_set(mode="OBJECT")
    rig = module.build_rig_from_meta(bpy.context, meta, rig.name, props.bone_rules, existing_rig=rig)
    groups = module.rig_visibility_collections(rig.data)
    assert not any(collection.is_visible for collection in groups["TWEAK"] + groups["BB"])
    assert all(collection.is_visible for collection in groups["HIDDEN"])

    root_collection = rig.data.collections_all["Root"]
    root_collection.is_visible = False
    old_root_key = module.BONE_TYPE_VISIBILITY_KEY + "ROOT"
    rig[old_root_key] = False
    module.migrate_rig_visibility_groups(rig)
    assert old_root_key not in rig and root_collection.is_visible

    bpy.ops.object.mode_set(mode="OBJECT")
    rig_name = rig.name
    bpy.context.preferences.edit.use_global_undo = True
    bpy.ops.ed.undo_push(message="Before showing BB")
    toggle("BB")
    bpy.ops.ed.undo_push(message="After showing BB")
    assert bpy.ops.ed.undo() == {"FINISHED"}
    module.shot_rig_resume_after_undo()
    assert not bpy.data.objects[rig_name].data.collections_all["BB-Body"].is_visible
    assert not bpy.data.objects[rig_name].data.collections_all["TWEAK-Body"].is_visible
    assert bpy.ops.ed.redo() == {"FINISHED"}
    module.shot_rig_resume_after_undo()
    assert bpy.data.objects[rig_name].data.collections_all["BB-Body"].is_visible
    assert not bpy.data.objects[rig_name].data.collections_all["TWEAK-Body"].is_visible

    module.unregister()
    print("COLLECTION_VISIBILITY_TEST_OK")


if __name__ == "__main__":
    main()
