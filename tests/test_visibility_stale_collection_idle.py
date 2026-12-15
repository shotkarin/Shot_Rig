"""A stale runtime collection name must not tag an unchanged rig for evaluation."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta
import bpy

addon = load_addon()
rig = make_meta()
fk = rig.data.collections.new('FK-Test')
ik = rig.data.collections.new('IK-Test')
fk.assign(rig.data.bones['Bone.001'])
ik.assign(rig.data.bones['Bone.002'])
prefix = 'shot_rig_visibility_probe_'
rig[prefix+'blend'] = 'blend_probe'
rig[prefix+'fk'] = 'FK-Test\nFK-LegacyMissing'
rig[prefix+'ik'] = 'IK-Test'
rig[prefix+'fk_bones'] = 'Bone.001'
rig[prefix+'ik_bones'] = 'Bone.002'
rig['blend_probe'] = 0.0
addon.update_ik_fk_collection_visibility(rig)
bpy.context.view_layer.update()
updates = []
def probe(_scene, graph):
    updates.extend(update.id.name for update in graph.updates)
bpy.app.handlers.depsgraph_update_post.append(probe)
try:
    for _ in range(4):
        addon.update_ik_fk_collection_visibility(rig)
        addon.set_bone_collection_visible(fk, True)
        bpy.context.view_layer.update()
    assert not updates, updates
    assert addon.IK_FK_VISIBILITY_CACHE[rig.as_pointer()]['expected_collections']['FK-LegacyMissing'] is None
    rig['blend_probe'] = 1.0
    addon.update_ik_fk_collection_visibility(rig)
    assert not fk.is_visible and ik.is_visible
    recreated = rig.data.collections.new('FK-LegacyMissing')
    assert recreated.is_visible
    addon.update_ik_fk_collection_visibility(rig)
    assert not recreated.is_visible
    recreated.is_visible = True
    addon.update_ik_fk_collection_visibility(rig)
    assert not recreated.is_visible
    bpy.context.view_layer.update()
    updates.clear()
    addon.update_ik_fk_collection_visibility(rig)
    bpy.context.view_layer.update()
    assert not updates, updates
finally:
    bpy.app.handlers.depsgraph_update_post.remove(probe)
    addon.unregister()
print('STALE_COLLECTION_NO_IDLE_DEPSGRAPH_AND_VISIBILITY_REPAIR_OK')
