"""Exercise the same Text Editor command used for development, twice."""

from pathlib import Path
import sys
import tomllib

import bpy

ROOT = Path(__file__).resolve().parents[1]


def main():
    context = bpy.context
    area = next(area for area in context.screen.areas if area.type == "VIEW_3D")
    area.type = "TEXT_EDITOR"
    text = bpy.data.texts.load(str(ROOT / "dev_run.py"))
    area.spaces.active.text = text
    modules = []
    manifest = tomllib.loads((ROOT / "blender_manifest.toml").read_text(encoding="utf-8"))
    version = tuple(map(int, manifest["version"].split(".")))
    for _ in range(2):
        with context.temp_override(area=area):
            assert bpy.ops.text.run_script() == {"FINISHED"}
        package = sys.modules["_shot_rig_dev"]
        assert package.bl_info["version"] == version
        assert Path(package.shapes.resolve_widget_library_path()) == ROOT / "widgets.blend"
        assert hasattr(bpy.types.Scene, "shot_rig_props")
        menu = bpy.types.UI_MT_list_item_context_menu
        assert sum(fn.__name__ == "draw_native_block_context" for fn in menu.draw._draw_funcs) == 1
        assert sum(fn.__name__ == "shot_rig_frame_visibility_update" for fn in bpy.app.handlers.frame_change_post) == 1
        modules.append(package)
    assert modules[0] is not modules[1]
    assert modules[0].generation is not modules[1].generation
    assert not bpy.app.timers.is_registered(modules[0].handlers.shot_rig_name_sync_timer)
    modules[-1].unregister()
    assert not hasattr(bpy.types.Scene, "shot_rig_props")
    print("DEV_TEXT_EDITOR_REGISTER_AND_REAL_RELOAD_OK")


if __name__ == "__main__":
    main()
