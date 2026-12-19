"""Check Footy Little in memory without saving the scene."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import load_addon

addon = load_addon()
ctx = bpy.context
props = ctx.scene.shot_rig_props
meta = bpy.data.objects["META-Footy Little"]
rig = bpy.data.objects["RIG-Footy Little"]
addon.switch_to_object_mode(ctx)
addon.select_active(ctx, meta)
addon.switch_stored_rig_context(props, meta, rig)
points = [p for b in meta.data.bones for p in (b.head_local, b.tail_local)]
expected = 1.25 * max(max(a) - min(a) for a in list(zip(*points))[:2])
for fast, scale in [(True, 3.), (False, 4.), (True, 5.)]:
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    rig.pose.bones["Root"].custom_shape_scale_xyz = (scale,) * 3
    before = rig.data.as_pointer()
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
    rig = props.rig_object
    root = rig.pose.bones["Root"]
    xs = [v.co.x for v in root.custom_shape.data.vertices]
    width = (max(xs) - min(xs)) * root.custom_shape_scale_xyz.x
    if root.use_custom_shape_bone_size:
        width *= root.bone.length
    print("QA", fast, props.status_message, width, expected, root.bone.length, len(rig.data.bones))
    assert abs(width - expected) < 1e-5
    if fast:
        assert before == rig.data.as_pointer()
