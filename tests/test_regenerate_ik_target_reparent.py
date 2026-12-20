"""Fast Regenerate accepts only a generated IK target's manual reparenting."""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import load_addon, make_meta


def main():
    addon = load_addon()
    context = bpy.context
    meta = make_meta()
    bpy.ops.object.mode_set(mode="EDIT")
    pivot = meta.data.edit_bones.new("FootRoll_Center.L")
    pivot.head = (1, 0, 0)
    pivot.tail = (1, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    props = context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    chain = props.bone_rules.add()
    chain.bone_name = "Bone.001"
    chain.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[chain.bone_name])
    chain.fk = chain.ik = True
    chain.preserve_generated_shapes = True
    pivot_rule = props.bone_rules.add()
    pivot_rule.bone_name = "FootRoll_Center.L"
    pivot_rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[pivot_rule.bone_name])
    pivot_rule.target = True
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    rig = props.rig_object
    target_name, parent_name = "IK-Bone.003_Target", "CTRL-FootRoll_Center.L"

    def edit(change):
        addon.switch_to_object_mode(context)
        addon.select_active(context, rig)
        bpy.ops.object.mode_set(mode="EDIT")
        change(rig.data.edit_bones)
        bpy.ops.object.mode_set(mode="OBJECT")

    def reparent(name, parent):
        def change(bones):
            bones[name].use_connect = False
            bones[name].parent = bones[parent]
        edit(change)

    def regenerate(expected, *, expected_parent=parent_name, error="Rig structure changed"):
        addon.switch_to_object_mode(context)
        addon.select_active(context, meta)
        result = bpy.ops.shot_rig.generate(reuse_ik_angles=True)
        assert result == {expected}, props.status_message
        if expected == "CANCELLED":
            assert error in props.status_message
        else:
            assert props.rig_object == rig
            assert rig.data.bones[target_name].parent.name == expected_parent
            assert rig.get("shot_rig_ik_cache_calculated") == 0

    reparent(target_name, parent_name)
    # Keep testing the legacy fast path before a full migration.
    assert chain.snap_migrated
    regenerate("CANCELLED", error="IK Target Setup")
    chain.snap_migrated = False
    target = rig.data.bones[target_name]
    key = addon.ik_fk_property_key(chain)
    rig[key] = 1.0
    addon.update_ik_fk_collection_visibility(rig)
    helper = rig.data.collections.new("Foot Roll Helpers")
    helper.is_visible = False
    for collection in tuple(target.collections):
        collection.unassign(target)
    helper.assign(target)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Fast Regenerate entered the full build pipeline")

    addon.iter_build_rig_from_meta = forbidden
    addon.iter_calibrate_ik_pole_angle = forbidden
    addon.redistribute_subdivide_weights = forbidden
    regenerate("FINISHED")
    assert tuple(target.collections) == (helper,)
    chain.preserve_generated_shapes = False
    regenerate("CANCELLED", error="Use Generate RIG to restore the IK target parent")
    assert tuple(target.collections) == (helper,)  # no partial updates
    reparent(target_name, "Root")
    regenerate("FINISHED", expected_parent="Root")
    assert helper.name not in target.collections
    chain.preserve_generated_shapes = True
    reparent(target_name, parent_name)

    fk_name = "FK-Bone.001"
    fk_parent = rig.data.bones[fk_name].parent.name
    reparent(fk_name, parent_name)
    regenerate("CANCELLED")  # a different bone's parent cannot change
    reparent(fk_name, fk_parent)
    regenerate("FINISHED")
    edit(lambda bones: setattr(bones[target_name], "length", bones[target_name].length + 0.1))
    regenerate("CANCELLED")  # same count and parent, but changed rest geometry

    addon.unregister()
    print("FAST_REGENERATE_PRESERVES_MANUAL_IK_TARGET_PARENT_AND_REJECTS_OTHER_EDITS")


if __name__ == "__main__":
    main()
