"""Load and register the final ZIP's actual entry point in factory Blender."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import tomllib
import zipfile

import bpy
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_extension import archive_path


def main():
    root = Path(__file__).resolve().parents[1]
    manifest = tomllib.loads((root / "blender_manifest.toml").read_text(encoding="utf-8"))
    version = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else manifest["version"]
    archive_file = archive_path(root, version)
    module_name = "bl_ext.shot_rig_audit.shot_rig"
    with tempfile.TemporaryDirectory(prefix="shot_rig_package_audit_") as temporary:
        destination = Path(temporary) / "shot_rig"
        with zipfile.ZipFile(archive_file) as archive:
            assert archive.testzip() is None
            for name in archive.namelist():
                assert (destination / name).resolve().is_relative_to(destination.resolve())
            archive.extractall(destination)
        spec = importlib.util.spec_from_file_location(
            module_name, destination / "__init__.py",
            submodule_search_locations=[str(destination)],
        )
        addon = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = addon
        spec.loader.exec_module(addon)
        addon.register()
        assert bpy.types.Scene.bl_rna.properties.get("shot_rig_props") is not None
        assert bpy.context.scene.shot_rig_props is not None
        implementation = getattr(addon, "shotrig", None) or addon.shot_rig_addon
        if tuple(map(int, version.split("."))) >= (0, 54, 1):
            catalog = json.loads((destination / "shotrig" / "locales" / "ru_RU.json").read_text(encoding="utf-8"))
            view = bpy.context.preferences.view
            view.language = "ru_RU"
            view.use_translate_interface = True
            assert implementation.localization.interface("Generate RIG") == catalog["ui"]["Generate RIG"]
        widgets = getattr(implementation, "shapes", implementation)
        assert implementation.bl_info["version"] == tuple(int(part) for part in version.split("."))
        assert Path(widgets.resolve_widget_library_path()) == destination / "widgets.blend"
        widgets.ensure_widget_collection(bpy.context.scene)
        assert bpy.data.objects.get("WGT-LineMaster") is not None
        addon.unregister()
        assert not hasattr(bpy.types.Scene, "shot_rig_props")
        for name in tuple(sys.modules):
            if name == module_name or name.startswith(module_name + "."):
                del sys.modules[name]
    print("FINAL_ZIP_ENTRY_POINT_REGISTRATION_AND_WIDGETS_OK")


if __name__ == "__main__":
    main()
