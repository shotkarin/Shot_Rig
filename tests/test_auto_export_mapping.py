"""Native Auto Retarget coverage, without production assets."""
import sys
from pathlib import Path
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon
from test_three_system_visibility import make_chain

addon = load_addon()
ctx = bpy.context
props = ctx.scene.shot_rig_props
meta = make_chain()
addon.switch_stored_rig_context(props, meta_obj=meta)
for side in ("L", "R"):
    rule = props.bone_rules.add()
    rule.bone_name = "Upper." + side
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.include_children = rule.enabled = rule.deform = rule.tweak = True
    rule.fk = rule.ik = True
    rule.subdivide = 1
assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object
keys = [addon.ik_fk_property_key(rule) for rule in props.bone_rules]
addon.switch_to_object_mode(ctx)
target = addon.prepare_export_rig(ctx, rig, 1, 4, include_meshes=False).armature
addon.select_active(ctx, rig)
rig.shot_rig_retarget_target = target
segments = addon.rig_deform_segment_map(rig)
assert all(len(chain) == 2 for chain in segments.values())
assert len(addon.export_targets(rig, target)) == 6
manual = rig.shot_rig_retarget_rules.add()
manual.owner_bone, manual.target_bone = "FK-Upper.L", segments["End.R"][0]
manual.enabled = manual.bake_scale = False
manual.influence = .25
for key in keys:
    rig[key] = 1.
rig.keyframe_insert(addon.id_property_data_path(keys[0]), frame=1)
ctx.scene.frame_set(1)
assert bpy.ops.shot_rig.auto_retarget_rules() == {"FINISHED"}
assert rig[keys[0]] == 1. and rig[keys[1]] == 0.
assert "Switch animated chains" in rig.shot_rig_retarget_status_message
assert bpy.ops.shot_rig.auto_retarget_rules() == {"FINISHED"}
rules = rig.shot_rig_retarget_rules
assert len(rules) == 6
assert not rules[0].enabled and rules[0].influence == .25 and not rules[0].bake_scale
assert rules[0].target_bone == segments["End.R"][0]
assert all(r.bake_location and r.bake_rotation and r.bake_scale for r in list(rules)[1:])
assert all(r.target_bone == segments[r.owner_bone[3:]][0] for r in list(rules)[1:])
target.data.bones[segments["End.L"][-1]].name = "DEF-Missing"
assert "End.L" not in addon.export_targets(rig, target)
assert "Root" not in target.data.bones
addon.select_active(ctx, target)
bpy.ops.object.mode_set(mode="EDIT")
edit = target.data.edit_bones
root = edit.new("Root")
root.tail = (0, 0, 1)
for bone in edit:
    if bone != root and not bone.parent:
        bone.parent = root
bpy.ops.object.mode_set(mode="OBJECT")
assert len(addon.export_targets(rig, target)) == 5  # Legacy static Root.
target.data.bones["Root"].name = "Other"
assert addon.export_targets(rig, target) is None
addon.select_active(ctx, target)
bpy.ops.object.mode_set(mode="EDIT")
target.data.edit_bones.remove(target.data.edit_bones["Other"])
bpy.ops.object.mode_set(mode="OBJECT")
assert len(addon.export_targets(rig, target)) == 5
addon.unregister()
print("AUTO_EXPORT_MANUAL_KEYED_SUBDIVIDE_OK")
