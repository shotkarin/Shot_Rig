# Shot_Rig Support

For usage questions, use **Discussions → Q&A** if enabled, or the
**Usage question** issue form. Use **Issues** for bugs and feature requests.

Before opening an issue:

1. Report the exact Blender version and operating system. The extension
   manifest requires Blender 5.2.0 or later.
2. Confirm the installed Shot_Rig version. For generation or visibility issues,
   say whether you used **Generate RIG** or **Regenerate RIG**. For IK visibility,
   include the affected chain's FK/IK state, **IK Target Setup**, **Relations**
   and the relevant visibility toggles.
3. Try the same operation in a new file when possible.
4. Remove private production data from screenshots and `.blend` examples.
5. For a right-click menu issue, name the list and the row under the pointer.
   If the menu appears twice, say whether you reloaded the add-on, ran it from
   Blender's Text Editor, or have more than one copy installed.
6. For a list change, say which action you used: **Remove** (`X`) or
   **Dissolve** (`Ctrl+X`). In Generated RIG, include the armature mode.
7. For an export issue, specify direct FBX export or **EXPORT Preview**, the
   selected **Action** and **Slot** (including empty fields), NLA state,
   **Sync Length**, mesh options and any skipped meshes listed in **Info**.
8. For dynamics, specify **FK** or **Tweak**, which blocks have **Deform**
   enabled and whether the problem occurs live or after baking. For collisions,
   include the **Collection** field and the obstacle's **Collision** status.
9. For transform locks, list the source **META** bone, affected **RIG** control
   and locked axes. Note whether the control is shared or a connected **FK** bone.

Use the bug-report template and copy the complete **Info** text and Blender
traceback when an error is shown. A minimal `.blend` file is helpful, but never required if it
contains material you cannot share.

See the [English manual](https://shotkarin.github.io/Shot_Rig/),
[Russian manual](https://shotkarin.github.io/Shot_Rig/ru/) or
[open an issue](https://github.com/shotkarin/Shot_Rig/issues/new/choose).
