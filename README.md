<h1><img src="docs/manual/img/shot-karin.png" width="64" height="64" align="absmiddle" alt=""> Shot_Rig</h1>

Shot_Rig turns an existing Blender armature into an animation rig. Choose **FK**, **IK**, **Spline IK** or **Tweak** controls for each chain, preview dynamic motion as you animate, and use **Shot_Retarget** to transfer or bake a performance. Export multiple clips on a separate FBX skeleton containing only **Root** and **DEF** bones.

**0.70.1** · Blender 5.2.0 minimum · Tested with 5.3.1

**[Download latest release](https://github.com/shotkarin/Shot_Rig/releases/latest)** · [English manual](https://shotkarin.github.io/Shot_Rig/) · [Руководство на русском](https://shotkarin.github.io/Shot_Rig/ru/)

In Pose Mode, select a controller to locate its system in **Generated RIG**. Use **Visibility** to show **Tweak** controls and **BB** handles independently, without changing how they bake.

## Dynamic chains

Give a tail follow-through with **FK Dynamics**, or use **Tweak Dynamics** to make a strand bend along a single subdivided bone, even without **FK**. Both systems run during playback without a preliminary bake. Animate **Influence** to blend the simulation with hand-keyed poses.

Choose which meshes the chain can collide with and which force fields affect it. For example, put wind for hair and wind for clothing in different collections. The field filter is independent of the collision collection. [Set up a dynamic chain](https://shotkarin.github.io/Shot_Rig/dynamics.html)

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
