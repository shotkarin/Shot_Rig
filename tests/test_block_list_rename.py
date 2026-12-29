"""Validate explicit block renames without a Blender installation."""
from addon_source import source_tree
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest


class RenameTest(unittest.TestCase):
    def setUp(self):
        tree = source_tree()
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == "rename_bone_block_from_list")
        self.bone = NS(name="Thigh.L")
        self.props = NS(meta_object=NS(), rig_object=None, bone_rules=[], active_meta_bone_name="Thigh.L")
        self.rule = NS(id_data=NS(shot_rig_props=self.props), is_collection_block=False,
                       bone_name="Thigh.L", block_label="Нога.L", bone_uid="stable-uid",
                       rig_chain_name="Нога.L", rig_chain_inherited_name="Нога.L",
                       switch_parent_ui_name="Custom parent label", snap_parent="Thigh.L")
        self.props.bone_rules.append(self.rule)
        self.saved = []
        self.conflict = None
        self.env = {
            "SNAP_REFERENCE_FIELDS": next(
                ast.literal_eval(node.value) for node in tree.body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "SNAP_REFERENCE_FIELDS"
            ),
            "IS_UNDOING_SHOT_RIG": False,
            "IS_SYNCING_RULE_NAMES": False, "IS_UPDATING_RULE_DEPENDENCIES": False,
            "bpy": NS(data=NS(objects=[]), context=NS()),
            "resolve_rule_bone": lambda meta, rule: self.bone,
            "id_data_is_editable": lambda meta: True,
            "find_bone_by_name": lambda meta, name: self.conflict,
            "ensure_unique_bone_uid": lambda meta, bone: "stable-uid",
            "sync_rule_bone_names": lambda *args: None,
            "save_bone_rules_to_meta": lambda *args, **kwargs: self.saved.append(True),
            "redraw_view3d_areas": lambda *args: None,
            "set_status": lambda *args: None,
            "bone_rename_skin_plan": lambda *args: ([], {}, {}),
            "apply_bone_rename_skin": lambda *args: None,
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), "rename", "exec"), self.env)
        self.rename = self.env[function.name]

    def test_explicit_edit_renames_bone_and_label_preserving_uid(self):
        self.rename(self.rule, "Нога.R")
        self.assertEqual(self.bone.name, "Нога.R")
        self.assertEqual(self.rule.bone_name, "Нога.R")
        self.assertEqual(self.rule.block_label, "Нога.R")
        self.assertEqual(self.rule.bone_uid, "stable-uid")
        self.assertEqual(self.rule.rig_chain_name, "Нога.R")
        self.assertEqual(self.rule.snap_parent, "Нога.R")
        self.assertEqual(self.rule.switch_parent_ui_name, "Custom parent label")
        self.assertTrue(self.saved)
        self.assertFalse(self.env["IS_SYNCING_RULE_NAMES"])

    def test_existing_bone_name_is_rejected(self):
        self.conflict = NS(name="Other")
        self.rename(self.rule, "Other")
        self.assertEqual(self.bone.name, "Thigh.L")
        self.assertFalse(self.saved)

    def test_empty_name_is_rejected(self):
        self.rename(self.rule, "  ")
        self.assertEqual(self.bone.name, "Thigh.L")
        self.assertFalse(self.saved)

    def test_collection_name_edit_does_not_rename_a_bone(self):
        self.rule.is_collection_block = True
        self.rename(self.rule, "Legs")
        self.assertEqual(self.bone.name, "Thigh.L")


if __name__ == "__main__":
    unittest.main()
