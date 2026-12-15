"""Manual control collections must survive visibility updates and opt-in rebuilds."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta
import bpy


def main():
    addon = load_addon()
    context = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    master = meta.data.edit_bones.new("FootRoll_Master.L")
    master.head = (1, 0, 0)
    master.tail = (1, 0, 1)
    mechanism = meta.data.edit_bones.new("FootRoll_Helper.L")
    mechanism.head = (2, 0, 0)
    mechanism.tail = (2, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk = rule.ik = True
    rule.preserve_generated_shapes = True
    master_rule = props.bone_rules.add()
    master_rule.bone_name = "FootRoll_Master.L"
    master_rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[master_rule.bone_name])
    master_rule.target = True
    master_rule.preserve_generated_shapes = True
    mechanism_rule = props.bone_rules.add()
    mechanism_rule.bone_name = "FootRoll_Helper.L"
    mechanism_rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[mechanism_rule.bone_name])
    mechanism_rule.fk = mechanism_rule.ik = mechanism_rule.deform = mechanism_rule.tweak = False
    mechanism_rule.preserve_generated_shapes = True

    def generate(fast=False):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
        return props.rig_object

    rig = generate()
    target = next(b for b in rig.data.bones if b.name.startswith("IK-") and "_Target" in b.name)
    target_name = target.name
    parent_name = target.parent.name
    key = addon.ik_fk_property_key(props.bone_rules[0])
    rig[key] = 1.0
    addon.update_ik_fk_collection_visibility(rig)
    home = next(c for c in target.collections if c.name.startswith("IK"))
    managed_hidden = rig.data.collections_all.get(f"Hidden ({home.name})")
    home_name, hidden_name = home.name, managed_hidden.name
    assert managed_hidden is not None
    managed_hidden.assign(target)
    home.unassign(target)
    addon.update_ik_fk_collection_visibility(rig)
    assert tuple(target.collections) == (managed_hidden,)
    # Full Generate starts in FK, so its freshly built automatic assignment
    # is also this hidden collection. The user's move must remain manual
    # even when those two assignments happen to be identical.
    for fast in (False, False, True):
        rig = generate(fast)
        target = rig.data.bones[target_name]
        assert [c.name for c in target.collections] == [hidden_name]
    rig[key] = 1.0
    addon.update_ik_fk_collection_visibility(rig)
    assert [c.name for c in target.collections] == [hidden_name]
    # Switching protection off releases the manual pin and returns to IK.
    props.bone_rules[0].preserve_generated_shapes = False
    generate(fast=True)
    target = rig.data.bones[target_name]
    assert [c.name for c in target.collections] == [home_name]
    props.bone_rules[0].preserve_generated_shapes = True

    home = rig.data.collections_all.get(home_name)
    # A separately created hidden layer may be nested and is not part of the
    # rig's automatic FK/IK membership family.
    parent = rig.data.collections.new("Manual Foot Roll")
    hidden = rig.data.collections.new("Foot Roll Helpers", parent=parent)
    hidden.is_visible = False
    hidden.assign(target)
    home.unassign(target)
    master = rig.data.bones["CTRL-FootRoll_Master.L"]
    for collection in tuple(master.collections):
        collection.unassign(master)
    hidden.assign(master)
    mechanism = rig.data.bones["MCH-FootRoll_Helper.L"]
    for collection in tuple(mechanism.collections):
        collection.unassign(mechanism)
    hidden.assign(mechanism)
    service_bones = ("DEF-Bone.001", "ORG-Bone.002", "MCH-IKPOS-Bone.003")
    normal_memberships = {}
    for name in service_bones:
        bone = rig.data.bones[name]
        original = tuple(bone.collections)
        normal_memberships[name] = [c.name for c in original]
        hidden.assign(bone)
        for collection in original:
            collection.unassign(bone)
    sibling = rig.data.bones.get("FK-Bone.001")
    assert sibling is not None
    for value in (0.0, 1.0):
        rig[key] = value
        addon.update_ik_fk_collection_visibility(rig)
        assert tuple(target.collections) == (hidden,)
        assert addon.generated_control_bone_is_visible(sibling) == (value == 0)
    assert generate(fast=True) == rig
    assert tuple(target.collections) == (hidden,)
    assert target.parent.name == parent_name
    assert tuple(master.collections) == (hidden,)
    assert tuple(mechanism.collections) == (hidden,)
    assert all(tuple(rig.data.bones[name].collections) == (hidden,) for name in service_bones)
    rebuilt = generate()
    target = rebuilt.data.bones[target_name]
    assert target.parent.name == parent_name
    assert [c.name for c in target.collections] == ["Foot Roll Helpers"], (
        target_name, [c.name for c in target.collections], props.status_message,
        props.bone_rules[0].preserve_generated_shapes,
    )
    helper = target.collections[0]
    assert not helper.is_visible and helper.parent.name == "Manual Foot Roll"
    assert tuple(rebuilt.data.bones["CTRL-FootRoll_Master.L"].collections) == (helper,)
    assert tuple(rebuilt.data.bones["MCH-FootRoll_Helper.L"].collections) == (helper,)
    assert all(tuple(rebuilt.data.bones[name].collections) == (helper,) for name in service_bones)
    for value in (0.0, 1.0):
        rebuilt[key] = value
        addon.update_ik_fk_collection_visibility(rebuilt)
        assert tuple(target.collections) == (helper,)
        assert addon.generated_control_bone_is_visible(rebuilt.data.bones["FK-Bone.001"]) == (value == 0)
    props.bone_rules[0].preserve_generated_shapes = False
    props.bone_rules[1].preserve_generated_shapes = False
    props.bone_rules[2].preserve_generated_shapes = False
    for name in ("CTRL-FootRoll_Master.L", "MCH-FootRoll_Helper.L"):
        # Legacy rigs know the META ownership, but have no saved layout.
        del rebuilt.data.bones[name][addon.BUILT_CONTROL_COLLECTIONS_KEY]
    assert generate(fast=True) == rebuilt
    assert target.parent.name == parent_name
    assert all(col.name != "Foot Roll Helpers" for col in target.collections)
    assert all(col.name != "Foot Roll Helpers" for col in rebuilt.data.bones["CTRL-FootRoll_Master.L"].collections)
    assert [col.name for col in rebuilt.data.bones["MCH-FootRoll_Helper.L"].collections] == ["MCH"]
    assert all([c.name for c in rebuilt.data.bones[name].collections] == normal_memberships[name]
               for name in service_bones)
    assert rebuilt.data.collections_all.get("Foot Roll Helpers") is not None  # do not delete user layers
    rebuilt = generate()
    assert "Foot Roll Helpers" not in rebuilt.data.collections_all
    assert rebuilt.data.bones[target_name].collections
    assert all([c.name for c in rebuilt.data.bones[name].collections] == normal_memberships[name]
               for name in service_bones)
    addon.unregister()
    print("MANUAL_IK_COLLECTION_ASSIGNMENT_SWITCH_FAST_AND_FULL_GENERATE_OK")


if __name__ == "__main__":
    main()
