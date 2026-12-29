import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_fk_location_locks_test",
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
    data = bpy.data.armatures.new("META-FKLocks_Data")
    meta = bpy.data.objects.new("META-FKLocks", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")

    root = data.edit_bones.new("RootBone")
    root.head = (0.0, 0.0, 0.0)
    root.tail = (0.0, 0.0, 1.0)

    connected = data.edit_bones.new("Connected")
    connected.head = root.tail
    connected.tail = (0.0, 0.0, 2.0)
    connected.parent = root
    connected.use_connect = True

    loose = data.edit_bones.new("Loose")
    loose.head = (0.25, 0.0, 1.0)
    loose.tail = (0.25, 0.0, 2.0)
    loose.parent = root
    loose.use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def main():
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    module.switch_stored_rig_context(props, meta_obj=meta)

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "RootBone"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["RootBone"],
    )
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    rule.ik = False
    rule.spline_ik = False
    rule.tweak = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-FKLocks",
        props.bone_rules,
    )
    assert tuple(rig.pose.bones["FK-RootBone"].lock_location) == (
        False,
        False,
        False,
    )
    assert not any(rig.pose.bones["FK-Connected"].lock_location)
    assert meta.data.bones["Connected"].use_connect
    assert tuple(rig.pose.bones["FK-Loose"].lock_location) == (
        False,
        False,
        False,
    )

    module.unregister()
    print("FK_LOCATION_LOCKS_OK")


if __name__ == "__main__":
    main()
