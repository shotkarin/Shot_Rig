"""Draw native Bone Block properties without discarding hidden shape settings."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import RecordingLayout, load_addon, make_meta
import bpy

addon = load_addon()
try:
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    addon.ensure_widget_collection(bpy.context.scene)
    rule = props.bone_rules.add()
    rule.bone_name = 'Bone.001'
    rule.shape_collection = addon.WGT_COLLECTION_NAME
    rule.shapes_collapsed = False
    rule.fk_shape_object = 'WGT-Circle'
    rule.fk_shape_uniform_scale = .73
    rule.fk_shape_color = 'CUSTOM'

    def visible_rows(*expected):
        layout = RecordingLayout()
        addon.draw_active_bone_rule(layout, bpy.context, props, rule)
        fields = [name for kind, name in layout.calls if kind == 'prop']
        assert [name for name in fields if name.endswith('_shape_object')] == [
            f'{kind}_shape_object' for kind in expected], fields
        assert ('shape_collection' in fields) == bool(expected)
        assert ('smooth_bb_angle' in fields) == (rule.deform and rule.bbone_segments > 1)
        assert 'bb_handles' not in fields
        assert fields.index('spline_ik') < fields.index('keep_rig_overrides') < fields.index('shapes_collapsed')
        assert 'keep_rig_relations' not in fields and 'snap_shared_rotation' not in fields
        assert ('keep_rig_weights' in fields) == rule.keep_rig_overrides
        assert ('fk_shape_color_normal' in fields) == ('fk' in expected)

    def features(**values):
        addon.IS_UPDATING_RULE_DEPENDENCIES = True
        try:
            for name, default in dict(fk=False, ik=False, spline_ik=False, target=False,
                                      deform=False, tweak=False, smooth_bb_angle=False,
                                      bbone_segments=1).items():
                setattr(rule, name, values.get(name, default))
        finally:
            addon.IS_UPDATING_RULE_DEPENDENCIES = False

    features(target=True)
    visible_rows('tgt')
    features(fk=True, ik=True, spline_ik=True)
    visible_rows('fk', 'ik', 'spl')
    features(deform=True, tweak=True)
    visible_rows('tweak')
    rule.bbone_segments = 4
    visible_rows('tweak', 'bb')
    rule.smooth_bb_angle = True
    visible_rows('tweak', 'bb')
    rule.deform = False
    visible_rows('tweak')
    features(fk=True, deform=True, tweak=True, bbone_segments=4)
    rule.target = True
    visible_rows('tweak', 'bb', 'tgt')
    rule.target = False
    visible_rows('fk', 'tweak', 'bb')
    assert rule.fk_shape_object == 'WGT-Circle'
    assert abs(rule.fk_shape_uniform_scale - .73) < 1e-6
    assert rule.fk_shape_color == 'CUSTOM'
    rule.shapes_collapsed = True
    visible_rows()
finally:
    addon.unregister()
print('BONE_SHAPE_ROWS_FOLLOW_FLAGS_AND_PRESERVE_SETTINGS_OK')
