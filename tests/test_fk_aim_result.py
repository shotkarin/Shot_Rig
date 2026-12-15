"""FK Dynamics follows FK only, without dependencies on the ORG output."""
from pathlib import Path
import sys
import tempfile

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
    rule.fk = rule.damped_track = True
    rule.damped_track_influence = 1.
    rule.bbone_segments = 5
    rule.smooth_bb_angle = True
    rule.subdivide = 1
    if side == "L":
        rule.ik = rule.spline_ik = True
    else:
        rule.switch_direction = True
        rule.keep_rig_overrides = rule.keep_rig_constraints = True

assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
rig = props.rig_object
bones = rig.pose.bones
switch = addon.ik_fk_property_key(props.bone_rules[0])
aims = {b.name:c.subtarget for b in bones for c in b.constraints if c.name == addon.FK_DYNAMICS_CONSTRAINT}
print("QA aim", aims, flush=True)
assert len(aims) == 6 and aims["ORG-Upper.L"] == "MCH-DYN-Upper.L"
assert all(not b.name.startswith("FK-") for b in bones if any(c.type == "DAMPED_TRACK" for c in b.constraints))
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "dependencies.dot"
    ctx.evaluated_depsgraph_get().debug_relations_graphviz(filepath=str(path))
    assert 'color="red4"' not in path.read_text(encoding="utf-8")


def pose(blend, amount):
    rig[switch] = blend
    bones["FK-Upper.L"].rotation_mode = "XYZ"
    bones["FK-Upper.L"].rotation_euler.z = amount
    rig.update_tag()
    ctx.view_layer.update()
    result = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
    return result["ORG-Upper.L"].tail.copy()


for blend in (0., .5, 1.):
    delta = (pose(blend, 0.) - pose(blend, .25)).length
    print("QA influence", blend, delta, flush=True)
    assert delta > .01 if blend == 0. else delta < 1e-5
pose(.5, 0.)
addon.switch_to_object_mode(ctx)
addon.select_active(ctx, rig)
bpy.ops.object.mode_set(mode="POSE")
assert bpy.ops.shot_rig.snap_ik_fk(rule_index=0, direction="IK_TO_FK") == {"FINISHED"}, props.status_message
assert not bones["ORG-Upper.L"].constraints[addon.FK_DYNAMICS_CONSTRAINT].mute
addon.switch_to_object_mode(ctx)
addon.select_active(ctx, meta)
assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
addon.unregister()
print("FK_DYNAMICS_MODES_SNAP_REFRESH_OK")
