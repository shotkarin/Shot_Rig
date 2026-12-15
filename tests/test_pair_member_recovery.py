import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_pair_member_recovery_test",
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


def new_armature(name, bone_name):
    data = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = data.edit_bones.new(bone_name)
    bone.head = (0.0, 0.0, 0.0)
    bone.tail = (0.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="POSE")
    return obj


def activate(obj, mode="OBJECT"):
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    if mode != "OBJECT":
        bpy.ops.object.mode_set(mode=mode)


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props
    meta = new_armature("META-Recovery", "Control")
    meta.pose.bones["Control"]["User Setting"] = 0.75
    self_constraint = meta.pose.bones["Control"].constraints.new("COPY_LOCATION")
    self_constraint.name = "Self Target"
    self_constraint.target = meta
    self_constraint.subtarget = "Control"
    activate(meta)

    rig = new_armature("RIG-Recovery", "FK-Control")
    activate(meta)
    module.ensure_meta_uid(meta)
    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    rule = props.bone_rules.add()
    module.mark_rule_owner(rule, meta)
    rule.bone_name = "Control"
    rule.bone_uid = module.ensure_unique_bone_uid(meta, meta.data.bones["Control"])
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    module.save_bone_rules_to_meta(props, meta, force=True)
    module.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    backup = module.store_meta_recovery_backup(meta, rig)
    assert backup is not None
    assert not backup.users_collection
    assert backup.get(module.META_UID_KEY) == meta.get(module.META_UID_KEY), (
        backup.get(module.META_UID_KEY),
        meta.get(module.META_UID_KEY),
    )
    assert module.bone_rule_payload_count(
        backup.get(module.RULE_STORAGE_KEY, "")
    ) == 1

    # Deleting RIG from the scene can leave its datablock alive. Generate must
    # relink and rebuild that exact object instead of trying to select an
    # orphan that is outside the View Layer.
    activate(meta, "EDIT")
    bpy.ops.object.mode_set(mode="OBJECT")
    for collection in tuple(rig.users_collection):
        collection.objects.unlink(rig)
    assert not module.object_is_scene_linked(rig, bpy.context.scene)
    assert not module.pair_is_ready(props)
    assert module.report_missing_pair_member(bpy.context, props, meta)
    assert "Generate RIG" in props.status_message
    activate(meta, "EDIT")
    assert "FINISHED" in bpy.ops.shot_rig.generate()
    assert props.rig_object == rig
    assert module.object_is_scene_linked(rig, bpy.context.scene)
    assert module.object_is_in_view_layer(bpy.context, rig)

    activate(rig, "POSE")
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.data.objects.remove(meta, do_unlink=True)
    activate(rig, "POSE")
    module.ensure_runtime_rules_loaded_for_active_rig(bpy.context, props)
    assert props.meta_object is None
    assert module.SHOTRIG_OT_restore_meta.poll(bpy.context)
    assert "FINISHED" in bpy.ops.shot_rig.restore_meta()

    restored = props.meta_object
    assert restored is not None
    assert restored.data.bones.get("Control") is not None
    assert abs(restored.pose.bones["Control"]["User Setting"] - 0.75) < 1e-6
    restored_constraint = restored.pose.bones["Control"].constraints["Self Target"]
    assert restored_constraint.target == restored
    assert len(props.bone_rules) == 1, (
        len(props.bone_rules),
        restored.get(module.RULE_STORAGE_KEY, ""),
        restored.get(module.RULE_STORAGE_BACKUP_KEY, ""),
        module.runtime_rule_payload_from_rig(rig),
    )
    assert props.bone_rules[0].bone_name == "Control"
    assert module.rig_pair_for_object(restored, repair=False) == (restored, rig)

    activate(restored)
    bpy.data.objects.remove(rig, do_unlink=True)
    assert props.rig_object is None
    assert module.report_missing_pair_member(bpy.context, props, restored)
    assert props.status_severity == "WARNING"
    assert "Generate RIG" in props.status_message

    module.unregister()
    print("PAIR_MEMBER_RECOVERY_OK")


if __name__ == "__main__":
    main()
