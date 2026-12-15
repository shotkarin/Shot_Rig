import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_subdivide_collision_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    return module


def make_meta():
    armature = bpy.data.armatures.new("META-Numeric_Data")
    meta = bpy.data.objects.new("META-Numeric", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parent = None
    points = (
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 0.0, 1.0), (0.2, 0.0, 2.0)),
        ((0.2, 0.0, 2.0), (0.1, 0.0, 3.0)),
    )
    for name, (head, tail) in zip(("Bone", "Bone.001", "Bone.002"), points):
        bone = armature.edit_bones.new(name)
        bone.head = head
        bone.tail = tail
        bone.parent = parent
        bone.use_connect = parent is not None
        parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def main():
    module = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = module.ensure_unique_bone_uid(meta, meta.data.bones["Bone"])
    rule.enabled = True
    rule.deform = True
    rule.subdivide = 2
    rule.bbone_segments = 4
    rule.tweak = True
    rule.bb_handles = True
    rule.target = False
    rule.fk = True
    rule.ik = True
    rule.spline_ik = True
    rule.spline_control_count = 3
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    assert abs(rule.bb_shape_uniform_scale - 1.0) < 1e-6

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Numeric",
        props.bone_rules,
    )

    # The extra segment of Bone must not steal the primary name belonging to
    # the real META bone Bone.001.
    assert "ORG-Bone_Sub.001" in rig.data.bones
    for source in ("Bone", "Bone.001", "Bone.002"):
        primary = rig.pose.bones[f"ORG-{source}"]
        fk = primary.constraints.get("FK Copy Transforms")
        ik = primary.constraints.get("IK Copy Transforms")
        assert fk is not None and fk.subtarget == f"FK-{source}"
        assert ik is not None
        rotation = primary.constraints.get("IK Rotation Blend")
        if rotation:
            assert rotation.subtarget == f"IK-{source}"
            # A separate position-only solve backs the smooth rotation blend.
            assert ik.subtarget != rotation.subtarget
            assert ik.subtarget == f"{module.MCH_IK_POSITION_PREFIX}{source}"
        else:
            assert ik.subtarget == f"IK-{source}"

    org_bones = [bone for bone in rig.data.bones if bone.name.startswith("ORG-")]
    def_bones = [bone for bone in rig.data.bones if bone.name.startswith("DEF-")]
    mch_bones = [
        bone for bone in rig.data.bones
        if bone.name.startswith("MCH-") and not bone.name.startswith(("MCH-STRETCH-", module.MCH_IK_POSITION_PREFIX))
        and not bone.get("shot_rig_tweak_interpolation", False)
    ]
    assert len(org_bones) == 9
    assert len(def_bones) == 9
    assert len(mch_bones) == 9, [bone.name for bone in mch_bones]
    assert len([bone for bone in rig.data.bones if bone.get("shot_rig_tweak_interpolation", False)]) == 18
    assert len([bone for bone in rig.data.bones if bone.get("shot_rig_tweak_aim", False)]) == 6
    assert len([bone for bone in rig.data.bones if bone.get("shot_rig_tweak_position", False)]) == 6
    assert len({bone.name for bone in org_bones}) == 9
    assert len({bone.name for bone in def_bones}) == 9
    assert len({bone.name for bone in mch_bones}) == 9

    # Every generated constraint subtarget must resolve to a real generated
    # bone. This catches silent Blender auto-renaming in every Subdivide layer.
    for pose_bone in rig.pose.bones:
        for constraint in pose_bone.constraints:
            if getattr(constraint, "target", None) != rig:
                continue
            subtarget = getattr(constraint, "subtarget", "")
            if subtarget:
                assert subtarget in rig.pose.bones, (
                    pose_bone.name,
                    constraint.name,
                    subtarget,
                )
            pole_subtarget = getattr(constraint, "pole_subtarget", "")
            if pole_subtarget:
                assert pole_subtarget in rig.pose.bones

    # All exact system states must preserve the generated rest pose.
    property_key = module.ik_fk_property_key(rule)
    for value in (0.0, 0.5, 1.0):
        rig[property_key] = value
        bpy.context.view_layer.update()
        module.IK_FK_VISIBILITY_CACHE.pop(rig.as_pointer(), None)
        module.update_ik_fk_collection_visibility(rig)
        expected_visibility = {
            0.0: (True, False, False),
            0.5: (False, True, False),
            1.0: (False, False, True),
        }[value]
        visibility_bones = (
            ("FK-Bone",),
            (
                "IK-Bone_Parent",
                "CTRL-Bone_PoleTarget",
                "IK-Bone.002_Target",
            ),
            tuple(
                name for name in rig.data.bones.keys()
                if name.startswith("SPL-Bone")
            ),
        )
        for names, visible in zip(visibility_bones, expected_visibility):
            assert names
            assert all(module.generated_control_bone_is_visible(rig.data.bones[name]) == visible for name in names), (
                value,
                names,
                visible,
            )
        errors = []
        for bone in org_bones:
            pose_bone = rig.pose.bones[bone.name]
            errors.extend((
                (pose_bone.head - bone.head_local).length,
                (pose_bone.tail - bone.tail_local).length,
            ))
        assert max(errors) < 0.001, (value, max(errors))

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule.tweak = False
    rule.bb_handles = True
    rule.bbone_segments = 4
    module.IS_UPDATING_RULE_DEPENDENCIES = False
    rig_without_tweak = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-BB-Without-Tweak",
        props.bone_rules,
    )
    bb_bones = [
        bone for bone in rig_without_tweak.data.bones
        if bone.name.startswith((module.BBSH_PREFIX, module.BBEH_PREFIX))
    ]
    assert len(bb_bones) == 18
    assert not any(
        bone.name.startswith((
            module.TWEAK_START_PREFIX,
            module.TWEAK_END_PREFIX,
            module.TWEAK_MERGED_PREFIX,
        ))
        for bone in rig_without_tweak.data.bones
    )
    for def_bone in (
        bone for bone in rig_without_tweak.data.bones
        if bone.name.startswith(module.DEF_PREFIX)
    ):
        assert def_bone.bbone_custom_handle_start is not None
        assert def_bone.bbone_custom_handle_end is not None
    assert all(
        not rig_without_tweak.pose.bones[bone.name].constraints
        for bone in bb_bones
    )

    rig = rig_without_tweak
    module.IS_SWITCHING_RIG_CONTEXT = True
    props.rig_object = rig
    module.IS_SWITCHING_RIG_CONTEXT = False
    module.set_ik_fk_value(bpy.context, rule, 0.0)
    assert module.generated_control_bone_is_visible(rig.data.bones["FK-Bone"])
    for name in ("IK-Bone_Parent", "CTRL-Bone_PoleTarget", "IK-Bone.002_Target"):
        assert not module.generated_control_bone_is_visible(rig.data.bones[name])
    assert all(
        not module.generated_control_bone_is_visible(bone)
        for bone in rig.data.bones
        if bone.name.startswith("SPL-Bone")
    )

    module.unregister()
    print("SUBDIVIDE_NAME_COLLISIONS_OK")


if __name__ == "__main__":
    main()
