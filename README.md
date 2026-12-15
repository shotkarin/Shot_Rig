<h1><img src="docs/manual/img/shot-karin.png" width="64" height="64" align="absmiddle" alt=""> Shot_Rig</h1>

Build animator controls on an existing Blender armature. Use FK, IK, splines and local deformation controls on the same character, then export a separate skeleton containing Root and DEF bones.

**0.67.3** · Blender 5.2.0 minimum · Tested with 5.3.1

[English manual](docs/manual/en/index.md) · [Руководство на русском](docs/manual/ru/index.md) · [Support](docs/SUPPORT.md) · [Contributing](docs/CONTRIBUTING.md)

## Start here

1. Install the **extension ZIP** via **Edit → Preferences → Get Extensions → Install from Disk**. The GitHub source ZIP is not an installable extension.
2. Select an armature and open **3D Viewport → Sidebar → Shot_Rig → New**.
3. On META, add Bone Blocks at the start of each chain and choose the control systems. Save a copy before **Generate RIG**, which resets the manual pose.
4. Animate RIG. Use Shot_Retarget for transfers and baking. Choose **File → Export → Shot_Rig (.fbx)** for a baked skeleton, optionally with mesh corrections.

For usage questions open a discussion or use the question form. For a reproducible bug, open an issue with the versions and the Info report. Do not upload confidential files.

## From source

Disable installed copies and run the external `dev_run.py` from the Blender Text Editor. Do not execute `__init__.py` directly. For packaging, run `blender --command extension build --output-dir dist` from the source directory after creating `dist`.

For the manual, use an isolated Python 3.13 environment: install `requirements-docs.txt`, then run `python -m mkdocs serve`. The website dependencies do not belong in Blender.

Code: [GPL-3.0-or-later](LICENSE). Widget library: [CC0-1.0](LICENSES/CC0-1.0.txt).
