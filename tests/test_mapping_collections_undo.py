"""Model tests for mapping folders and Undo callback boundaries."""
from addon_source import source_tree
import ast
import fnmatch
import re
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
import uuid


TREE = source_tree()
FUNCTIONS = {"list_name_matcher", "mapping_rules", "mapping_index_property", "mapping_ancestors",
             "mapping_rule_enabled", "mapping_selection", "filter_mapping_rules",
             "shot_rig_undo_pre", "shot_rig_undo_post", "shot_rig_resume_after_undo",
             "process_pending_stretch_updates", "sync_retarget_constraint",
             "update_retarget_enabled", "update_mapping_collection_enabled",
             "update_active_rule_index", "update_ik_stretch"}


class Folders(list):
    def add(self):
        folder = NS(uid="", parent_uid="", title="Collection", kind="ORIENTATION",
                    expanded=True, enabled=True)
        self.append(folder)
        return folder

    def remove(self, index):
        del self[index]


class Owner(dict):
    name = "META-Test"
    mode = "OBJECT"
    type = "ARMATURE"

    def __init__(self):
        super().__init__()
        self.shot_rig_mapping_collections = Folders()
        self.shot_rig_orientation_rules = []
        self.shot_rig_retarget_rules = []
        self.shot_rig_orientation_active_index = -1
        self.shot_rig_retarget_active_index = -1
        self.data = NS(bones=NS(active=None))


class Rule:
    def __init__(self, owner, uid="", enabled=True):
        self.id_data = owner
        self.mapping_collection_uid = uid
        self.local = enabled

    def get(self, name, default=None):
        return self.local if name == "enabled" else default


