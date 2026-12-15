"""Regression: releasing a row-selection click must never clear selection."""
from addon_source import source_tree
import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS
import unittest


TREE = source_tree()


class ClickTest(unittest.TestCase):
    def setUp(self):
        listener = next(node for node in TREE.body if isinstance(node, ast.ClassDef)
                        and node.name == "SHOTRIG_OT_sidebar_hotkey_listener")
        modal = next(node for node in listener.body if isinstance(node, ast.FunctionDef)
                     and node.name == "modal")
        blank = next(node for node in TREE.body if isinstance(node, ast.FunctionDef)
                     and node.name == "is_bone_block_list_blank")
        self.props = NS(active_rule_index=2, bone_list_selection_revision=10)
        self.context = NS(ui_list=NS(bl_idname="SHOTRIG_UL_bone_rules"),
                          temp_override=lambda **kwargs: nullcontext())
        self.listener = NS(_blank_list_press=None)
        self.cleared = []
        self.env = {
            "INLINE_RENAME_SESSION": {},
            "IS_UNDOING_SHOT_RIG": False,
            "SIDEBAR_HOTKEY_LISTENER_ENABLED": True,
            "get_props": lambda context: self.props,
            "shot_rig_sidebar_region_under_event": lambda *args: (object(), object()),
            "resolved_sidebar_shortcut_scope": lambda context: "MAIN",
            "sidebar_hotkey_action_from_event": lambda event: "",
            "clear_bone_block_list_selection": lambda *args, **kwargs: self.cleared.append(True) or True,
        }
        exec(compile(ast.Module(body=[blank, modal], type_ignores=[]), "click", "exec"), self.env)

    def event(self, value):
        return self.env["modal"](self.listener, self.context,
                                 NS(type="LEFTMOUSE", value=value, mouse_x=100, mouse_y=200,
                                    ctrl=False, shift=False, alt=False))

    def test_selection_between_press_and_release_is_preserved(self):
        self.event("PRESS")
        self.props.active_rule_index = 3
        self.props.bone_list_selection_revision += 1
        self.assertEqual(self.event("RELEASE"), {"PASS_THROUGH"})
        self.assertFalse(self.cleared)

    def test_reselecting_same_row_is_preserved(self):
        self.event("PRESS")
        self.props.bone_list_selection_revision += 1
        self.event("RELEASE")
        self.assertFalse(self.cleared)

    def test_native_row_property_is_not_blank(self):
        self.context.button_prop = NS(identifier="active_rule_index")
        self.event("PRESS")
        self.event("RELEASE")
        self.assertFalse(self.cleared)

    def test_unchanged_blank_click_clears_selection(self):
        self.event("PRESS")
        self.assertEqual(self.event("RELEASE"), {"RUNNING_MODAL"})
        self.assertEqual(self.cleared, [True])


if __name__ == "__main__":
    unittest.main()
