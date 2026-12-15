"""Keyboard-only rename buffer tests without Blender or scene mutations."""
from addon_source import source_tree
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

TREE = source_tree()
ENV = {}
exec(compile(ast.Module(body=[node for node in TREE.body if isinstance(node, ast.FunctionDef)
                             and node.name == 'edit_inline_name'], type_ignores=[]), 'inline', 'exec'), ENV)

def edit(text, cursor, anchor, key, unicode='', ctrl=False, shift=False, clipboard=''):
    return ENV['edit_inline_name'](text, cursor, anchor,
        NS(type=key, unicode=unicode, ctrl=ctrl, shift=shift, alt=False), clipboard)

class InlineNameTest(unittest.TestCase):
    def test_initial_selection_replaced_by_unicode(self):
        self.assertEqual(edit('Arm.L', 5, 0, 'N', 'Н'), ('Н', 1, 1))

    def test_arrow_collapses_selection_and_shift_extends(self):
        self.assertEqual(edit('Arm.L', 5, 0, 'LEFT_ARROW'), ('Arm.L', 0, 0))
        self.assertEqual(edit('Arm.L', 2, 2, 'RIGHT_ARROW', shift=True), ('Arm.L', 3, 2))
        self.assertEqual(edit('Arm.L', 2, 2, 'END'), ('Arm.L', 5, 5))

    def test_deletion_at_boundaries_and_selection(self):
        self.assertEqual(edit('Arm.L', 0, 0, 'BACK_SPACE'), ('Arm.L', 0, 0))
        self.assertEqual(edit('Arm.L', 5, 5, 'DEL'), ('Arm.L', 5, 5))
        self.assertEqual(edit('Arm.L', 3, 0, 'BACK_SPACE'), ('.L', 0, 0))

    def test_clipboard_is_text_not_block_commands(self):
        self.assertEqual(edit('Arm.L', 5, 0, 'V', ctrl=True, clipboard='Нога.R'), ('Нога.R', 6, 6))
        self.assertEqual(edit('Arm.L', 5, 0, 'C', ctrl=True), ('Arm.L', 5, 0))
        self.assertEqual(edit('Arm.L', 5, 0, 'X', ctrl=True), ('', 0, 0))

    def test_select_all_and_multiline_clipboard(self):
        self.assertEqual(edit('Arm.L', 1, 1, 'A', ctrl=True), ('Arm.L', 5, 0))
        self.assertEqual(edit('', 0, 0, 'V', ctrl=True, clipboard='Arm\r\nL'), ('Arm L', 5, 5))

    def test_word_navigation_does_not_leave_buffer(self):
        self.assertEqual(edit('arm hand', 0, 0, 'RIGHT_ARROW', ctrl=True), ('arm hand', 3, 3))
        self.assertEqual(edit('arm hand', 8, 8, 'LEFT_ARROW', ctrl=True), ('arm hand', 4, 4))

    def test_rename_operator_never_invokes_popup(self):
        operator = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'SHOTRIG_OT_rename_block')
        self.assertNotIn('invoke_props_dialog', ast.unparse(operator))
        self.assertIn('modal_handler_add', ast.unparse(operator))

if __name__ == '__main__':
    unittest.main()
