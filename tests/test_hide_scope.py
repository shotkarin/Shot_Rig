import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = (
    Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"
)


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_hide_scope_test",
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
    armature = bpy.data.armatures.new("META-Hide_Data")
    meta = bpy.data.objects.new("META-Hide", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parent = None
    points = (
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 0.0, 1.0), (0.4, 0.0, 2.0)),
        ((0.4, 0.0, 2.0), (0.4, 0.0, 3.0)),
    )
    for name, (head, tail) in zip(
        ("Parent", "Child", "Grandchild"),
        points,
    ):
        bone = armature.edit_bones.new(name)
        bone.head = head
        bone.tail = tail
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def specs_by_name(module, meta, rules):
    specs = module.collect_meta_bones(
        bpy.context,
        meta,
        rules,
    )
    return {spec["source_name"]: spec for spec in specs}


def has_tweak_for_source(module, rig, source_name):
    return bool(tweak_names_for_source(module, rig, source_name))


def tweak_names_for_source(module, rig, source_name):
    return [
        bone.name
        for bone in rig.data.bones
        if (
        bone.name.startswith(
            (
                module.TWEAK_START_PREFIX,
                module.TWEAK_END_PREFIX,
                module.TWEAK_MERGED_PREFIX,
            )
        )
        and source_name in bone.name
        )
    ]


def bone_is_in_hidden_collection(rig, bone_name):
    bone = rig.data.bones.get(bone_name)
    assert bone is not None, bone_name
    # Runtime FK/IK/SPL switching now moves animator controls to a hidden
    # sibling collection in Pose Mode. This helper tests Relations scope, so
    # ignore that temporary placement and only report generation-time hiding.
    if bone.get("shot_rig_visibility_collections", ""):
        return False
    return any(
        collection.name.startswith("Hidden (")
        for collection in bone.collections
    )


