# Contributing to Shot_Rig

Thank you for helping improve Shot_Rig.

## Bug Reports

Please use the bug-report issue template and include:

- Blender version;
- Shot_Rig version;
- operating system;
- exact steps that reproduce the problem;
- expected and actual result;
- complete traceback or relevant **Info** panel output;
- a minimal `.blend` file when it can be shared safely.

One issue should describe one reproducible problem. Remove private assets and
production data before uploading files.

## Feature Requests

Describe the animation or rigging workflow that is difficult today, not only
  the desired button or parameter. Explain which existing systems are involved,
  for example FK, IK, Spline IK, Tweak, Stretch, Parent Switch, Visibility,
  Orientation Blocks, Retarget Blocks, snapping or baking.

For a generation regression, distinguish a full **Generate RIG** from an
in-place **Regenerate RIG**. For IK Rotation, include the chain, target,
keyframe numbers and interpolation mode.

## Code Contributions

Discuss substantial changes in an issue before preparing a patch. Contributions
must be compatible with GPL-3.0-or-later. Do not submit code copied from
projects whose license or authorship is unclear.

Bug fixes and UI refinements increment the patch number (`0.54.17` → `0.54.18`).
New user-facing settings and substantial features increment the minor version
and reset the patch (`0.54.x` → `0.55.0`). Keep Python, the extension manifest,
and the release documentation in sync. The owner decides when to release `1.0`.

Open the external `dev_run.py` in Blender's Text Editor and click **Run Script**.
Save changes in `shotrig/` before running it again. Disable any installed
Shot_Rig first. The launcher unregisters only its own development instance.

The installed entry point is `__init__.py`; `shotrig/registry.py` owns Blender
class registration. Major areas:

- `rig_model.py`, `mechanics.py`, `generation.py`, `operators.py`: build inputs,
  rig mechanisms, full/fast generation, and operator orchestration.
- `weights.py`, `constraints.py`, `animation.py`, `drivers.py`: skin binding,
  constraints (including Action Constraint), Actions, and driver remapping.
- `storage.py`, `pairing.py`, `handlers.py`, `visibility.py`: persisted rules,
  object pairing, event handling, and FK/IK/SPL visibility.
- `blocks.py`, `generated_ui.py`, `panels.py`, `shortcuts.py`: editor lists,
  generated controls, sidebar layout, and hotkeys.
- `retarget.py`, `orientation.py`, `retarget_ui.py`: mappings, alignment, and
  Shot_Retarget UI. `common.py` holds shared constants, caches, and guards.
- `snap_mapping.py`, `posing.py`, `system_bake.py`: IK Target Setup, snapping
  and control baking.
- `dynamics.py`, `tweak_dynamics.py`, `collisions.py`, `force_fields.py`:
  secondary motion, contacts and field response.
- `export_rig.py`, `export_slots.py`, `export_fbx.py`: EXPORT Preview, animation
  selection and FBX. See `export_skin.py`, `export_corrections.py` and
  `export_modifiers.py` for mesh handling.

Cross-module references are qualified so mutable state is never copied by
`from ... import`. Some runtime dependencies are imported after definitions
because Blender callbacks cross subsystem boundaries. Keep individual modules
free of registration side effects; changes affecting saving, generation,
retargeting or undo must be checked in native Blender.

From the source folder, run `python tests/run_validation.py --blender <path-to-blender>`.
For fast refresh and mixed chains, include `test_regenerate_transform_locks.py`,
`test_tweak_non_deform.py` and `test_tweak_connector_joint.py`. Check lock changes
with **Keep RIG Overrides** both on and off, and compare live and baked motion.
For documentation changes, install `requirements-docs.txt`, then run
`python -m mkdocs build --strict` and `python tests/check_manual.py`.
Keep corresponding pages in `docs/manual/ru` and `docs/manual/en` in sync.
For a requested release, build the installable extension with
`python tests/package_extension.py` and check it with
`blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/verify_package_install.py`.
