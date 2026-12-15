import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import tomllib

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def main():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_registration_cycle_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)

    manifest_path = ADDON_PATH.parents[1] / "blender_manifest.toml"
    with manifest_path.open("rb") as manifest_file:
        manifest_version = tomllib.load(manifest_file)["version"]
    assert module.bl_info["version"] == tuple(
        int(part) for part in manifest_version.split(".")
    ), (module.bl_info["version"], manifest_version)

    timers = (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
        module.ensure_sidebar_hotkey_listeners,
    )
    handlers = (
        (bpy.app.handlers.depsgraph_update_post, module.sync_shot_rig_bone_names),
        (bpy.app.handlers.frame_change_post, module.shot_rig_frame_visibility_update),
        (bpy.app.handlers.load_post, module.restore_bone_name_subscriptions),
        (bpy.app.handlers.undo_pre, module.shot_rig_undo_pre),
        (bpy.app.handlers.undo_post, module.shot_rig_undo_post),
        (bpy.app.handlers.redo_pre, module.shot_rig_undo_pre),
        (bpy.app.handlers.redo_post, module.shot_rig_undo_post),
    )

    for _cycle in range(3):
        module.register()
        assert hasattr(bpy.types.Scene, "shot_rig_props")
        assert hasattr(bpy.types.Object, "shot_rig_retarget_rules")
        assert hasattr(bpy.types.Object, "shot_rig_orientation_rules")
        assert hasattr(bpy.types.Object, "shot_rig_mapping_collections")
        for collection, callback in handlers:
            assert list(collection).count(callback) == 1
        for timer in timers:
            if timer == module.ensure_sidebar_hotkey_listeners and bpy.app.background:
                continue
            assert bpy.app.timers.is_registered(timer)

        module.unregister()
        assert not hasattr(bpy.types.Scene, "shot_rig_props")
        assert not hasattr(bpy.types.Object, "shot_rig_retarget_rules")
        assert not hasattr(bpy.types.Object, "shot_rig_orientation_rules")
        assert not hasattr(bpy.types.Object, "shot_rig_mapping_collections")
        for collection, callback in handlers:
            assert callback not in collection
        for timer in timers:
            assert not bpy.app.timers.is_registered(timer)
        assert not bpy.app.timers.is_registered(module.shot_rig_resume_after_undo)

    print("REGISTRATION_CYCLE_TEST_OK")


if __name__ == "__main__":
    main()
