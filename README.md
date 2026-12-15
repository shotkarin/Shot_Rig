<h1><img src="docs/manual/img/shot-karin.png" width="64" height="64" align="absmiddle" alt=""> Shot_Rig</h1>

Build animator controls on an existing Blender armature. Use FK, IK, splines and local deformation controls on the same character, then export a separate skeleton containing Root and DEF bones.

**0.67.3** · Blender 5.2.0 minimum · Tested with 5.3.1

**[Download Shot_Rig 0.67.3](https://github.com/shotkarin/Shot_Rig/releases/download/v0.67.3/shot_rig-0.67.3.zip)** · [English manual](https://shotkarin.github.io/Shot_Rig/) · [Руководство на русском](https://shotkarin.github.io/Shot_Rig/ru/)

## What can I do with Shot_Rig?

| Task | Where to start |
| --- | --- |
| Build a control rig from an armature | [Shot_Rig → Bone Blocks](https://shotkarin.github.io/Shot_Rig/blocks.html) |
| Match a pose when switching between FK and IK | [Controls and snapping](https://shotkarin.github.io/Shot_Rig/controls.html) |
| Add secondary motion and collisions | [FK and Tweak Dynamics](https://shotkarin.github.io/Shot_Rig/dynamics.html) |
| Transfer motion or bake an existing animation to another control system | [Shot_Retarget](https://shotkarin.github.io/Shot_Rig/retarget.html) |
| Export multiple clips on one skeleton | [FBX workflow](https://shotkarin.github.io/Shot_Rig/clips.html) |

## Start here

1. Install the **extension ZIP** via **Edit → Preferences → Get Extensions → Install from Disk**. The GitHub source ZIP is not an installable extension.
2. Select an armature and open **3D Viewport → Sidebar → Shot_Rig → New**.
3. On META, add Bone Blocks at the start of each chain and choose the control systems. Save a copy before **Generate RIG**, which resets the manual pose.
4. Animate RIG. Use Shot_Retarget for transfers and baking. Choose **File → Export → Shot_Rig (.fbx)** for a baked skeleton, optionally with mesh corrections.

## Community

[Ask a question](https://github.com/shotkarin/Shot_Rig/discussions) · [Report a bug or request a feature](https://github.com/shotkarin/Shot_Rig/issues/new/choose) · [Support](docs/SUPPORT.md) · [Contributing](docs/CONTRIBUTING.md)

Include your Blender and Shot_Rig versions and the Info report when reporting a bug. Do not upload confidential files.

## From source

Disable installed copies and run the external `dev_run.py` from the Blender Text Editor. Do not execute `__init__.py` directly. For packaging, run `blender --command extension build --output-dir dist` from the source directory after creating `dist`.

For the manual, use an isolated Python 3.13 environment: install `requirements-docs.txt`, then run `python -m mkdocs serve`. The website dependencies do not belong in Blender.

Code: [GPL-3.0-or-later](LICENSE). Widget library: [CC0-1.0](LICENSES/CC0-1.0.txt).
