import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
from types import SimpleNamespace

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


class RecordingLayout:
    def __init__(self, calls=None, operator_options=None):
        self.calls = calls if calls is not None else []
        self.operator_options = operator_options if operator_options is not None else []
        self.enabled = True
        self.alert = False
        self.alignment = "EXPAND"
        self.scale_x = 1.0

    def _child(self):
        return RecordingLayout(self.calls, self.operator_options)

    def row(self, **_kwargs):
        return self._child()

    def column(self, **_kwargs):
        return self._child()

    def box(self):
        return self._child()

    def split(self, **_kwargs):
        return self._child()

    def grid_flow(self, **_kwargs):
        return self._child()

    def separator(self, **_kwargs):
        self.calls.append(("separator", ""))

    def label(self, text="", **_kwargs):
        self.calls.append(("label", text))

    def prop(self, _data, property_name, **_kwargs):
        self.calls.append(("prop", property_name))

    def prop_search(self, _data, property_name, *_args, **_kwargs):
        self.calls.append(("prop_search", property_name))

    def operator(self, operator_id, **kwargs):
        self.calls.append(("operator", operator_id))
        self.operator_options.append((operator_id, kwargs))
        return SimpleNamespace()

    def template_list(self, *_args, **_kwargs):
        self.calls.append(("template_list", ""))


class IndentSplitProbe:
    def __init__(self):
        self.columns = []

    def column(self, **kwargs):
        column = SimpleNamespace(kwargs=kwargs)
        self.columns.append(column)
        return column


class IndentLayoutProbe:
    def __init__(self):
        self.factor = None
        self.align = None
        self.split_probe = IndentSplitProbe()

    def split(self, *, factor, align):
        self.factor = factor
        self.align = align
        return self.split_probe


