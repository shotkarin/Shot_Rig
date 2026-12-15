import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_switch_direction_proxy_test",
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


def main():
    module = load_addon()
    armature = bpy.data.armatures.new("META-SD_Data")
    meta = bpy.data.objects.new("META-SD", armature)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    previous = None
    for index, name in enumerate(("A", "B", "Hips")):
        bone = armature.edit_bones.new(name)
        bone.head = (0.0, 0.0, float(index))
        bone.tail = (0.0, 0.0, float(index + 1))
        bone.parent = previous
        previous = bone
    bpy.ops.object.mode_set(mode="OBJECT")

    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    module.ensure_widget_collection(bpy.context.scene)
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    rule = props.bone_rules.add()
    rule.bone_name = "Hips"
    rule.bone_uid = module.ensure_unique_bone_uid(meta, armature.bones["Hips"])
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    rule.switch_direction = True
    rule.target = False
    rule.ik = False
    rule.spline_ik = False
    rule.tweak = False
    rule.shape_collection = module.WGT_COLLECTION_NAME
    rule.fk_shape_object = "WGT-Circle"
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-SD",
        props.bone_rules,
    )

    for source_name in ("A", "B", "Hips"):
        assert f"FK-{source_name}" in rig.data.bones
    assert "MCH-Hips_SD" in rig.data.bones
    assert "FK-Hips" in rig.data.bones
    assert "CTRL-Hips_Parent" in rig.data.bones
    hierarchy = {
        name: (bone.parent.name if bone.parent else "")
        for name, bone in rig.data.bones.items()
        if name.startswith(("FK-", "MCH-Hips_SD"))
    }
    assert hierarchy["FK-A"] == "FK-B", hierarchy
    assert hierarchy["FK-B"] == "FK-Hips", hierarchy
    assert hierarchy["FK-Hips"] == "MCH-Hips_SD", hierarchy
    assert hierarchy["MCH-Hips_SD"] == "CTRL-Hips_Parent", hierarchy

    proxy_pose = rig.pose.bones["MCH-Hips_SD"]
    switched_pose = rig.pose.bones["FK-Hips"]
    assert proxy_pose.custom_shape is None
    assert switched_pose.custom_shape is not None
    assert abs(
        switched_pose.custom_shape_translation.y
        - switched_pose.length * 0.5
    ) < 1e-6
    assert any(
        collection.name.startswith("Hidden (MCH")
        for collection in rig.data.bones["MCH-Hips_SD"].collections
    )

    meta_bone = meta.data.bones["Hips"]
    target_parent = rig.data.bones["CTRL-Hips_Parent"]
    proxy = rig.data.bones["MCH-Hips_SD"]
    switched = rig.data.bones["FK-Hips"]
    source_vector = meta_bone.tail_local - meta_bone.head_local
    assert (target_parent.head_local - meta_bone.tail_local).length < 1e-6
    assert (
        target_parent.tail_local
        - (meta_bone.tail_local + source_vector)
    ).length < 1e-6
    assert (
        target_parent.vector.normalized() - source_vector.normalized()
    ).length < 1e-6
    assert max(
        abs(
            target_parent.matrix_local[row][column]
            - meta_bone.matrix_local[row][column]
        )
        for row in range(3)
        for column in range(3)
    ) < 1e-6
    assert (proxy.head_local - meta_bone.head_local).length < 1e-6
    assert (proxy.tail_local - meta_bone.tail_local).length < 1e-6
    assert (switched.head_local - meta_bone.tail_local).length < 1e-6
    assert (switched.tail_local - meta_bone.head_local).length < 1e-6

    assert module.animation_target_name(
        next(spec for spec in module.collect_meta_bones(
            bpy.context, meta, props.bone_rules
        ) if spec["source_name"] == "Hips"),
        {},
    ) == "FK-Hips"

    module.unregister()
    print("SWITCH_DIRECTION_PROXY_OK")


if __name__ == "__main__":
    main()
