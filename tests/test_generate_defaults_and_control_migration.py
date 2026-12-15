"""Native regression for Generate/Regenerate defaults and the CTRL naming migration."""

import sys
from pathlib import Path

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_regeneration_preservation import load_addon
from test_three_system_visibility import make_chain


def main():
    addon = load_addon()
    context = bpy.context
    props = context.scene.shot_rig_props
    meta = make_chain()
    bpy.ops.object.mode_set(mode="EDIT")
    ctrl = meta.data.edit_bones.new("Handle")
    ctrl.head, ctrl.tail = (0, 1, 0), (0, 1, 1)
    ctrl.parent = meta.data.edit_bones["Upper.L"]
    bpy.ops.object.mode_set(mode="OBJECT")
    addon.switch_stored_rig_context(props, meta_obj=meta)
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    for name in ("Upper.L", "Upper.R", "Handle"):
        rule = props.bone_rules.add()
        rule.bone_name = name
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[name])
        rule.enabled = True
        rule.deform = rule.tweak = name != "Handle"
        rule.target = name == "Handle"
        rule.fk = name == "Upper.L"
        rule.ik = rule.spline_ik = name != "Handle"
        rule.stretch_ik = rule.ik  # A saved On state must not seed a new RIG.
        if rule.target:
            rule.relations = True
            rule.switch_parent = True
            rule.preserve_generated_shapes = True
            rule.preserve_generated_constraints = True
    addon.IS_UPDATING_RULE_DEPENDENCIES = False

    def generate(fast=False):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        return bpy.ops.shot_rig.generate(reuse_ik_angles=fast)

    def rules():
        return {rule.bone_name: rule for rule in props.bone_rules}

    def check_defaults(rig):
        for group, collections in addon.rig_visibility_collections(rig.data).items():
            assert addon.rig_visibility_group_is_enabled(rig, group, collections) == (group == "CONTROLS"), group
        by_name = rules()
        assert addon.current_chain_system(rig, by_name["Upper.L"]) == "FK"
        assert addon.current_chain_system(rig, by_name["Upper.R"]) == "IK"
        assert rig[addon.parent_switch_property_key(by_name["Handle"])] == 0.0
        for chain in ("Upper.L", "Upper.R"):
            assert rig[addon.stretch_property_key(by_name[chain])] is False
            assert rig[addon.ik_rotation_property_key(by_name[chain])] == 0.0
            assert rig.pose.bones["IK-" + chain].ik_stretch == 0.0
        assert rig.pose.bones["Root"].matrix_basis == Matrix.Identity(4)
        for side in ("L", "R"):
            pole = addon.ik_pole_for_target(rig, "End." + side)
            assert pole.name == "CTRL-Upper_PoleTarget." + side
            assert addon.generated_control_bone_is_visible(pole.bone) == (side == "R")
            assert pole not in addon.control_group_pose_bones(rig, "TGT")

    assert generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    check_defaults(rig)
    for chain, expected_ik_value in (("Upper.L", 0.5), ("Upper.R", 0.0)):
        index = next(i for i, item in enumerate(props.bone_rules) if item.bone_name == chain)
        rule = props.bone_rules[index]
        for system, value in (("SPL", 1.0), ("IK", expected_ik_value)):
            assert bpy.ops.shot_rig.set_chain_system(rule_index=index, system=system) == {"FINISHED"}
            assert rig[addon.ik_fk_property_key(rule)] == value
            assert addon.current_chain_system(rig, rule) == system
    config = {
        addon.ik_fk_property_key(rules()["Upper.L"]): 0.5,
        addon.ik_fk_property_key(rules()["Upper.R"]): 1.0,
        addon.parent_switch_property_key(rules()["Handle"]): 1.0,
        addon.stretch_property_key(rules()["Upper.L"]): True,
        addon.stretch_property_key(rules()["Upper.R"]): False,
        addon.ik_rotation_property_key(rules()["Upper.L"]): 0.7,
        addon.BONE_TYPE_VISIBILITY_KEY + "CONTROLS": False,
        addon.BONE_TYPE_VISIBILITY_KEY + "DEF": True,
    }
    for key, value in config.items():
        rig[key] = value
    # Regenerate is started from META; its cached settings can differ from
    # the actual state on the generated RIG.
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    rules()["Upper.L"].stretch_ik = False
    rules()["Upper.R"].stretch_ik = True
    addon.IS_UPDATING_RULE_DEPENDENCIES = False
    addon.initialize_rig_collection_visibility(rig)
    addon.update_ik_fk_collection_visibility(rig)
    rig.pose.bones["Root"].location.x = 0.25
    assert generate(True) == {"FINISHED"}, props.status_message
    assert all(rig[key] == value for key, value in config.items())
    assert rules()["Upper.L"].stretch_ik and not rules()["Upper.R"].stretch_ik
    assert abs(rig.pose.bones["IK-Upper.L"].ik_stretch - 0.05) < 1e-6
    assert rig.pose.bones["Root"].location.x == 0.25
    assert generate() == {"FINISHED"}, props.status_message
    check_defaults(rig)

    # An already generated rig may still have the dead IK helper chain.
    # Fast Regenerate must not delete it or trigger a full skeleton rebuild.
    bpy.ops.object.mode_set(mode="EDIT")
    legacy_stretch = rig.data.edit_bones.new("MCH-STRETCH-Upper.L")
    legacy_stretch.head, legacy_stretch.tail = (0, 0, 0), (0, 0, 1)
    legacy_stretch.use_deform = False
    bpy.ops.object.mode_set(mode="OBJECT")
    addon.store_fast_rig_cache(meta, rig, props.bone_rules)
    assert generate(True) == {"FINISHED"}, props.status_message
    assert "MCH-STRETCH-Upper.L" in rig.data.bones

    # Simulate the old schema and add authored settings that must survive.
    bpy.ops.object.mode_set(mode="OBJECT")
    legacy_names = {"CTRL-Handle": "TGT-Handle", "CTRL-Upper_PoleTarget.R": "IK-Upper_PoleTarget.R"}
    for current, old in legacy_names.items():
        rig.data.bones[current].name = old
    del rig[addon.FAST_RIG_CACHE_KEY]
    assert generate(True) == {"CANCELLED"}, props.status_message
    assert all(name in rig.pose.bones for name in legacy_names.values())

    old_ctrl = rig.pose.bones["TGT-Handle"]
    old_ctrl.location.y = 0.35
    old_ctrl.keyframe_insert(data_path="location", index=1, frame=3)
    action = rig.animation_data.action
    nla_action = action.copy()
    track = rig.animation_data.nla_tracks.new()
    track.mute = True
    strip = track.strips.new("Legacy Controls", 20, nla_action)
    old_ctrl.custom_shape_scale_xyz = (0.7, 0.8, 0.9)
    con = old_ctrl.constraints.new("LIMIT_ROTATION")
    con.name = "Keep Limit"
    mapping = rig.shot_rig_retarget_rules.add()
    mapping.owner_bone = old_ctrl.name
    external = bpy.data.objects.new("External", None)
    context.collection.objects.link(external)
    copy = external.constraints.new("COPY_LOCATION")
    copy.target, copy.subtarget = rig, old_ctrl.name
    fc = external.driver_add("location", 0)
    probe = fc.driver.variables.new()
    probe.type = "SINGLE_PROP"
    probe.targets[0].id = rig
    probe.targets[0].data_path = old_ctrl.path_from_id("location") + "[1]"

    assert generate() == {"FINISHED"}, props.status_message
    ctrl = rig.pose.bones["CTRL-Handle"]
    assert "MCH-STRETCH-Upper.L" not in rig.data.bones
    assert not any(name in rig.pose.bones for name in legacy_names.values())
    assert addon.ik_pole_for_target(rig, "End.R").name == "CTRL-Upper_PoleTarget.R"
    assert rig.animation_data.action == action
    assert any(curve.data_path == ctrl.path_from_id("location")
               for curve in addon.iter_action_fcurves(action, rig.animation_data.action_slot))
    assert any(curve.data_path == ctrl.path_from_id("location")
               for curve in addon.iter_action_fcurves(nla_action, strip.action_slot))
    assert ctrl.constraints.get("Keep Limit") is not None
    assert abs(ctrl.custom_shape_scale_xyz.y - 0.8) < 1e-6
    assert copy.subtarget == ctrl.name
    assert probe.targets[0].data_path == ctrl.path_from_id("location") + "[1]"
    assert rig.shot_rig_retarget_rules[0].owner_bone == ctrl.name
    context.scene.frame_set(3)
    assert abs(ctrl.location.y - 0.35) < 1e-6
    assert generate(True) == {"FINISHED"}, props.status_message
    addon.unregister()
    print("GENERATE_DEFAULTS_AND_CTRL_MIGRATION_OK")


if __name__ == "__main__":
    main()