class StandaloneLayoutProbe:
    def __init__(self, kind="root"):
        self.kind = kind
        self.box_child = None
        self.column_calls = []

    def box(self):
        self.box_child = StandaloneLayoutProbe("box")
        return self.box_child

    def column(self, **kwargs):
        child = StandaloneLayoutProbe("column")
        self.column_calls.append((kwargs, child))
        return child


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_generated_system_ui_test",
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
    armature = bpy.data.armatures.new("META-SystemUI_Data")
    meta = bpy.data.objects.new("META-SystemUI", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parent = None
    points = (
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 0.0, 1.0), (0.35, 0.0, 2.0)),
        ((0.35, 0.0, 2.0), (0.35, 0.0, 3.0)),
    )
    for index, (head, tail) in enumerate(points):
        bone = armature.edit_bones.new(f"Bone.{index + 1:03d}")
        bone.head = head
        bone.tail = tail
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def main():
    module = load_addon()
    assert module.GENERATED_SUBCOLLECTION_INDENT_FACTOR == 0.03
    indent_probe = IndentLayoutProbe()
    child_layout = module.generated_subcollection_layout(indent_probe)
    assert indent_probe.factor == 0.03
    assert indent_probe.align is True
    assert len(indent_probe.split_probe.columns) == 2
    assert child_layout is indent_probe.split_probe.columns[1]
    standalone_probe = StandaloneLayoutProbe()
    standalone_child = module.generated_standalone_system_layout(
        standalone_probe
    )
    assert standalone_probe.box_child is not None
    assert standalone_probe.box_child.column_calls[0][0] == {"align": True}
    assert standalone_child is standalone_probe.box_child.column_calls[0][1]
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Bone.001"],
    )
    rule.enabled = True
    rule.include_children = True
    rule.fk = True
    rule.ik = True
    rule.spline_ik = False
    rule.target = False
    rule.generated_ui_hidden = False
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    module.mark_rule_owner(rule, meta)
    source_pose_bone = meta.pose.bones["Bone.001"]
    source_pose_bone["Hair Visibility"] = True
    source_pose_bone.id_properties_ui("Hair Visibility").update(
        description="Show or hide the hair",
        default=True,
    )
    source_pose_bone["HairCut"] = 1
    source_pose_bone.id_properties_ui("HairCut").update(
        description="Hair style",
        default=1,
        min=0,
        max=3,
        soft_min=0,
        soft_max=3,
    )
    source_pose_bone["rigify_type"] = "spines.basic_spine"
    source_pose_bone["rigify_parameters"] = {"segments": 3}
    source_pose_bone["original_name"] = "Bone.001"
    driver_probe = bpy.data.objects.new("PropertyDriverProbe", None)
    bpy.context.scene.collection.objects.link(driver_probe)
    driver_probe["result"] = 0.0
    driver_fcurve = driver_probe.driver_add('["result"]')
    driver_variable = driver_fcurve.driver.variables.new()
    driver_variable.name = "haircut"
    driver_variable.type = "SINGLE_PROP"
    driver_target = driver_variable.targets[0]
    driver_target.id = meta
    driver_target.data_path = 'pose.bones["Bone.001"]["HairCut"]'
    driver_fcurve.driver.expression = "haircut"
    props.loaded_meta_name = meta.name
    module.LOADED_META_OBJECTS[props.id_data.as_pointer()] = meta

    # A system selected after Target must win and repair the invalid state.
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.fk = False
    rule.ik = False
    rule.spline_ik = False
    rule.target = True
    rule.target_state_valid = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rule.ik = True
    assert rule.ik
    assert not rule.target
    assert not rule.target_state_valid

    # Stored legacy blocks may contain both sides of the exclusion.
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.target = True
    rule.target_state_valid = True
    rule.fk = True
    rule.ik = True
    rule.spline_ik = True
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    assert module.normalize_target_system_exclusion(rule)
    assert not rule.target
    assert not rule.target_state_valid
    rule.spline_ik = False

    copied_rule = props.bone_rules.add()
    module.apply_bone_rule_values(
        copied_rule,
        {
            "target": True,
            "fk": True,
            "ik": True,
            "spline_ik": True,
        },
        "Bone.001",
        "Bone.002",
        meta,
    )
    assert copied_rule.target
    assert not copied_rule.fk
    assert not copied_rule.ik
    assert not copied_rule.spline_ik
    props.bone_rules.remove(len(props.bone_rules) - 1)

    before = module.generated_ui_block_entries(props.bone_rules)
    assert [(kind, item.bone_name) for kind, _index, item in before] == [
        ("SYSTEM", "Bone.001")
    ]
    grouped_entries = [
        ("SYSTEM", 0, SimpleNamespace(collection_group="Fingers.L")),
        ("SYSTEM", 1, SimpleNamespace(collection_group="Fingers.L")),
        ("SYSTEM", 2, SimpleNamespace(collection_group="Fingers.R")),
    ]
    grouped = module.generated_system_ui_groups(grouped_entries)
    assert len(grouped["Fingers.L"]) == 2
    assert len(grouped["Fingers.R"]) == 1
    module.prepare_runtime_rule_chains(meta, props.bone_rules)
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-SystemUI",
        props.bone_rules,
    )
    module.save_runtime_rules_to_rig(rig, props.bone_rules, meta)
    assert module.rig_has_runtime_rules(rig)
    fk_pose_bone = rig.pose.bones["FK-Bone.001"]
    assert fk_pose_bone["Hair Visibility"] is True
    assert fk_pose_bone["HairCut"] == 1
    assert "rigify_type" not in fk_pose_bone
    assert "rigify_parameters" not in fk_pose_bone
    assert "original_name" not in fk_pose_bone
    haircut_ui = fk_pose_bone.id_properties_ui("HairCut").as_dict()
    assert haircut_ui["min"] == 0
    assert haircut_ui["max"] == 3
    owner_count, driver_count, target_count = module.rebind_shape_key_drivers(
        meta,
        rig,
    )
    assert owner_count >= 1, (owner_count, driver_count, target_count)
    assert driver_count >= 1, (owner_count, driver_count, target_count)
    assert target_count == 1, (owner_count, driver_count, target_count)
    assert driver_target.id == rig
    assert driver_target.data_path == (
        'pose.bones["FK-Bone.001"]["HairCut"]'
    )
    fk_pose_bone["HairCut"] = 2
    rig.update_tag()
    driver_probe.update_tag()
    bpy.context.scene.frame_set(bpy.context.scene.frame_current)
    bpy.context.view_layer.update()
    evaluated_probe = driver_probe.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    )
    assert abs(evaluated_probe["result"] - 2.0) < 1e-6

    module.load_bone_rules_from_rig(props, rig, meta)
    after = module.generated_ui_block_entries(props.bone_rules)
    assert [(kind, item.bone_name) for kind, _index, item in after] == [
        ("PROPERTIES", "Bone.001"),
        ("SYSTEM", "Bone.001")
    ]
    loaded_rule = after[1][2]
    assert (loaded_rule.fk, loaded_rule.ik, loaded_rule.spline_ik) == (
        True,
        True,
        False,
    )
    assert not loaded_rule.generated_ui_hidden
    property_key = module.ik_fk_property_key(loaded_rule)
    assert property_key in rig

    module.ensure_rig_pair_identity(meta, rig)
    module.IS_SWITCHING_RIG_CONTEXT = True
    props.meta_object = meta
    props.rig_object = rig
    props.loaded_meta_name = meta.name
    module.IS_SWITCHING_RIG_CONTEXT = False
    bpy.ops.object.mode_set(mode="OBJECT")
    module.select_active(bpy.context, rig)
    bpy.ops.object.mode_set(mode="POSE")
    props.generated_ui_active_block_kind = ""
    props.generated_ui_active_rule_index = -1
    result = bpy.ops.shot_rig.select_generated_ui_block(
        rule_index=0,
        block_kind="PROPERTIES",
    )
    assert result == {"FINISHED"}
    assert props.generated_ui_active_block_kind == "PROPERTIES"
    result = bpy.ops.shot_rig.move_generated_ui_block(
        rule_index=0,
        block_kind="PROPERTIES",
        direction="DOWN",
    )
    assert result == {"FINISHED"}
    assert [kind for kind, _index, _item in module.generated_ui_block_entries(
        props.bone_rules
    )] == ["SYSTEM", "PROPERTIES"]
    result = bpy.ops.shot_rig.move_generated_ui_block(
        rule_index=0,
        block_kind="PROPERTIES",
        direction="UP",
    )
    assert result == {"FINISHED"}
    result = bpy.ops.shot_rig.toggle_generated_ui_block(
        rule_index=0,
        block_kind="PROPERTIES",
    )
    assert result == {"FINISHED"}
    assert props.bone_rules[0].custom_properties_ui_hidden
    bpy.ops.shot_rig.toggle_generated_ui_block(
        rule_index=0,
        block_kind="PROPERTIES",
    )
    assert not props.bone_rules[0].custom_properties_ui_hidden
    layout = RecordingLayout()
    module.SHOTRIG_PT_main.draw(
        SimpleNamespace(layout=layout),
        bpy.context,
    )
    operator_ids = [
        value for call_type, value in layout.calls
        if call_type == "operator"
    ]
    assert operator_ids.count("shot_rig.set_chain_system") == 2
    assert operator_ids.count("shot_rig.snap_chain_system") == 1
    assert operator_ids.count("shot_rig.toggle_stretch") == 1
    assert operator_ids[operator_ids.index("shot_rig.key_controls") + 1] == "shot_rig.delete_control_keys"
    assert operator_ids.count("shot_rig.toggle_ik_rotation") == 1
    assert operator_ids.index("shot_rig.select_generated_ui_block") < (
        operator_ids.index("shot_rig.toggle_generated_ui_block")
    )
    assert ("label", "IK Stretch") in layout.calls
    assert ("label", "IK Rotation") in layout.calls
    assert dict(layout.operator_options)["shot_rig.toggle_ik_rotation"]["icon"] == "CHECKBOX_DEHLT"
    rotation_key = module.ik_rotation_property_key(loaded_rule)
    module.set_factor_id_property(rig, rotation_key, 1.0)
    rotation_layout = RecordingLayout()
    module.draw_ik_rotation(rotation_layout, rig, loaded_rule, 0)
    assert dict(rotation_layout.operator_options)["shot_rig.toggle_ik_rotation"]["icon"] == "CHECKBOX_HLT"
    module.set_factor_id_property(rig, rotation_key, 0.0)
    assert ("prop", f'["{property_key}"]') in layout.calls
    assert ("prop", '["Hair Visibility"]') in layout.calls
    assert ("prop", '["HairCut"]') in layout.calls
    assert "shot_rig.copy_status" in operator_ids
    assert props.generated_ui_active_block_kind == "PROPERTIES"
    assert props.generated_ui_active_rule_index == 0

    # Insert Key is intentionally limited to UI state. Selected control-bone
    # transforms must not receive keys (and hidden controls cannot either).
    bpy.ops.pose.select_all(action="DESELECT")
    fk_pose_bone.select = True
    rig.data.bones.active = fk_pose_bone.bone
    fk_pose_bone.location.x = 0.75
    assert "FINISHED" in bpy.ops.shot_rig.key_controls()
    action = rig.animation_data.action
    paths = {
        fcurve.data_path
        for fcurve in module.iter_action_fcurves(action)
    }
    assert f'pose.bones["{fk_pose_bone.name}"].location' not in paths
    assert f'["{property_key}"]' in paths
    assert module.id_property_data_path(module.ik_rotation_property_key(loaded_rule)) in paths

    scene = bpy.context.scene
    for frame in (1, 5, 9):
        scene.frame_set(frame)
        assert bpy.ops.shot_rig.key_controls() == {"FINISHED"}
        fk_pose_bone.keyframe_insert(data_path="location")
    slot = rig.animation_data.action_slot
    extra = action.slots.new(id_type="OBJECT", name="Other")
    bag = action.layers[0].strips[0].channelbag(extra, ensure=True)
    other_curve = bag.fcurves.new(data_path=module.id_property_data_path(property_key))
    other_curve.keyframe_points.insert(5, 1)
    for frame in (4, 5, 5):
        scene.frame_set(frame)
        assert bpy.ops.shot_rig.delete_control_keys() == {"FINISHED"}
        for curve in module.iter_action_fcurves(action, slot):
            expected = [1, 5, 9] if frame == 4 or curve.data_path.endswith(".location") else [1, 9]
            assert [pt.co.x for pt in curve.keyframe_points] == expected, curve.data_path
        assert len(other_curve.keyframe_points) == 1
    scene.frame_set(1)

    # A shared Collection is a selectable/reorderable UI unit, while its
    # individual system rows retain their own order inside the group.
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    folder = props.bone_rules.add()
    folder.is_collection_block = True
    folder.collection_uid = module.uuid.uuid4().hex
    folder.collection_title = "Arms"
    module.mark_rule_owner(folder, meta)
    loaded_rule.parent_collection_uid = folder.collection_uid
    loaded_rule.collection_tree_migrated = True
    second_rule = props.bone_rules.add()
    second_rule.bone_name = "Bone.002"
    second_rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Bone.002"],
    )
    second_rule.enabled = True
    second_rule.fk = True
    second_rule.ik = True
    second_rule.parent_collection_uid = folder.collection_uid
    second_rule.collection_tree_migrated = True
    module.mark_rule_owner(second_rule, meta)
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    module.sync_collection_block_groups(props.bone_rules)
    module.prepare_runtime_rule_chains(meta, props.bone_rules)
    entries = module.generated_ui_block_entries(props.bone_rules)
    groups = module.generated_system_ui_groups(entries)
    assert len(groups["Arms"]) == 2
    representative_index = module.generated_system_ui_group_representative(
        groups["Arms"]
    )[1]
    assert props.bone_rules[representative_index].generated_ui_group_name == "Arms"
    representative_index = next(index for index, item in enumerate(props.bone_rules) if item == folder)
    assert bpy.ops.shot_rig.select_generated_ui_block(
        rule_index=representative_index,
        block_kind="GROUP",
    ) == {"FINISHED"}
    assert bpy.ops.shot_rig.toggle_generated_ui_block(
        rule_index=representative_index,
        block_kind="GROUP",
    ) == {"FINISHED"}
    assert props.bone_rules[representative_index].generated_ui_group_hidden
    bpy.ops.shot_rig.toggle_generated_ui_block(
        rule_index=representative_index,
        block_kind="GROUP",
    )
    assert not props.bone_rules[representative_index].generated_ui_group_hidden
    assert bpy.ops.shot_rig.move_generated_ui_block(
        rule_index=representative_index,
        block_kind="GROUP",
        direction="UP",
    ) == {"FINISHED"}
    member_indices = [index for _kind, index, _rule in groups["Arms"]]
    for hidden in (True, False):
        assert bpy.ops.shot_rig.toggle_generated_ui_block(
            rule_index=member_indices[0], block_kind="SYSTEM") == {"FINISHED"}
        assert props.bone_rules[member_indices[0]].generated_ui_hidden == hidden
        assert not props.bone_rules[member_indices[1]].generated_ui_hidden
        assert not props.bone_rules[representative_index].generated_ui_group_hidden
    assert bpy.ops.shot_rig.move_generated_ui_block(
        rule_index=member_indices[1],
        block_kind="SYSTEM",
        direction="UP",
    ) == {"FINISHED"}
    reordered_members = module.generated_system_ui_groups(
        module.generated_ui_block_entries(props.bone_rules)
    )["Arms"]
    assert reordered_members[0][1] == member_indices[1]

    module.unregister()
    print("GENERATED_SYSTEM_UI_TEST_OK")


if __name__ == "__main__":
    main()
