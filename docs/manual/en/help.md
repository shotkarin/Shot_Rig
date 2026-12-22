# Troubleshooting

| Symptom | Check first |
| --- | --- |
| Pair controls paused | Select one **META**/**RIG** pair only. |
| A control is missing | Check the active system, visibility, **Relations** and protected Bone Collections. |
| Snap is approximate | Check transform locks and constraints. Only unlock channels you intend to change. |
| No change after **Regenerate** | Check **Keep RIG Overrides**. For structural changes use **Generate**. |
| No **Root** on **EXPORT** | This is expected. Its motion is baked into the top-level **DEF** bones. |
| Missing **META** | Use Restore **META** if a recovery copy is available. If **RIG** is missing, generate it again from **META**. |

## Why didn't a command work?

- **Ctrl+V** does not create an ordinary block on an arbitrary unassigned bone. Copy a block, select the bone on **META** and press **Ctrl+B** over the panel.
- If **Simple Control** is disabled, turn off **FK**, **IK** and **Spline IK**. To see **Tweak Dynamics**, enable **Tweak**. **Deform** is optional for dynamics.
- Split branches into separate blocks for **IK** and **FK Dynamics**. For **IK**, also check the bend in the rest pose.

[Shortcuts for both tabs](shortcuts.md) · [When settings appear](parameters.md)

## Get help

Copy **Info** before clearing it. Include the versions, operating system, active mode, steps and expected result in a GitHub issue. Remove private data. For questions use Discussions or the question form. Enable Blender interface translation and choose Russian to translate the add-on; this site's language is independent.