def main():
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Parent"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Parent"],
    )
    rule.enabled = True
    rule.include_children = False
    rule.children_depth = 1
    rule.deform = True
    rule.tweak = True
    rule.bb_handles = True
    rule.fk = True
    rule.ik = True
    rule.spline_ik = True
    rule.target = False
    rule.relations = True
    rule.hide_generated = True
    rule.hide_parent = True
    rule.hide_children = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    parent_hidden = specs_by_name(
        module,
        meta,
        props.bone_rules,
    )
    root = parent_hidden["Parent"]
    assert not root["use_deform"]
    assert root["use_fk"]
    assert root["use_ik"]
    assert root["use_spline_ik"]
    assert root["use_tweak"]
    for name in ("Child", "Grandchild"):
        child = parent_hidden[name]
        assert child["use_deform"]
        assert child["use_fk"]
        assert child["use_ik"]
        assert child["use_spline_ik"]
        assert child["use_tweak"]
        assert child["ik_root_bone"] == "Parent"
        assert child["spline_root_bone"] == "Parent"

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-HideParent",
        props.bone_rules,
    )
    pole = rig.data.bones[module.automatic_ik_pole_bone_name("Parent", rule.block_label)]
    blend_key = module.ik_fk_property_key(rule)
    for blend, visible in ((0.5, True), (0.0, False), (0.5, True), (1.0, False)):
        module.set_factor_id_property(rig, blend_key, blend)
        module.update_ik_fk_collection_visibility(rig)
        assert any(c.is_visible_effectively for c in pole.collections) == visible, blend
    assert "ORG-Parent" in rig.data.bones
    for hidden_name in (
        "DEF-Parent",
    ):
        assert hidden_name not in rig.data.bones, hidden_name
    assert "FK-Parent" in rig.data.bones
    assert "IK-Parent" in rig.data.bones
    assert has_tweak_for_source(module, rig, "Parent")
    assert bone_is_in_hidden_collection(rig, "FK-Parent")
    assert all(
        bone_is_in_hidden_collection(rig, bone_name)
        for bone_name in tweak_names_for_source(module, rig, "Parent")
    )
    assert "DEF-Child" in rig.data.bones
    assert "FK-Child" in rig.data.bones
    assert "IK-Child" in rig.data.bones
    assert not bone_is_in_hidden_collection(rig, "FK-Child")
    assert not bone_is_in_hidden_collection(
        rig,
        module.ik_target_bone_name("Grandchild"),
    )
    spl_control_count = max(2, int(rule.spline_control_count) + 2)
    assert module.spline_control_bone_name(
        "Parent",
        0,
        spl_control_count,
    ) in rig.data.bones

    rule = next(
        item for item in props.bone_rules
        if item.bone_name == "Parent"
    )
    rule.hide_children = True
    assert rule.hide_children
    assert not rule.hide_parent
    children_hidden = specs_by_name(
        module,
        meta,
        props.bone_rules,
    )
    root = children_hidden["Parent"]
    assert root["use_deform"]
    assert root["use_fk"]
    assert root["use_ik"]
    assert root["use_spline_ik"]
    assert root["use_tweak"]
    for name in ("Child", "Grandchild"):
        child = children_hidden[name]
        assert not child["use_deform"]
        assert child["use_fk"]
        assert child["use_ik"]
        assert child["use_spline_ik"]
        assert child["use_tweak"]

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-HideChildren",
        props.bone_rules,
    )
    assert "DEF-Parent" in rig.data.bones
    for name in ("Child", "Grandchild"):
        assert f"DEF-{name}" not in rig.data.bones
        assert f"FK-{name}" in rig.data.bones
        assert f"IK-{name}" in rig.data.bones
        assert has_tweak_for_source(module, rig, name)
        assert bone_is_in_hidden_collection(rig, f"FK-{name}")
    assert not bone_is_in_hidden_collection(rig, "FK-Parent")
    assert bone_is_in_hidden_collection(
        rig,
        module.ik_target_bone_name("Grandchild"),
    )

    rule.hide_children = False
    assert not rule.hide_parent
    assert rule.hide_children
    assert rule.hide_generated

    # Keeping DEF must preserve deformation while Relations still hides
    # the same controls, including the newly retained BB handles.
    assert rule.exclude_hidden_def is True
    assert rule.keep_deform_bones is False
    rule.exclude_hidden_def = False
    assert rule.keep_deform_bones is True  # Legacy saved value.
    rule.keep_deform_bones = False
    assert rule.exclude_hidden_def is True
    rule.bbone_segments = 3
    rule.bb_handles = True
    for mode, hidden_names in (
        ("hide_parent", ("Parent",)),
        ("hide_children", ("Child", "Grandchild")),
    ):
        setattr(rule, mode, True)
        rule.keep_deform_bones = True
        assert module.serialize_bone_rule(rule)["exclude_hidden_def"] is False
        assert module.serialize_bone_rule_storage(rule)["exclude_hidden_def"] is False
        retained = module.build_rig_from_meta(
            bpy.context, meta, "RIG-KeepDEF-" + mode, props.bone_rules,
        )
        for name in ("Parent", "Child", "Grandchild"):
            assert "DEF-" + name in retained.data.bones
        assert retained.data.bones["DEF-Child"].parent.name == "DEF-Parent"
        for name in hidden_names:
            assert bone_is_in_hidden_collection(retained, "FK-" + name)
            assert bone_is_in_hidden_collection(retained, "BBSH-" + name)
        statistics = module.preview_generation_statistics(meta, props.bone_rules)
        assert statistics["def"] == 3, statistics
    rule.exclude_hidden_def = True

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.target = True
    rule.fk = False
    rule.ik = False
    rule.spline_ik = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rule.hide_parent = True
    target_specs = specs_by_name(
        module,
        meta,
        props.bone_rules,
    )
    assert target_specs["Parent"]["is_target"]
    assert target_specs["Child"]["is_target"]
    assert target_specs["Grandchild"]["is_target"]
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-HideTarget",
        props.bone_rules,
    )
    assert bone_is_in_hidden_collection(rig, "CTRL-Parent")
    assert not bone_is_in_hidden_collection(rig, "CTRL-Child")

    for mode in (
        "switch_parent",
        "remove_parent",
        "hide_parent",
        "hide_children",
    ):
        setattr(rule, mode, True)
        assert getattr(rule, mode)
        assert sum(
            bool(getattr(rule, identifier))
            for identifier in (
                "switch_parent",
                "remove_parent",
                "hide_parent",
                "hide_children",
            )
        ) == 1
        setattr(rule, mode, False)
        assert getattr(rule, mode)

    module.unregister()
    print("HIDE_SCOPE_TEST_OK")


if __name__ == "__main__":
    main()
