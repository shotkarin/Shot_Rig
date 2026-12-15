import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_relations_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    return module


def make_meta():
    armature = bpy.data.armatures.new("META-Relations_Data")
    meta = bpy.data.objects.new("META-Relations", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parent = armature.edit_bones.new("Parent")
    parent.head = (0.0, 0.0, 0.0)
    parent.tail = (0.0, 0.0, 1.0)
    child = armature.edit_bones.new("Child")
    child.head = parent.tail
    child.tail = (0.2, 0.0, 2.0)
    child.parent = parent
    child.use_connect = True
    grandchild = armature.edit_bones.new("Grandchild")
    grandchild.head = child.tail
    grandchild.tail = (0.2, 0.0, 3.0)
    grandchild.parent = child
    grandchild.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def add_rule(module, props, meta, bone_name):
    rule = props.bone_rules.add()
    rule.bone_name = bone_name
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones[bone_name],
    )
    rule.enabled = True
    rule.include_children = False
    rule.children_depth = 1
    rule.deform = True
    rule.fk = True
    rule.ik = False
    rule.spline_ik = False
    rule.target = False
    rule.tweak = False
    return rule


def main():
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    parent_rule = add_rule(module, props, meta, "Parent")
    child_rule = add_rule(module, props, meta, "Child")
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rule_map = module.build_rule_map(meta, props.bone_rules)
    assert rule_map["Parent"] == parent_rule
    assert rule_map["Child"] == child_rule
    assert rule_map["Grandchild"] == child_rule
    assert module.resolve_rule_ik_chain(
        meta,
        parent_rule,
        props.bone_rules,
    )[0] == ["Parent"]
    assert module.resolve_rule_ik_chain(
        meta,
        child_rule,
        props.bone_rules,
    )[0] == ["Child", "Grandchild"]

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    child_rule.relations = False
    child_rule.hide_generated = True
    child_rule.hide_parent = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    assert module.normalize_relations(child_rule)
    assert child_rule.relations
    assert child_rule.hide_parent

    props.bone_rules.remove(1)
    parent_rule = props.bone_rules[0]
    parent_rule.relations = True
    assert parent_rule.switch_parent
    assert not parent_rule.remove_parent
    assert not parent_rule.hide_parent
    assert not parent_rule.hide_children
    parent_rule.hide_parent = True
    assert parent_rule.hide_parent
    assert not parent_rule.hide_children
    assert not parent_rule.switch_parent
    assert not parent_rule.remove_parent
    parent_rule.hide_children = True
    assert parent_rule.hide_children
    assert not parent_rule.hide_parent
    assert not parent_rule.switch_parent
    assert not parent_rule.remove_parent
    parent_rule.remove_parent = True
    assert parent_rule.remove_parent
    assert not parent_rule.switch_parent
    assert not parent_rule.hide_parent
    assert not parent_rule.hide_children
    parent_rule.switch_parent = True
    assert parent_rule.switch_parent
    assert not parent_rule.remove_parent
    assert not parent_rule.hide_parent
    assert not parent_rule.hide_children
    parent_rule.remove_parent = True
    parent_rule.tweak = True
    parent_rule.bb_handles = True
    parent_rule.bbone_segments = 3
    parent_rule.ik = True
    parent_rule.spline_ik = True

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Relations",
        props.bone_rules,
    )
    assert rig.data.bones["DEF-Child"].parent.name == "DEF-Parent"
    assert rig.data.bones["DEF-Grandchild"].parent.name == "DEF-Child"
    for bone_name in (
        "ORG-Parent",
        "FK-Parent",
    ):
        assert rig.data.bones[bone_name].parent is None, bone_name
    for name in ("ORG-Child", "ORG-Grandchild", "FK-Child", "FK-Grandchild"):
        assert rig.data.bones[name].parent is not None, name

    module.unregister()
    print("RELATIONS_TEST_OK")


if __name__ == "__main__":
    main()
