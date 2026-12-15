"""Collection hierarchy model tests runnable without Blender."""
from addon_source import source_tree
import ast
import fnmatch
from pathlib import Path
import re
from types import SimpleNamespace as NS
import unittest
import uuid


TREE = source_tree()
NAMES = {"list_name_matcher", "collection_block_ancestors", "collection_block_rules",
         "collection_block_effective_enabled", "sync_collection_block_groups",
         "migrate_collection_blocks", "serialize_bone_rule_storage",
         "remove_orphaned_bone_rules", "remove_previous_shot_rig_callbacks",
         "paste_collection_block_payload", "mirrored_collection_title", "collection_mirror_side",
         "plan_mirrored_collection_paths", "apply_mirrored_collection_plan", "block_clipboard_matches_meta",
         "collection_block_move_destinations",
         "selected_meta_bones_without_blocks",
         "sidebar_hotkey_action_from_event", "clear_bone_block_list_selection",
         "is_bone_block_list_blank"}
ENV = {"uuid": uuid, "fnmatch": fnmatch, "re": re, "IS_UPDATING_RULE_DEPENDENCIES": False,
       "SIDE_SUFFIX_PATTERN": re.compile(r"^(.*?)([._\-\s])([LlRr])$"),
       "SIDE_WORD_PATTERN": re.compile(r"^(.*?)([._\-\s]?)(left|right)$", re.IGNORECASE),
       "bone_list_draw_cache": lambda meta, rules: dict(settings={}, matches={}),
       "IS_UNDOING_SHOT_RIG": False,
       "IS_SWITCHING_RIG_CONTEXT": False,
       "mark_rule_owner": lambda rule, meta: None,
       "report": lambda message: message,
       "set_status": lambda *args, **kwargs: None,
       "normalize_serialized_shape_values": lambda values: values}
exec(compile(ast.Module(body=[node for node in TREE.body
                             if (isinstance(node, ast.FunctionDef) and node.name in NAMES)
                             or (isinstance(node, ast.Assign) and any(
                                 isinstance(target, ast.Name) and target.id == "LEGACY_KEEP_RIG_FIELDS"
                                 for target in node.targets))],
                        type_ignores=[]), "collection_model", "exec"), ENV)
operator = next(node for node in TREE.body if isinstance(node, ast.ClassDef)
                and node.name == "SHOTRIG_OT_collection_block")
execute = next(node for node in operator.body if isinstance(node, ast.FunctionDef)
               and node.name == "execute")
exec(compile(ast.Module(body=[execute], type_ignores=[]), "collection_operator", "exec"), ENV)
ui_class = next(node for node in TREE.body if isinstance(node, ast.ClassDef)
                and node.name == "SHOTRIG_UL_bone_rules")
filter_items = next(node for node in ui_class.body if isinstance(node, ast.FunctionDef)
                    and node.name == "filter_items")
exec(compile(ast.Module(body=[filter_items], type_ignores=[]), "collection_filter", "exec"), ENV)


class Rule:
    def __init__(self, rules, name="", group="", sub=""):
        self.id_data = NS(shot_rig_props=NS(bone_rules=rules))
        self.is_collection_block = False
        self.collection_uid = ""
        self.parent_collection_uid = ""
        self.collection_title = "Collection"
        self.collection_expanded = True
        self.collection_tree_migrated = False
        self.collection_group = group
        self.subcollection_group = sub
        self.bone_name = name
        self.bone_uid = ""
        self.block_label = ""
        self.local_enabled = True

    def get(self, name, default=None):
        return self.local_enabled if name == "_local_enabled" else default

    @property
    def enabled(self):
        return ENV["collection_block_effective_enabled"](self)


class Rules(list):
    def add(self):
        rule = Rule(self)
        self.append(rule)
        return rule

    def remove(self, index):
        del self[index]


