<h1><img src="docs/manual/img/shot-karin.png" width="64" height="64" align="absmiddle" alt=""> Shot_Rig</h1>

**Shot_Rig is a procedural, modular auto-rigging and animation toolkit for Blender.**

Use **Bone Blocks** to choose **FK**, **IK**, **Spline IK** or **Tweak** controls for each chain of an existing armature. Shot_Rig generates the rig from those settings. You can then add dynamics, retarget motion and export multiple animations on one skeleton. The FBX export skeleton contains only **DEF** bones.

**Shot_Rig — процедурный модульный авториг и инструментарий для анимации в Blender.**

В **Bone Blocks** выберите для каждой цепочки существующего скелета нужные контроллеры: **FK**, **IK**, **Spline IK** или **Tweak**. Shot_Rig создаст риг по этим настройкам. Затем можно добавить динамику, перенести движение с другого скелета и экспортировать несколько анимаций на одном скелете. В экспортный скелет FBX входят только кости **DEF**.

**0.78.6** · Blender 5.2.0 minimum · Tested with 5.3.1

**[Download latest release](https://github.com/shotkarin/Shot_Rig/releases/latest)** · [English manual](https://shotkarin.github.io/Shot_Rig/) · [Руководство на русском](https://shotkarin.github.io/Shot_Rig/ru/)

In Pose Mode, select a controller to locate its system in **Generated RIG**. Use **Visibility** to show **Tweak** controls and **BB** handles independently, without changing how they bake.

## Dynamic chains

Give a tail follow-through with **FK Dynamics**, or use **Tweak Dynamics** to bend a strand at its joints. Both systems work without **Deform**. A dynamic **Tweak** chain can combine skinned bones and non-deforming connectors. Animate **Influence** to blend the simulation with hand-keyed poses.

Choose which meshes the chain can collide with and which force fields affect it. For example, put wind for hair and wind for clothing in different collections. The field filter is independent of the collision collection. [Set up a dynamic chain](https://shotkarin.github.io/Shot_Rig/dynamics.html)

## What can I do with Shot_Rig?

| Task | Where to start |
| --- | --- |
| Build a control rig from an armature | [Shot_Rig → Bone Blocks](https://shotkarin.github.io/Shot_Rig/blocks.html) |
| Match poses when switching between FK, IK and Spline IK | [Controls and snapping](https://shotkarin.github.io/Shot_Rig/controls.html) |
| Normalize a Mixamo skeleton and transfer an animated armature to RIG | [FBX import](https://shotkarin.github.io/Shot_Rig/export.html) · [Hips to Root](https://shotkarin.github.io/Shot_Rig/parameters.html) |
| Add secondary motion and collisions | [FK and Tweak Dynamics](https://shotkarin.github.io/Shot_Rig/dynamics.html) |
| Transfer motion or bake an existing animation to another control system | [Shot_Retarget](https://shotkarin.github.io/Shot_Rig/retarget.html) |
| Export multiple animations on one skeleton | [FBX workflow](https://shotkarin.github.io/Shot_Rig/clips.html) |

## Start here

1. Install the **extension ZIP** via **Edit → Preferences → Get Extensions → Install from Disk**. The GitHub source ZIP is not an installable extension.
2. Select an armature and open **3D Viewport → Sidebar → Shot_Rig → New**.
3. On META, add Bone Blocks at the start of each chain and choose the control systems. Save a copy before **Generate RIG**. On animated rigs, [rebuilding](https://shotkarin.github.io/Shot_Rig/deform.html) preserves compatible controls and reports missing animation targets.
4. Animate RIG. Use Shot_Retarget for transfers and baking. Choose **File → Export → Shot_Rig (.fbx)** for a baked skeleton, optionally with mesh corrections.

## Community

[Ask a question](https://github.com/shotkarin/Shot_Rig/discussions) · [Report a bug or request a feature](https://github.com/shotkarin/Shot_Rig/issues/new/choose) · [Support](docs/SUPPORT.md) · [Contributing](docs/CONTRIBUTING.md)

Include your Blender and Shot_Rig versions and the Info report when reporting a bug. Do not upload confidential files.

## From source

Disable installed copies and run the external `dev_run.py` from the Blender Text Editor. Do not execute `__init__.py` directly. For packaging, run `blender --command extension build --output-dir dist` from the source directory after creating `dist`.

For the manual, use an isolated Python 3.13 environment: install `requirements-docs.txt`, then run `python -m mkdocs serve`. The website dependencies do not belong in Blender.

Code: [GPL-3.0-or-later](LICENSE). Widget library: [CC0-1.0](LICENSES/CC0-1.0.txt).
