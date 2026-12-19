import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_shared_collection_control_visibility_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    return module


def main():
    module = load_addon()
    data = bpy.data.armatures.new("META-SharedVisibility_Data")
    meta = bpy.data.objects.new("META-SharedVisibility", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for side_index, side in enumerate(("L", "R")):
        parent = None
        for index, part in enumerate(("Upper", "Lower", "Hand")):
            bone = data.edit_bones.new(f"{part}.{side}")
            x = float(side_index) * 2.0
            bone.head = (x, 0.2 * max(index - 1, 0), float(index))
            bone.tail = (x, 0.2 * index, float(index + 1))
            bone.parent = parent
            bone.use_connect = parent is not None
            parent = bone
    for name in ("SharedControl", "FreeControl"):
        bone = data.edit_bones.new(name)
        bone.head = (4, 0, 0)
        bone.tail = (4, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")

    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rules = {}
    for side in ("L", "R"):
        bone_name = f"Upper.{side}"
        rule = props.bone_rules.add()
        rule.bone_name = bone_name
        rule.bone_uid = module.ensure_unique_bone_uid(
            meta,
            data.bones[bone_name],
        )
        rule.block_label = f"Arm.{side}"
        rule.collection_group = "Arms"
        rule.subcollection_group = ""
        rule.enabled = True
        rule.deform = False
        rule.tweak = False
        rule.bb_handles = False
        rule.fk = True
        rule.ik = True
        rules[side] = rule

    for name in ("SharedControl", "FreeControl"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = module.ensure_unique_bone_uid(meta, data.bones[name])
        module.IS_UPDATING_RULE_DEPENDENCIES = True
        try:
            rule.target = True
            rule.fk = rule.ik = rule.spline_ik = rule.deform = rule.tweak = False
        finally:
            module.IS_UPDATING_RULE_DEPENDENCIES = False
    rules = {side: next(rule for rule in props.bone_rules if rule.bone_name == f"Upper.{side}")
             for side in ("L", "R")}
    for side in ("L", "R"):
        constraint = meta.pose.bones[f"Upper.{side}"].constraints.new("COPY_ROTATION")
        constraint.target = meta
        constraint.subtarget = "SharedControl"

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-SharedVisibility",
        props.bone_rules,
    )
    left_blend = module.ik_fk_property_key(rules["L"])
    module.set_factor_id_property(
        rig,
        left_blend,
        1.0,
    )
    module.set_factor_id_property(
        rig,
        module.ik_fk_property_key(rules["R"]),
        0.0,
    )
    module.update_ik_fk_collection_visibility(rig)

    fk_collection = module.find_bone_collection(rig.data, "FK-Arms")
    ik_collection = module.find_bone_collection(rig.data, "IK-Arms")
    assert module.bone_collection_is_visible(fk_collection)
    assert module.bone_collection_is_visible(ik_collection)

    left_fk = rig.data.bones["FK-Upper.L"]
    right_fk = rig.data.bones["FK-Upper.R"]
    left_ik_target = rig.data.bones["IK-Hand_Target.L"]
    right_ik_target = rig.data.bones["IK-Hand_Target.R"]
    assert not module.generated_control_bone_is_visible(left_fk)
    assert module.generated_control_bone_is_visible(right_fk)
    assert module.generated_control_bone_is_visible(left_ik_target)
    assert not module.generated_control_bone_is_visible(right_ik_target)

    # A local eye must not toggle the shared layer, the opposite chain,
    # a shared target, or a bone already hidden manually.
    manual = rig.pose.bones["FK-Lower.L"]
    manual.hide = True
    for hidden in (True, False):
        rules["L"].generated_ui_hidden = hidden
        module.sync_system_eyes(meta, rig, props.bone_rules)
        assert rig.pose.bones[left_ik_target.name].hide == hidden
        assert rig.pose.bones[left_fk.name].hide == hidden
        assert not rig.pose.bones[right_fk.name].hide
        assert not rig.pose.bones["CTRL-SharedControl"].hide
        assert manual.hide and fk_collection.is_visible and ik_collection.is_visible
    manual.hide = False

    hidden_fk = module.find_bone_collection(
        rig.data,
        "Hidden (FK-Arms)",
    )
    hidden_ik = module.find_bone_collection(
        rig.data,
        "Hidden (IK-Arms)",
    )
    assert module.bone_collection_contains(hidden_fk, left_fk)
    assert module.bone_collection_contains(fk_collection, right_fk)
    assert module.bone_collection_contains(ik_collection, left_ik_target)
    assert module.bone_collection_contains(hidden_ik, right_ik_target)

    fk_collection.is_visible = False
    old_fk_key = module.BONE_TYPE_VISIBILITY_KEY + "FK"
    rig[old_fk_key] = False
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    assert old_fk_key not in rig and fk_collection.is_visible and ik_collection.is_visible
    module.switch_to_object_mode(bpy.context)
    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="EDIT")
    assert bpy.ops.shot_rig.toggle_global_visibility(group="CONTROLS") == {"FINISHED"}
    assert bpy.ops.shot_rig.toggle_global_visibility(group="HIDDEN") == {"FINISHED"}
    assert not fk_collection.is_visible and not ik_collection.is_visible
    bpy.ops.object.mode_set(mode="POSE")
    fk_collection = rig.data.collections_all["FK-Arms"]
    ik_collection = rig.data.collections_all["IK-Arms"]
    module.update_ik_fk_collection_visibility(rig)
    assert not fk_collection.is_visible and not ik_collection.is_visible
    assert module.bone_collection_contains(fk_collection, rig.data.bones["FK-Upper.R"])
    module.set_factor_id_property(rig, left_blend, 0.0)
    module.update_ik_fk_collection_visibility(rig)
    assert not fk_collection.is_visible and not ik_collection.is_visible
    assert rig.data.collections_all["Hidden (FK-Arms)"].is_visible
    assert rig.data.collections_all["Hidden (IK-Arms)"].is_visible
    assert bpy.ops.shot_rig.toggle_global_visibility(group="HIDDEN") == {"FINISHED"}
    assert bpy.ops.shot_rig.toggle_global_visibility(group="CONTROLS") == {"FINISHED"}
    assert fk_collection.is_visible and not ik_collection.is_visible
    assert not rig.data.collections_all["Hidden (FK-Arms)"].is_visible
    assert not rig.data.collections_all["Hidden (IK-Arms)"].is_visible

    target = rig.data.collections_all.get("CTRL-Arms") or rig.data.collections.new("CTRL-Arms")
    hidden_target = rig.data.collections.new("Hidden (CTRL-Arms)", parent=target)
    hidden_target.is_visible = False
    # Switching to IK while the layer is hidden must not make IK appear.
    assert bpy.ops.shot_rig.toggle_global_visibility(group="CONTROLS") == {"FINISHED"}
    module.set_factor_id_property(rig, left_blend, 1.0)
    module.update_ik_fk_collection_visibility(rig)
    assert not target.is_visible and not ik_collection.is_visible and not fk_collection.is_visible
    assert bpy.ops.shot_rig.toggle_global_visibility(group="CONTROLS") == {"FINISHED"}
    assert target.is_visible and fk_collection.is_visible and ik_collection.is_visible
    assert not hidden_target.is_visible and rig[left_blend] == 1.0
    assert not module.generated_control_bone_is_visible(rig.data.bones["FK-Upper.L"])
    assert not module.generated_control_bone_is_visible(rig.data.bones["IK-Hand_Target.R"])

    shared = rig.data.bones["CTRL-SharedControl"]
    free = rig.data.bones["CTRL-FreeControl"]
    assert set(module.target_fk_visibility(rig)) == {shared.name}
    right_blend = rig["shot_rig_visibility_Arm_R_blend"]
    for left, right in ((0, 0), (0, 1), (1, 0), (1, 1), (0.5, 1)):
        module.set_factor_id_property(rig, left_blend, left)
        module.set_factor_id_property(rig, right_blend, right)
        module.ensure_runtime_visibility_bone_lists(rig, meta, props.bone_rules)
        module.update_ik_fk_collection_visibility(rig)
        assert any(c.is_visible_effectively for c in shared.collections) == (left < 1 or right < 1), (
            left, right, [(c.name, c.is_visible_effectively) for c in shared.collections],
            dict(module.target_fk_visibility(rig)), shared.hide,
        )
        assert any(c.is_visible_effectively for c in free.collections)

    module.unregister()
    print("SHARED_COLLECTION_CONTROL_VISIBILITY_OK")


if __name__ == "__main__":
    main()
