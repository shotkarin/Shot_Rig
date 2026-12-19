import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).parent))
from test_constraint_preservation import load_addon, make_meta
import bpy


class PreviewLayout:
    def __init__(self):
        self.operators = []
        self.properties = []
        self.buttons = []
        self.labels = []
        self.grid = None
        self.enabled = True

    def column(self, **_kwargs): return self
    def box(self): return self
    def split(self, **kwargs):
        self.split_options = kwargs
        return self
    def row(self, **_kwargs): return self
    def grid_flow(self, **kwargs):
        self.grid = kwargs
        return self
    def label(self, **kwargs): self.labels.append(kwargs)
    def prop(self, owner, path, **kwargs):
        self.properties.append((owner, path, kwargs.get('text', '')))
    def operator(self, operator_id, **kwargs):
        self.operators.append(operator_id)
        self.buttons.append((kwargs, self.enabled))
        return SimpleNamespace()

module = load_addon()
meta = make_meta()
props = bpy.context.scene.shot_rig_props
module.switch_stored_rig_context(props, meta_obj=meta)
legacy = meta.data.collections.new('Layer 1')
legacy.assign(meta.data.bones['RootControl'])
legacy.assign(meta.data.bones['ChildControl'])
custom = meta.data.collections.new('User Selection')
custom.assign(meta.data.bones['RootControl'])
meta.pose.bones['RootControl']['Hair Visibility'] = 0.25
module.IS_UPDATING_RULE_DEPENDENCIES = True
rule = props.bone_rules.add()
rule.bone_name = 'RootControl'
rule.bone_uid = module.ensure_unique_bone_uid(meta, meta.data.bones['RootControl'])
rule.enabled = True
rule.fk = True
rule.ik = False
rule.collection_group = 'Body'
rule.subcollection_group = 'Main'
module.IS_UPDATING_RULE_DEPENDENCIES = False
assert bpy.context.mode == 'OBJECT'
assert bpy.ops.shot_rig.generate() == {'FINISHED'}
rig = props.rig_object
assert bpy.context.mode == 'POSE'
assert module.SHOTRIG_OT_key_controls.poll(bpy.context)
module.switch_to_object_mode(bpy.context)
assert not module.SHOTRIG_OT_key_controls.poll(bpy.context)
assert not module.SHOTRIG_OT_move_generated_ui_block.poll(bpy.context)
assert not module.SHOTRIG_OT_select_generated_ui_block.poll(bpy.context)
assert not module.SHOTRIG_OT_toggle_generated_ui_block.poll(bpy.context)
bpy.ops.object.mode_set(mode='POSE')
assert module.SHOTRIG_OT_move_generated_ui_block.poll(bpy.context)
assert module.SHOTRIG_OT_select_generated_ui_block.poll(bpy.context)
assert module.SHOTRIG_OT_toggle_generated_ui_block.poll(bpy.context)
rule = props.bone_rules[0]
preview = PreviewLayout()
module.draw_generated_rig_object_preview(preview, props, rig)
assert preview.operators == []
assert any(path == '["Hair Visibility"]' for _owner, path, _text in preview.properties)
visibility = PreviewLayout()
module.draw_generated_rig_visibility(visibility, rig)
assert visibility.labels == [{'text': 'Visibility', 'icon': 'HIDE_OFF'}]
assert visibility.split_options == {'factor': 0.5, 'align': True}
assert visibility.grid == {'row_major': True, 'columns': 2, 'even_columns': True, 'align': True}
assert visibility.operators == ['shot_rig.toggle_global_visibility'] * 5
assert [button['text'] for button, _ in visibility.buttons] == [
    'Control', 'Deform', 'Tweak', 'BB', 'Hidden',
]
assert all(button['icon'] in {'HIDE_OFF', 'HIDE_ON'} for button, _ in visibility.buttons)
operator = module.SHOTRIG_OT_toggle_global_visibility
tooltips = [operator.description(bpy.context, SimpleNamespace(group=group))
            for group in ('CONTROLS', 'DEF', 'TWEAK', 'BB', 'HIDDEN')]
assert len(set(tooltips)) == 5 and all(tooltips)
assert 'Tweak' in tooltips[2] and 'B-Bone' in tooltips[3]
assert meta.data.collections_all['Main'].parent.name == 'Body'
assert meta.data.bones['ChildControl'] in list(meta.data.collections_all['Main'].bones)
assert meta.data.collections_all.get('Layer 1') is None
assert meta.data.collections_all.get('User Selection') is not None
module.switch_to_object_mode(bpy.context)
module.select_active(bpy.context, meta)
bpy.ops.object.mode_set(mode='EDIT')
temporary_layer = meta.data.collections.new('Layer 4')
temporary_layer.assign(meta.data.edit_bones['ChildControl'])
module.sync_meta_bone_collections(meta, props.bone_rules)
assert meta.data.collections_all.get('Layer 4') is None
bpy.ops.object.mode_set(mode='OBJECT')
module.select_active(bpy.context, rig)
bpy.ops.object.mode_set(mode='POSE')
bone, keys = module.custom_property_pose_bone_for_rule(rig, meta, rule)
assert 'Hair Visibility' in keys
probe = bpy.data.objects.new('DriverProbe', None)
bpy.context.collection.objects.link(probe)
curve = probe.driver_add('location', 0)
variable = curve.driver.variables.new()
variable.name = 'value'
variable.type = 'SINGLE_PROP'
variable.targets[0].id = rig
path = bone.path_from_id() + '["Hair Visibility"]'
variable.targets[0].data_path = path
curve.driver.expression = 'value'
rule.custom_properties_ui_name = 'Hair Controls'
assert bpy.ops.shot_rig.rename_property_label(
    rule_index=0, property_key='Hair Visibility', label='Show Hair'
) == {'FINISHED'}
assert module.custom_property_labels(rule)['Hair Visibility'] == 'Show Hair'
assert variable.targets[0].data_path == path
assert 'Show Hair' not in bone
for value in (0.25, 0.75):
    bone['Hair Visibility'] = value
    rig.update_tag()
    bpy.context.view_layer.update()
    assert abs(probe.evaluated_get(bpy.context.evaluated_depsgraph_get()).location.x - value) < 1e-6
module.save_bone_rules_to_meta(props, meta, force=True)
module.load_bone_rules_from_meta(props, meta)
assert props.bone_rules[0].custom_properties_ui_name == 'Hair Controls'
assert module.custom_property_labels(props.bone_rules[0])['Hair Visibility'] == 'Show Hair'
assert bpy.ops.shot_rig.generate() == {'FINISHED'}
assert props.bone_rules[0].custom_properties_ui_name == 'Hair Controls'
assert variable.targets[0].data_path == path
bone, keys = module.custom_property_pose_bone_for_rule(props.rig_object, meta, props.bone_rules[0])
assert module.custom_property_labels(props.bone_rules[0])['Hair Visibility'] == 'Show Hair'
for value in (0.4, 0.9):
    bone['Hair Visibility'] = value
    props.rig_object.update_tag()
    bpy.context.view_layer.update()
    assert abs(probe.evaluated_get(bpy.context.evaluated_depsgraph_get()).location.x - value) < 1e-6
module.unregister()
print('PROPERTY_LABELS_META_COLLECTIONS_OK')