class MappingUndoTest(unittest.TestCase):
    def setUp(self):
        functions = []
        for node in TREE.body:
            if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS:
                node.decorator_list = []
                functions.append(node)
        self.ui = NS(bitflag_filter_item=1, filter_name="", use_filter_invert=False, use_filter_sort_alpha=False)
        self.env = {"uuid": uuid, "fnmatch": fnmatch, "re": re, "IS_UNDOING_SHOT_RIG": False,
                    # Keep covering legacy folders retained for file compatibility.
                    "MAPPING_COLLECTIONS_ENABLED": True,
                    "INLINE_RENAME_SESSION": {},
                    "IS_SYNCING_RETARGET_RULE": False, "IS_UPDATING_RULE_DEPENDENCIES": False,
                    "capture_bone_block_edit_undo": lambda: None,
                    "restore_bone_block_edit_undo": lambda: None,
                    "redraw_view3d_areas": lambda context: None,
                    "report": lambda message: message,
                    "id_data_is_editable": lambda owner: True}
        exec(compile(ast.Module(body=functions, type_ignores=[]), "mapping_undo", "exec"), self.env)
        operator = next(node for node in TREE.body if isinstance(node, ast.ClassDef)
                        and node.name == "SHOTRIG_OT_mapping_collection")
        execute = next(node for node in operator.body if isinstance(node, ast.FunctionDef)
                       and node.name == "execute")
        exec(compile(ast.Module(body=[execute], type_ignores=[]), "mapping_operator", "exec"), self.env)
        self.owner = Owner()
        self.env["bpy"] = NS(data=NS(objects={self.owner.name: self.owner}))
        self.op = NS(owner_name=self.owner.name, kind="ORIENTATION", action="ADD",
                     destination="", report=lambda *args: None)

    def run_action(self):
        return self.env["execute"](self.op, NS())

    def test_disabled_feature_is_flat_and_ignores_stale_folder_state(self):
        self.assertEqual(self.run_action(), {"FINISHED"})
        folder = self.owner.shot_rig_mapping_collections[0]
        folder.enabled = False
        rule = Rule(self.owner, folder.uid)
        self.owner.shot_rig_orientation_rules.append(rule)
        self.owner.shot_rig_orientation_active_index = 0
        self.owner["shot_rig_mapping_folder_selected_ORIENTATION"] = True
        self.owner["shot_rig_mapping_view_ORIENTATION"] = folder.uid
        self.env["MAPPING_COLLECTIONS_ENABLED"] = False
        self.assertTrue(self.env["mapping_rule_enabled"](rule))
        self.assertEqual(self.env["mapping_selection"](self.owner, "ORIENTATION"), (rule, False))
        self.assertEqual(self.env["filter_mapping_rules"](self.ui, self.owner, "ORIENTATION"), ([], []))
        rule.owner_bone, rule.target_bone, rule.mapping_label = "Neck", "Head", "Шея"
        self.owner["shot_rig_mapping_view_ORIENTATION"] = "__ROOT__"
        for query in ("neck", "HEA?", "шея"):
            self.ui.filter_name = query
            self.assertEqual(self.env["filter_mapping_rules"](self.ui, self.owner, "ORIENTATION"), ([1], []))
        self.assertEqual(self.run_action(), {"CANCELLED"})
        self.assertEqual(len(self.owner.shot_rig_mapping_collections), 1)
        rule.local = False
        self.assertFalse(self.env["mapping_rule_enabled"](rule))

    def test_create_nested_collections_without_creating_mapping_rows(self):
        self.assertEqual(self.run_action(), {"FINISHED"})
        root = self.owner.shot_rig_mapping_collections[0]
        self.run_action()
        child = self.owner.shot_rig_mapping_collections[1]
        self.assertEqual(child.parent_uid, root.uid)
        self.assertEqual(self.owner.shot_rig_orientation_rules, [])
        self.assertEqual(self.owner.shot_rig_retarget_rules, [])
        self.op.action = "MOVE"
        self.op.destination = child.uid
        self.owner["shot_rig_mapping_view_ORIENTATION"] = root.uid
        self.assertEqual(self.run_action(), {"CANCELLED"})

    def test_legacy_folder_dissolve_lifts_contents_only(self):
        self.run_action()
        parent = self.owner.shot_rig_mapping_collections[0]
        self.run_action()
        middle = self.owner.shot_rig_mapping_collections[1]
        self.run_action()
        child = self.owner.shot_rig_mapping_collections[2]
        row = Rule(self.owner, middle.uid)
        self.owner.shot_rig_orientation_rules.append(row)
        self.owner["shot_rig_mapping_view_ORIENTATION"] = middle.uid
        self.op.action = "DISSOLVE"
        self.assertEqual(self.run_action(), {"FINISHED"})
        self.assertEqual(self.owner.shot_rig_mapping_collections, [parent, child])
        self.assertEqual(self.owner.shot_rig_orientation_rules, [row])
        self.assertEqual(child.parent_uid, parent.uid)
        self.assertEqual(row.mapping_collection_uid, parent.uid)

    def test_parent_disable_preserves_individual_enable_and_kind_isolation(self):
        self.run_action()
        folder = self.owner.shot_rig_mapping_collections[0]
        rule = Rule(self.owner, folder.uid)
        self.assertTrue(self.env["mapping_rule_enabled"](rule))
        folder.enabled = False
        self.assertFalse(self.env["mapping_rule_enabled"](rule))
        self.assertTrue(rule.local)
        folder.kind = "RETARGET"
        self.assertTrue(self.env["mapping_rule_enabled"](rule))

    def test_folder_view_filters_without_altering_records(self):
        self.run_action()
        folder = self.owner.shot_rig_mapping_collections[0]
        inside = Rule(self.owner, folder.uid)
        outside = Rule(self.owner)
        self.owner.shot_rig_orientation_rules = [inside, outside]
        flags, _ = self.env["filter_mapping_rules"](self.ui, self.owner, "ORIENTATION")
        self.assertEqual(flags, [1, 0])
        self.assertEqual(self.owner.shot_rig_orientation_rules, [inside, outside])

    def test_nonempty_collection_cannot_be_deleted(self):
        self.run_action()
        folder = self.owner.shot_rig_mapping_collections[0]
        self.owner.shot_rig_orientation_rules.append(Rule(self.owner, folder.uid))
        self.op.action = "DELETE"
        self.assertEqual(self.run_action(), {"CANCELLED"})
        self.assertEqual(len(self.owner.shot_rig_mapping_collections), 1)

    def test_undo_clears_rna_caches_and_defers_resume_without_rna_writes(self):
        registered = set()
        timers = NS(is_registered=lambda fn: fn in registered,
                    unregister=lambda fn: registered.discard(fn),
                    register=lambda fn, **kwargs: registered.add(fn))
        self.env["bpy"] = NS(app=NS(timers=timers), context=NS())
        caches = ("LOADED_META_OBJECTS", "RULE_STORAGE_CACHE", "RULE_SYNC_SIGNATURES",
                  "RULE_STORAGE_SIGNATURES", "RULE_STORAGE_INPUTS", "IK_FK_VISIBILITY_CACHE",
                  "META_UID_VALIDATION_CACHE", "PENDING_STRETCH_UPDATES",
                  "BONE_LIST_DRAW_CACHE", "META_COLLECTION_SYNC_CACHE", "STATISTICS_DRAW_CACHE")
        for name in caches:
            self.env[name] = {"old": object()}
        self.env["shot_rig_undo_pre"](None)
        self.assertTrue(self.env["IS_UNDOING_SHOT_RIG"])
        self.assertTrue(all(not self.env[name] for name in caches))
        self.env["shot_rig_undo_post"](None)
        self.assertTrue(self.env["IS_UNDOING_SHOT_RIG"])
        self.assertIn(self.env["shot_rig_resume_after_undo"], registered)
        self.assertEqual(self.env["process_pending_stretch_updates"](), 0.2)
        self.assertEqual(self.run_action(), {"CANCELLED"})
        self.env["shot_rig_resume_after_undo"]()
        self.assertFalse(self.env["IS_UNDOING_SHOT_RIG"])

    def test_property_callbacks_do_not_access_rna_during_undo(self):
        self.env["IS_UNDOING_SHOT_RIG"] = True
        # An attribute-less object stands in for invalidated RNA. Accessing
        # even one of its properties would fail this guard regression.
        for name in ("sync_retarget_constraint", "update_retarget_enabled",
                     "update_mapping_collection_enabled", "update_active_rule_index",
                     "update_ik_stretch"):
            self.env[name](object(), None)


if __name__ == "__main__":
    unittest.main()
