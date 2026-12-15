"""Check the persisted driver swap path without Blender."""
from addon_source import source_tree
import ast
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest


class Owner:
    def __init__(self, curve):
        self.animation_data = NS(drivers=NS(find=lambda path, index: curve))
        self.updates = 0

    def update_tag(self):
        self.updates += 1


class SwapTest(unittest.TestCase):
    def setUp(self):
        tree = source_tree()
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == "switch_shape_key_driver_bindings")
        self.meta = NS(data=object())
        self.rig = type("Rig", (dict,), {})()
        self.rig.data = object()
        self.target = NS(id=self.rig, bone_target="DEF-Hand", data_path='pose.bones["DEF-Hand"]["Smile"]')
        variable = NS(targets=[self.target])
        curve = NS(driver=NS(variables={"var": variable}, expression="var"))
        self.owner = Owner(curve)
        self.binding = {
            "owner": "Face", "curve": 'key_blocks["Smile"].value',
            "array_index": 0, "variable": "var", "target": 0, "data": False,
            "meta_bone": "Hand", "rig_bone": "DEF-Hand",
            "meta_path": 'pose.bones["Hand"]["Smile"]',
            "rig_path": 'pose.bones["DEF-Hand"]["Smile"]',
        }
        self.rig["bindings"] = json.dumps([self.binding])
        namespace = {
            "json": json, "SHAPE_KEY_DRIVER_BINDINGS_KEY": "bindings",
            "bpy": NS(data=NS(shape_keys={"Face": self.owner})),
            "id_data_is_editable": lambda owner: True,
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), "swap", "exec"), namespace)
        self.swap = namespace[function.name]

    def test_round_trip_restores_id_bone_and_property_path(self):
        self.assertEqual(self.swap(self.meta, self.rig, "META"), 1)
        self.assertIs(self.target.id, self.meta)
        self.assertEqual(self.target.bone_target, "Hand")
        self.assertEqual(self.target.data_path, self.binding["meta_path"])
        self.assertEqual(self.swap(self.meta, self.rig, "RIG"), 1)
        self.assertIs(self.target.id, self.rig)
        self.assertEqual(self.target.bone_target, "DEF-Hand")
        self.assertEqual(self.target.data_path, self.binding["rig_path"])
        self.assertEqual(self.owner.updates, 2)

    def test_repeated_mode_does_no_updates(self):
        self.assertEqual(self.swap(self.meta, self.rig, "RIG"), 0)
        self.assertEqual(self.owner.updates, 0)

    def test_other_pair_or_manual_edit_is_preserved(self):
        self.target.id = object()
        self.assertEqual(self.swap(self.meta, self.rig, "META"), 0)
        self.target.id = self.rig
        self.target.data_path = 'pose.bones["Other"]["Smile"]'
        self.assertEqual(self.swap(self.meta, self.rig, "META"), 0)

    def test_armature_data_target_round_trip(self):
        self.binding["data"] = True
        self.rig["bindings"] = json.dumps([self.binding])
        self.target.id = self.rig.data
        self.assertEqual(self.swap(self.meta, self.rig, "META"), 1)
        self.assertIs(self.target.id, self.meta.data)
        self.assertEqual(self.swap(self.meta, self.rig, "RIG"), 1)
        self.assertIs(self.target.id, self.rig.data)


if __name__ == "__main__":
    unittest.main()