class CollectionsTest(unittest.TestCase):
    def setUp(self):
        self.rules = Rules()
        self.props = NS(bone_rules=self.rules, active_rule_index=-1,
                        meta_object=NS())
        self.context = NS()
        self.operator = NS(action="ADD", index=-1, destination_uid="__ROOT__", report=lambda *args: None)
        ENV.update(get_props=lambda context: self.props,
                   save_bone_rules_to_meta=lambda *args, **kwargs: None,
                   redraw_view3d_areas=lambda *args: None,
                   reset_meta_bone_color=lambda *args: None,
                   resolved_rule_bone_name=lambda meta, rule: rule.bone_name)

    def migrate(self):
        ENV["migrate_collection_blocks"](None, self.rules)

    def folder(self, name, parent=""):
        item = self.rules.add()
        item.is_collection_block = True
        item.collection_uid = uuid.uuid4().hex
        item.collection_title = name
        item.parent_collection_uid = parent
        return item

    def test_legacy_migration_is_lossless_and_idempotent(self):
        self.rules.extend([Rule(self.rules, "Thigh.L", "Legs", "Leg.L"),
                           Rule(self.rules, "Foot.L", "Legs", "Leg.L"),
                           Rule(self.rules, "Spine")])
        self.migrate()
        self.assertEqual(len(self.rules), 5)
        self.assertEqual(self.rules[0].parent_collection_uid, self.rules[1].parent_collection_uid)
        self.assertEqual(self.rules[0].collection_group, "Legs")
        self.assertEqual(self.rules[0].subcollection_group, "Leg.L")
        self.assertEqual(self.rules[2].parent_collection_uid, "")
        self.migrate()
        self.assertEqual(len(self.rules), 5)

    def test_deep_tree_and_parent_disable_preserve_local_state(self):
        legs = self.folder("Legs")
        foot = self.folder("Foot", legs.collection_uid)
        finger = self.folder("Finger", foot.collection_uid)
        bone = self.rules.add()
        bone.collection_tree_migrated = True
        bone.parent_collection_uid = finger.collection_uid
        ENV["sync_collection_block_groups"](self.rules)
        self.assertEqual((bone.collection_group, bone.subcollection_group), ("Legs", "Finger"))
        self.assertTrue(bone.enabled)
        foot.local_enabled = False
        self.assertFalse(bone.enabled)
        self.assertTrue(bone.local_enabled)
        self.assertFalse(legs.enabled)  # Folder rows are not generation rules.
        foot.local_enabled = True
        self.assertTrue(bone.enabled)

    def test_move_cycle_rejected_and_root_move_clears_groups(self):
        root = self.folder("Legs")
        child = self.folder("Foot", root.collection_uid)
        self.props.active_rule_index = 0
        self.operator.destination_uid = child.collection_uid
        self.operator.action = "ASSIGN"
        self.assertEqual(ENV["execute"](self.operator, self.context), {"CANCELLED"})
        self.assertEqual(root.parent_collection_uid, "")
        self.props.active_rule_index = 1
        self.operator.destination_uid = "__ROOT__"
        self.assertEqual(ENV["execute"](self.operator, self.context), {"FINISHED"})
        self.assertEqual(child.parent_collection_uid, "")

    def test_delete_subtree_keeps_other_branches(self):
        root = self.folder("Legs")
        child = self.folder("Foot", root.collection_uid)
        bone = self.rules.add()
        bone.collection_tree_migrated = True
        bone.parent_collection_uid = child.collection_uid
        other = self.folder("Arms")
        self.operator.action = "DELETE"
        self.operator.index = 0
        self.assertEqual(ENV["execute"](self.operator, self.context), {"FINISHED"})
        self.assertEqual(self.rules, [other])

    def test_ui_tree_order_and_collapse(self):
        bone = self.rules.add()
        bone.collection_tree_migrated = True
        root = self.folder("Legs")
        child = self.folder("Foot", root.collection_uid)
        bone.parent_collection_uid = child.collection_uid
        ui = NS(bitflag_filter_item=1, filter_name="", use_filter_invert=False, use_filter_sort_alpha=False)
        flags, order = ENV["filter_items"](ui, None,
                                           NS(rules=self.rules), "rules")
        self.assertEqual(order, [2, 0, 1])
        self.assertEqual(flags, [1, 1, 1])
        root.collection_expanded = False
        flags, _ = ENV["filter_items"](ui, None,
                                       NS(rules=self.rules), "rules")
        self.assertEqual(flags, [0, 1, 0])
        bone.bone_name = "Neck"
        ui.filter_name = "nE*k"
        self.assertEqual(ENV["filter_items"](ui, None, NS(rules=self.rules), "rules")[0], [1, 0, 0])
        self.assertFalse(root.collection_expanded)
        ui.use_filter_invert = True
        self.assertEqual(ENV["filter_items"](ui, None, NS(rules=self.rules), "rules")[0], [0, 1, 1])

    def test_move_bone_outside_collections_uses_default_groups(self):
        root = self.folder("Legs")
        bone = self.rules.add()
        bone.collection_tree_migrated = True
        bone.parent_collection_uid = root.collection_uid
        ENV["sync_collection_block_groups"](self.rules)
        self.assertEqual(bone.collection_group, "Legs")
        self.props.active_rule_index = 1
        self.operator.action = "ASSIGN"
        self.assertEqual(ENV["execute"](self.operator, self.context), {"FINISHED"})
        self.assertEqual((bone.collection_group, bone.subcollection_group), ("", ""))

    def test_storage_keeps_child_checkbox_when_parent_disabled(self):
        root = self.folder("Legs")
        root.local_enabled = False
        bone = self.rules.add()
        bone.parent_collection_uid = root.collection_uid
        bone.bl_rna = NS(properties=[NS(identifier=name, is_readonly=False, is_array=False)
                                    for name in ("enabled", "local_enabled", "parent_collection_uid")])
        self.assertFalse(bone.enabled)
        values = ENV["serialize_bone_rule_storage"](bone)
        self.assertTrue(values["enabled"])
        self.assertTrue(values["local_enabled"])
        self.assertEqual(values["parent_collection_uid"], root.collection_uid)

    def test_empty_collection_survives_repeated_orphan_cleanup(self):
        folder = self.folder("Empty collection")
        missing = self.rules.add()
        missing.bone_name = "DeletedBone"
        self.props.meta_object.type = "ARMATURE"
        ENV["meta_bone_collection"] = lambda meta: []
        self.assertTrue(ENV["remove_orphaned_bone_rules"](self.props, self.props.meta_object))
        for _ in range(5):
            self.assertFalse(ENV["remove_orphaned_bone_rules"](self.props, self.props.meta_object))
        self.assertEqual(self.rules, [folder])

    def test_old_installed_callbacks_are_removed_but_other_addons_kept(self):
        old = {"bl_info": {"name": "Shot_Rig"}, "MSGBUS_OWNER": object()}
        exec("def sync_shot_rig_bone_names(): pass\n"
             "def shot_rig_name_sync_timer(): pass", old)
        unrelated = {"bl_info": {"name": "Other addon"}}
        exec("def sync_shot_rig_bone_names(): pass", unrelated)
        handlers = NS(depsgraph_update_post=[old["sync_shot_rig_bone_names"],
                                             unrelated["sync_shot_rig_bone_names"]],
                      frame_change_post=[], load_post=[], undo_pre=[], undo_post=[])
        removed = []
        cleared = []
        ENV["bpy"] = NS(app=NS(handlers=handlers,
                               timers=NS(is_registered=lambda timer: True,
                                         unregister=removed.append)),
                        msgbus=NS(clear_by_owner=cleared.append))
        ENV["remove_previous_shot_rig_callbacks"]()
        self.assertEqual(handlers.depsgraph_update_post, [unrelated["sync_shot_rig_bone_names"]])
        self.assertEqual(removed, [old["shot_rig_name_sync_timer"]])
        self.assertEqual(cleared, [old["MSGBUS_OWNER"]])
        self.assertFalse(old["SIDEBAR_HOTKEY_LISTENER_ENABLED"])

    def test_collection_paste_mirrors_nested_tree_and_updates_existing_bone(self):
        class Meta(dict):
            name = "META-Test"

        meta = Meta(pair="pair1")
        self.props.meta_object = meta
        neutral = self.folder("Legs")
        neutral.local_enabled = False
        neutral.collection_expanded = False
        left = self.folder("Legs.L", neutral.collection_uid)
        foot = self.folder("Foot.L", left.collection_uid)
        wrapper = self.folder("Bright", foot.collection_uid)
        old_target = self.rules.add()
        old_target.bone_name = "Toe.R"
        left_bone = self.rules.add()
        left_bone.bone_name = "Toe.L"
        left_bone.collection_tree_migrated = True
        left_bone.parent_collection_uid = wrapper.collection_uid
        bone = NS(name="Toe.R")
        ENV.update(
            PAIR_UID_KEY="pair", find_bone_by_name=lambda meta, name: bone if name == "Toe.R" else None,
            flip_side_name=lambda name: name.replace(".L", ".R"),
            bone_name_side=lambda name: name.rsplit(".", 1)[-1] if name.endswith((".L", ".R")) else "",
            ensure_unique_bone_uid=lambda *args: "toe-right-uid",
            apply_bone_rule_values=lambda rule, *args: setattr(rule, "block_label", "Палец.R"),
            update_meta_bone_color=lambda *args: None,
            set_status=lambda *args, **kwargs: None,
        )
        payload = {"root": neutral.collection_uid, "source_meta": "META-Before-Rename",
                   "source_pair_uid": "pair1", "entries": [
                       {"folder": True, "uid": neutral.collection_uid, "parent": "",
                        "title": "Legs", "enabled": True, "expanded": True},
                       {"folder": True, "uid": left.collection_uid, "parent": neutral.collection_uid,
                        "title": "Legs.L", "enabled": True, "expanded": True},
                       {"folder": True, "uid": foot.collection_uid, "parent": left.collection_uid,
                        "title": "Foot.L", "enabled": True, "expanded": False},
                       {"folder": True, "uid": wrapper.collection_uid, "parent": foot.collection_uid,
                        "title": "Bright", "enabled": True, "expanded": True},
                       {"folder": False, "source_bone": "Center", "parent": neutral.collection_uid},
                       {"folder": False, "source_bone": "Toe.L", "parent": wrapper.collection_uid,
                        "values": {}, "dependency_state": {}, "enabled": True,
                        "chain_name_is_inherited": True},
                   ]}
        # Reuse a globally named counterpart even when it has the wrong parent.
        conflict = self.folder("Foot.R")
        conflict_uid = conflict.collection_uid
        extra = self.rules.add()
        extra.bone_name = "Unrelated"
        extra.parent_collection_uid = conflict_uid
        result = ENV["paste_collection_block_payload"](self.context, self.props, meta, payload)
        self.assertEqual(result, {"FINISHED"})
        right_root = next(rule for rule in self.rules if rule.is_collection_block
                          and rule.collection_title == "Legs.R")
        right_foot = next(rule for rule in self.rules if rule.is_collection_block
                          and rule.collection_title == "Foot.R")
        self.assertEqual(right_foot.collection_uid, conflict_uid)
        self.assertEqual(extra.parent_collection_uid, conflict_uid)
        self.assertEqual(right_foot.parent_collection_uid, right_root.collection_uid)
        self.assertEqual(right_root.parent_collection_uid, neutral.collection_uid)
        self.assertFalse(neutral.local_enabled)
        self.assertFalse(neutral.collection_expanded)
        self.assertEqual(sum(rule.collection_title == "Legs" for rule in self.rules), 1)
        self.assertEqual(sum(rule.collection_title == "Bright" for rule in self.rules), 1)
        targets = [rule for rule in self.rules if rule.bone_name == "Toe.R"]
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].parent_collection_uid, right_foot.collection_uid)
        self.assertEqual(left_bone.parent_collection_uid, wrapper.collection_uid)
        # Repeated paste must reuse both mirrored folders and the target block.
        previous_count = len(self.rules)
        root_uid = neutral.collection_uid
        foot_uid = right_foot.collection_uid
        result = ENV["paste_collection_block_payload"](self.context, self.props, meta, payload)
        self.assertEqual(result, {"FINISHED"})
        self.assertEqual(len(self.rules), previous_count)
        self.assertEqual(sum(rule.is_collection_block and rule.collection_title == "Legs.R"
                             for rule in self.rules), 1)
        self.assertEqual(sum(rule.is_collection_block and rule.collection_title == "Foot.R"
                             for rule in self.rules), 1)
        target = next(rule for rule in self.rules if rule.bone_name == "Toe.R")
        self.assertEqual(target.parent_collection_uid, foot_uid)
        selected = self.rules[self.props.active_rule_index]
        self.assertEqual(selected.collection_uid, root_uid)

    def test_mirror_planning_rejects_cycle_without_moving_folders(self):
        right = self.folder("Foot.R")
        wrapper = self.folder("Wrapper", right.collection_uid)
        left = self.folder("Foot.L", wrapper.collection_uid)
        before = [(item.collection_uid, item.parent_collection_uid) for item in self.rules]
        ENV["flip_side_name"] = lambda name: name.replace(".L", ".R")
        with self.assertRaisesRegex(ValueError, "cycle"):
            ENV["plan_mirrored_collection_paths"](self.rules, [{
                "uid": left.collection_uid, "parent": wrapper.collection_uid,
                "title": left.collection_title,
            }], True)
        self.assertEqual([(item.collection_uid, item.parent_collection_uid)
                          for item in self.rules], before)

    def test_collection_delete_invoke_does_not_request_confirmation(self):
        invoke = next(node for node in operator.body if isinstance(node, ast.FunctionDef)
                      and node.name == "invoke")
        namespace = {}
        exec(compile(ast.Module(body=[invoke], type_ignores=[]), "invoke", "exec"), namespace)
        calls = []
        result = namespace["invoke"](NS(execute=lambda context: calls.append(context)
                                        or {"FINISHED"}), self.context, None)
        self.assertEqual(result, {"FINISHED"})
        self.assertEqual(calls, [self.context])

    def test_destination_moves_update_actual_membership(self):
        root = self.folder("Legs")
        child = self.folder("Foot", root.collection_uid)
        bone = self.rules.add()
        bone.parent_collection_uid = child.collection_uid
        self.props.active_rule_index = 2
        self.operator.action = "ASSIGN"
        self.operator.destination_uid = root.collection_uid
        self.assertEqual(ENV["execute"](self.operator, self.context), {"FINISHED"})
        self.assertEqual(bone.parent_collection_uid, root.collection_uid)
        self.operator.destination_uid = "__ROOT__"
        self.assertEqual(ENV["execute"](self.operator, self.context), {"FINISHED"})
        self.assertEqual(bone.parent_collection_uid, "")

    def test_collection_shortcuts_and_copy_modifiers(self):
        decode = ENV["sidebar_hotkey_action_from_event"]
        for key, ctrl, alt, expected in (
            ("R", False, False, "RENAME"),
            ("R", True, False, ""),
            ("R", False, True, ""),
            ("A", False, False, ""),
            ("A", True, False, ""),
            ("A", False, True, "DESELECT_BLOCKS"),
            ("A", True, True, ""),
            ("F2", False, False, ""),
            ("C", False, False, "COLLECTION_ADD"),
            ("C", True, False, "COPY"),
            ("H", False, False, "COLLECTION_TOGGLE"),
            ("H", False, True, "COLLECTION_TOGGLE_ALL"),
            ("H", True, False, ""),
            ("H", True, True, ""),
            ("B", False, False, "ADD"),
            ("B", True, False, "ADD_COPIED"),
            ("B", True, True, ""),
        ):
            self.assertEqual(decode(NS(type=key, value="PRESS", ctrl=ctrl, alt=alt)), expected)
        self.assertEqual(decode(NS(type="H", value="RELEASE")), "")
        self.assertEqual(decode(NS(type="C", value="PRESS", shift=True)), "")

    def test_toggle_selected_and_all_preserves_enabled_state(self):
        root = self.folder("Legs")
        child = self.folder("Foot", root.collection_uid)
        self.props.active_rule_index = 0
        self.operator.action = "TOGGLE"
        self.assertEqual(ENV["execute"](self.operator, self.context), {"FINISHED"})
        self.assertFalse(root.collection_expanded)
        self.assertTrue(child.collection_expanded)
        self.operator.action = "TOGGLE_ALL"
        ENV["execute"](self.operator, self.context)
        self.assertTrue(all(not rule.collection_expanded for rule in self.rules))
        ENV["execute"](self.operator, self.context)
        self.assertTrue(all(rule.collection_expanded for rule in self.rules))
        self.assertTrue(all(rule.local_enabled for rule in self.rules))

    def test_blank_click_clears_list_and_next_collection_is_root(self):
        self.folder("Legs")
        self.props.active_rule_index = 0
        meta = self.props.meta_object
        meta.mode = "POSE"
        meta.data = NS(bones=NS(active=NS(name="Thigh.L")))
        ENV.update(get_context_armature=lambda context: meta,
                   resolved_sidebar_shortcut_scope=lambda context: "MAIN")
        self.assertTrue(ENV["clear_bone_block_list_selection"](self.context))
        self.assertEqual(self.props.active_rule_index, -1)
        self.assertTrue(self.props.bone_list_selection_cleared)
        self.assertEqual(self.props.active_meta_bone_name, "")
        self.assertIsNone(meta.data.bones.active)
        self.operator.action = "ADD"
        ENV["execute"](self.operator, self.context)
        self.assertEqual(self.rules[-1].parent_collection_uid, "")

    def test_click_on_ui_property_does_not_clear_selection(self):
        meta = self.props.meta_object
        ENV["get_context_armature"] = lambda context: meta
        self.context.button_prop = object()
        self.props.active_rule_index = 0
        self.assertFalse(ENV["clear_bone_block_list_selection"](self.context))
        self.assertEqual(self.props.active_rule_index, 0)

    def test_native_list_blank_is_distinguished_from_row_background(self):
        context = NS(ui_list=NS(bl_idname="SHOTRIG_UL_bone_rules"))
        self.assertTrue(ENV["is_bone_block_list_blank"](context))
        context.shot_rig_bone_block_row = object()
        self.assertFalse(ENV["is_bone_block_list_blank"](context))
        context.shot_rig_bone_block_row = None
        context.ui_list = NS(bl_idname="OTHER_UL_list")
        self.assertFalse(ENV["is_bone_block_list_blank"](context))
        self.assertFalse(ENV["is_bone_block_list_blank"](NS()))

    def test_move_menu_passes_destination_directly_to_operator(self):
        root = self.folder("Legs")
        bone = self.rules.add()
        self.props.active_rule_index = 1
        menu = next(node for node in TREE.body if isinstance(node, ast.ClassDef)
                    and node.name == "SHOTRIG_MT_collection_destination")
        draw = next(node for node in menu.body if isinstance(node, ast.FunctionDef)
                    and node.name == "draw")
        exec(compile(ast.Module(body=[draw], type_ignores=[]), "move_menu", "exec"), ENV)
        calls = []
        def operator_call(idname, **kwargs):
            self.assertEqual(idname, "shot_rig.collection_block")
            item = NS()
            calls.append(item)
            return item
        ENV["draw"](NS(layout=NS(operator=operator_call)), self.context)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].destination_uid, root.collection_uid)
        self.assertEqual(ENV["execute"](calls[0], self.context), {"FINISHED"})
        self.assertEqual(bone.parent_collection_uid, root.collection_uid)

    def test_move_menu_excludes_self_descendants_current_parent_and_noop_root(self):
        legs = self.folder("Legs")
        foot = self.folder("Foot", legs.collection_uid)
        body = self.folder("Body")
        spine = self.folder("Spine", body.collection_uid)
        pelvis = self.folder("Pelvis", body.collection_uid)
        self.props.active_rule_index = 0
        choices = dict(ENV["collection_block_move_destinations"](self.props))
        self.assertEqual(set(choices), {body.collection_uid, spine.collection_uid, pelvis.collection_uid})
        self.props.active_rule_index = 3
        choices = dict(ENV["collection_block_move_destinations"](self.props))
        self.assertEqual(set(choices), {"__ROOT__", legs.collection_uid, foot.collection_uid, pelvis.collection_uid})
        self.assertEqual(choices[pelvis.collection_uid], "Body: Pelvis")
        bone = self.rules.add()
        bone.parent_collection_uid = foot.collection_uid
        self.props.active_rule_index = len(self.rules) - 1
        choices = dict(ENV["collection_block_move_destinations"](self.props))
        self.assertNotIn(foot.collection_uid, choices)
        self.assertIn(legs.collection_uid, choices)

    def test_add_block_candidates_require_selection_and_no_existing_rule(self):
        class Bone(dict):
            name = "Thigh.L"
            select = False
            select_head = False
            select_tail = False

        bone = Bone(uid="uid1")
        class Bones(list):
            active = None
        meta = NS(data=NS(edit_bones=Bones([bone])))
        context = NS(mode="EDIT_ARMATURE")
        ENV.update(get_context_armature=lambda context: meta, BONE_UID_KEY="uid")
        candidates = ENV["selected_meta_bones_without_blocks"]
        self.assertEqual(candidates(context, meta, self.rules), [])
        bone.select = True
        self.assertEqual(candidates(context, meta, self.rules), [bone])
        rule = self.rules.add()
        rule.bone_name = bone.name
        rule.bone_uid = "uid1"
        rule.local_enabled = False
        self.assertEqual(candidates(context, meta, self.rules), [])
        rule.bone_name = "OldName.L"
        self.assertEqual(candidates(context, meta, self.rules), [])


if __name__ == "__main__":
    unittest.main()
