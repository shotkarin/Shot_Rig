# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Open this external file in Blender's Text Editor, then press Run Script."""

from importlib import invalidate_caches
from importlib.machinery import PathFinder, SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

import bpy

DEV_PACKAGE = "_shot_rig_dev"


class FreshSourceLoader(SourceFileLoader):
    def get_code(self, fullname):
        path = self.get_filename(fullname)
        return self.source_to_code(self.get_data(path), path)


class DevSourceFinder:
    @staticmethod
    def find_spec(fullname, path=None, target=None):
        if fullname.startswith(DEV_PACKAGE + "."):
            spec = PathFinder.find_spec(fullname, path, target)
            if spec and isinstance(spec.loader, SourceFileLoader):
                spec.loader = FreshSourceLoader(fullname, spec.origin)
            return spec
        return None


def source_directory():
    text = getattr(bpy.context.space_data, "text", None)
    candidates = []
    if text and text.filepath:
        candidates.append(Path(bpy.path.abspath(text.filepath)))
    if globals().get("__file__"):
        candidates.append(Path(__file__))
    for candidate in candidates:
        parent = candidate.resolve().parent
        # A development run loads the Python source, not the extension
        # manifest (which a synchronizer can rename on a conflict).
        if (parent / "shotrig" / "__init__.py").is_file() and (parent / "shotrig" / "registry.py").is_file():
            return parent
    raise RuntimeError("Open the external dev_run.py from the Shot_Rig source folder (Text → Open).")


def clear_dev_modules():
    for name in tuple(sys.modules):
        if name == DEV_PACKAGE or name.startswith(DEV_PACKAGE + "."):
            del sys.modules[name]


def run():
    folder = source_directory() / "shotrig"
    previous = sys.modules.get(DEV_PACKAGE)
    if previous is not None:
        if previous.common.GENERATION_PROGRESS.get("running"):
            raise RuntimeError("Wait for Generate or Regenerate before reloading Shot_Rig.")
        previous.unregister()
        clear_dev_modules()
    if hasattr(bpy.types.Scene, "shot_rig_props"):
        raise RuntimeError("Disable the installed or manually loaded Shot_Rig before running dev_run.py.")
    entry = folder / "__init__.py"
    spec = spec_from_file_location(
        DEV_PACKAGE, entry,
        loader=FreshSourceLoader(DEV_PACKAGE, str(entry)),
        submodule_search_locations=[str(folder)],
    )
    assert spec and spec.loader
    finder = DevSourceFinder()
    invalidate_caches()
    sys.meta_path.insert(0, finder)
    package = module_from_spec(spec)
    sys.modules[DEV_PACKAGE] = package
    try:
        spec.loader.exec_module(package)
        package.register()
    except Exception:
        if hasattr(bpy.types.Scene, "shot_rig_props") and hasattr(package, "unregister"):
            try:
                package.unregister()
            except Exception:
                # Keep the original registration error for diagnosis.
                pass
        clear_dev_modules()
        raise
    finally:
        sys.meta_path.remove(finder)
    print(f"Shot_Rig {'.'.join(map(str, package.bl_info['version']))}: development source loaded")


if __name__ == "__main__":
    run()
