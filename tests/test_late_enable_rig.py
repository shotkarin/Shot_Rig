"""Only save the synthetic rig. Enable the add-on after loading the saved file."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta, RecordingLayout


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone.001"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk = rule.ik = rule.spline_ik = rule.tweak = rule.deform = True
    rule.spline_control_count = 2
    rule.spl_shape_uniform_scale = 1.4
    rule.spl_shape_rotation = (0, 0, 0)
    rule.spl_shape_color = "THEME05"
    rule.tgt_shape_color = "THEME12"
    addon.save_bone_rules_to_meta(props, meta, force=True)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    props.messages_collapsed = True
    rig.shot_rig_retarget_only_selected = True
    mapping = rig.shot_rig_retarget_rules.add()
    mapping.uid = "persist"
    mapping.owner_bone = "FK-Bone.001"
    mapping.influence = .42
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, rig)
    bpy.ops.object.mode_set(mode="POSE")

    def snapshot():
        p = ctx.scene.shot_rig_props
        r = p.rig_object
        assert p.meta_object and r == ctx.object and len(p.bone_rules) == 1
        q = p.bone_rules[0]
        assert q.spl_shape_color == "THEME05" and q.tgt_shape_color == "THEME12"
        assert abs(q.spl_shape_uniform_scale - 1.4) < 1e-5 and not any(q.spl_shape_rotation)
        assert r.shot_rig_retarget_only_selected
        entry = r.shot_rig_retarget_rules[0]
        assert entry.uid == "persist" and abs(entry.influence - .42) < 1e-6
        layout = RecordingLayout()
        addon.SHOTRIG_PT_main.draw(SimpleNamespace(layout=layout), ctx)
        assert layout.calls.count(("operator", "shot_rig.set_chain_system")) == 3, layout.calls
        return (addon.serialize_bone_rule_storage(q), addon.runtime_rule_payload_from_rig(r),
                layout.calls)

    expected = snapshot()
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "synthetic.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False, relative_remap=False)
        addon.unregister()
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        assert not hasattr(ctx.scene, "shot_rig_props")
        for save_disabled in (False, True):
            if save_disabled:
                path = str(Path(folder) / "disabled.blend")
                bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False, relative_remap=False)
                bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
            addon.register()
            assert addon.shot_rig_post_register_initialize() is None
            addon.shot_rig_context_sync_timer()
            actual = snapshot()
            assert actual == expected, [k for k in expected[0] if expected[0][k] != actual[0].get(k)]
            addon.unregister()
    print("LATE_ENABLE_RIG_OK")


if __name__ == "__main__":
    main()
