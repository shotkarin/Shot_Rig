"""Real Blender: list rename, skin segments, pair switching and rebuilding."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
import json

import bpy


ROOT = Path(__file__).resolve().parents[1]


def main():
    spec = importlib.util.spec_from_file_location("rename_skin_test", ROOT / "shotrig" / "__init__.py")
    addon = load_source_module(spec)
    addon.register()
    for timer in (addon.shot_rig_name_sync_timer, addon.shot_rig_context_sync_timer,
                  addon.shot_rig_visibility_timer, addon.shot_rig_rule_storage_timer,
                  addon.shot_rig_post_register_initialize):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    data = bpy.data.armatures.new("META-Skin_Data")
    meta = bpy.data.objects.new("META-Skin", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = data.edit_bones.new("Leg.L")
    bone.tail = (0, 0, 3)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rule = props.bone_rules.add()
    rule.bone_name = "Leg.L"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, data.bones["Leg.L"])
    rule.deform = True
    rule.subdivide = 2
    rule.subdivide_weights = True
    mesh_data = bpy.data.meshes.new("Skin_Data")
    mesh_data.from_pydata([(0, 0, z) for z in (0, 1, 2, 3)], [], [])
    skin = bpy.data.objects.new("Skin", mesh_data)
    bpy.context.scene.collection.objects.link(skin)
    skin.modifiers.new("Armature", "ARMATURE").object = meta
    skin.vertex_groups.new(name="Leg.L").add([0, 1, 2, 3], 1, "REPLACE")
    mask = skin.modifiers.new("Mask", "MASK")
    mask.vertex_group = "Leg.L"
    unrelated = bpy.data.objects.new("Unrelated", mesh_data.copy())
    bpy.context.scene.collection.objects.link(unrelated)
    unrelated.vertex_groups.new(name="Leg.L")
    assert not addon.mesh_uses_armature_pair(unrelated, meta, None)
    rule.list_block_name = "Shin.L"
    assert skin.vertex_groups.get("Shin.L") and unrelated.vertex_groups.get("Leg.L")
    assert mask.vertex_group == "Shin.L"
    rig = addon.build_rig_from_meta(bpy.context, meta, "RIG-Skin", props.bone_rules)
    addon.ensure_rig_pair_identity(meta, rig)
    addon.save_bone_rules_to_meta(props, meta, force=True)
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    rule = props.bone_rules[0]
    addon.redistribute_subdivide_weights(meta, rig, props.bone_rules)
    addon.refresh_pair_vertex_group_bindings(meta, rig, mark_all_generated=True)
    old_def = addon.rig_deform_segment_map(rig)["Shin.L"][0]
    orientation = meta.shot_rig_orientation_rules.add()
    orientation.owner_bone = "Shin.L"
    rig.shot_rig_retarget_target = meta
    mapping = rig.shot_rig_retarget_rules.add()
    mapping.owner_bone = old_def
    mapping.target_bone = "Shin.L"
    skin.shape_key_add(name="Basis")
    key = skin.shape_key_add(name="Driven")
    key.vertex_group = old_def
    mask.vertex_group = old_def
    variable = key.driver_add("value").driver.variables.new()
    variable.type = "TRANSFORMS"
    variable.targets[0].id = rig
    variable.targets[0].bone_target = old_def
    before = sorted((g.index, tuple(addon.vertex_group_weight_array(skin, g))) for g in skin.vertex_groups)
    rule.list_block_name = "Голень.R"
    assert meta.data.bones.get("Голень.R"), (rule.bone_name, props.meta_object, props.rig_object)
    names = addon.rig_deform_segment_map(rig)["Голень.R"]
    assert len(names) == 3 and all(rig.data.bones.get(n) for n in names)
    assert variable.targets[0].bone_target == names[0]
    assert key.vertex_group == names[0] and mask.vertex_group == names[0]
    assert orientation.owner_bone == "Голень.R"
    assert mapping.target_bone == "Голень.R" and mapping.owner_bone == names[0]
    assert all(skin.vertex_groups.get(n) for n in names)
    assert not any("Shin" in g.name for g in skin.vertex_groups)
    after = sorted((g.index, tuple(addon.vertex_group_weight_array(skin, g))) for g in skin.vertex_groups)
    assert before == after, "Renaming changed weights or group indices"
    addon.set_pair_vertex_group_mode(meta, rig, "META")
    assert key.vertex_group == names[0][len(addon.DEF_PREFIX):]
    rule.list_block_name = "Ankle.L"
    payload, entry = addon.pair_vertex_group_entry(skin, meta[addon.PAIR_UID_KEY])
    assert entry["subdivide_proxies"] == ["Ankle.L"]
    assert all(b["source"] == "Ankle.L" and "Голень" not in b["meta"] for b in entry["bindings"])
    assert skin.vertex_groups.get("Ankle.L")
    result = addon.set_pair_vertex_group_mode(meta, rig, "RIG")
    assert not result["conflicts"] and not result["warnings"], result
    assert all(skin.vertex_groups.get(n) for n in addon.rig_deform_segment_map(rig)["Ankle.L"])
    assert mask.vertex_group == addon.rig_deform_segment_map(rig)["Ankle.L"][0]
    # A destination collision must cancel before changing either bones or weights.
    skin.vertex_groups.new(name="DEF-Collision.001.L")
    rule.list_block_name = "Collision.L"
    assert meta.data.bones.get("Ankle.L") and not meta.data.bones.get("Collision.L")
    assert "Ankle.L" in addon.rig_deform_segment_map(rig)
    skin.vertex_groups.remove(skin.vertex_groups["DEF-Collision.001.L"])
    # Real generation paths, including fast rebuild, retain renamed skin groups.
    bpy.context.view_layer.objects.active = meta
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}
    assert "Ankle.L" in addon.rig_deform_segment_map(props.rig_object)
    assert all(skin.vertex_groups.get(n) for n in addon.rig_deform_segment_map(props.rig_object)["Ankle.L"])
    state = json.loads(skin[addon.MESH_SUBDIVIDE_WEIGHT_GROUPS_KEY])
    assert set(state) == {"Ankle.L"}
    # Non-subdivided groups and Edit/Pose list setters follow the same path.
    props.bone_rules[0].subdivide = 0
    bpy.context.view_layer.objects.active = meta
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}
    bpy.context.view_layer.objects.active = meta
    bpy.ops.object.mode_set(mode="EDIT")
    props.bone_rules[0].list_block_name = "Foot.L"
    assert meta.data.edit_bones.get("Foot.L") and skin.vertex_groups.get("DEF-Foot.L")
    bpy.ops.object.mode_set(mode="POSE")
    props.bone_rules[0].list_block_name = "Toe.L"
    assert meta.pose.bones.get("Toe.L") and skin.vertex_groups.get("DEF-Toe.L")
    bpy.ops.object.mode_set(mode="OBJECT")
    addon.unregister()
    print("RENAME_SKIN_SEGMENTS_SWITCH_GENERATE_REGENERATE_OK")


if __name__ == "__main__":
    main()
