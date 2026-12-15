"""Exercise generated skin synchronization without a Blender installation."""
from addon_source import source_tree
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest


class Group:
    def __init__(self, name, weights, locked=False):
        self.name = name
        self.weights = weights
        self.lock_weight = locked


class Groups(list):
    def get(self, name):
        return next((group for group in self if group.name == name), None)


class SkinSyncTest(unittest.TestCase):
    def setUp(self):
        self.tree = source_tree()
        function = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "sync_generated_meta_weights"
        )
        self.mesh = SimpleNamespace(
            type="MESH", name="Skin", vertex_groups=Groups(), data=SimpleNamespace()
        )
        self.segment_map = {"NewBone": ["DEF-NewBone"]}
        self.discover_calls = []

        def switch(meta, rig, mode, discover=False, defer_collapses=(), keep_weights=None):
            self.discover_calls.append((mode, discover))
            renamed = 0
            for source, destinations in self.segment_map.items():
                if len(destinations) != 1:
                    continue
                group = self.mesh.vertex_groups.get(source)
                if group and not self.mesh.vertex_groups.get(destinations[0]):
                    group.name = destinations[0]
                    renamed += 1
            return {"renamed": renamed, "conflicts": [], "warnings": []}

        namespace = {
            "bpy": SimpleNamespace(data=SimpleNamespace(objects=[self.mesh])),
            "rig_deform_segment_map": lambda rig: self.segment_map,
            "mesh_uses_armature_pair": lambda mesh, meta, rig: True,
            "id_data_is_library_linked": lambda obj: False,
            "collapse_obsolete_subdivide_weights": lambda *args: (set(), 0, []),
            "vertex_group_weight_array": lambda mesh, group: list(group.weights),
            "set_vertex_group_weight_array": lambda mesh, group, weights:
                setattr(group, "weights", list(weights)),
            "set_pair_vertex_group_mode": switch,
            "remap_mesh_vertex_group_references": lambda *args: None,
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), "skin_sync", "exec"), namespace)
        self.sync = namespace["sync_generated_meta_weights"]

    def test_new_group_becomes_generated_group_without_changing_weights(self):
        self.mesh.vertex_groups.append(Group("NewBone", [0.2, 0.8]))
        result = self.sync(None, None)
        self.assertEqual(result["renamed"], 1)
        self.assertEqual(self.mesh.vertex_groups.get("DEF-NewBone").weights, [0.2, 0.8])
        self.assertEqual(self.discover_calls, [("RIG", True)])

    def test_meta_weights_replace_stale_generated_weights(self):
        self.mesh.vertex_groups.extend([
            Group("NewBone", [0.0, 0.75]),
            Group("DEF-NewBone", [0.9, 0.1]),
            Group("Unrelated", [0.4, 0.6]),
        ])
        result = self.sync(None, None)
        self.assertEqual(result["updated_weights"], 1)
        self.assertIsNone(self.mesh.vertex_groups.get("NewBone"))
        self.assertEqual(self.mesh.vertex_groups.get("DEF-NewBone").weights, [0.0, 0.75])
        self.assertEqual(self.mesh.vertex_groups.get("Unrelated").weights, [0.4, 0.6])

    def test_locked_destination_is_preserved(self):
        self.mesh.vertex_groups.extend([
            Group("NewBone", [0.0, 0.75]),
            Group("DEF-NewBone", [0.9, 0.1], locked=True),
        ])
        result = self.sync(None, None)
        self.assertEqual(result["updated_weights"], 0)
        self.assertTrue(result["warnings"])
        self.assertEqual(self.mesh.vertex_groups.get("DEF-NewBone").weights, [0.9, 0.1])

    def test_regenerate_skips_extra_skin_sync(self):
        operator = next(node for node in self.tree.body if isinstance(node, ast.ClassDef)
                        and node.name == "SHOTRIG_OT_generate")
        assignment = next(node for node in ast.walk(operator)
                          if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name)
                                  and target.id == "meta_weight_sync_result"
                                  for target in node.targets))
        expression = ast.Expression(body=assignment.value)
        calls = []
        result = eval(compile(expression, "generation_gate", "eval"), {
            "self": SimpleNamespace(reuse_ik_angles=True),
            "meta_obj": None, "rig_obj": None,
            "sync_generated_meta_weights": lambda *args: calls.append(args),
        })
        self.assertIsNone(result)
        self.assertFalse(calls)


if __name__ == "__main__":
    unittest.main()
