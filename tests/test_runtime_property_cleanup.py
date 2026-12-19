import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_runtime_property_cleanup_test",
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


def add_rule(props, name, *, fk=False, ik=False, spline_ik=False, target=False):
    rule = props.bone_rules.add()
    rule.bone_name = name
    rule.rig_chain_name = name
    rule.enabled = True
    rule.fk = fk
    rule.ik = ik
    rule.spline_ik = spline_ik
    rule.target = target
    rule.stretch_ik = True
    return rule


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props
    armature = bpy.data.armatures.new("RIG-PropertyCleanup_Data")
    rig = bpy.data.objects.new("RIG-PropertyCleanup", armature)
    bpy.context.scene.collection.objects.link(rig)

    module.IS_UPDATING_RULE_DEPENDENCIES = True
    fk_only = add_rule(props, "FK_Only", fk=True)
    ik_only = add_rule(props, "IK_Only", ik=True)
    mixed = add_rule(props, "Mixed", fk=True, ik=True)
    target = add_rule(props, "Target", target=True)
    mixed.rig_chain_property_name = mixed.rig_chain_name
    mixed.rig_chain_name = "IK_Only"  # Display name must not take over a neighbouring IK channel.
    module.IS_UPDATING_RULE_DEPENDENCIES = False

    for rule in (fk_only, ik_only, mixed, target):
        rig[module.ik_fk_property_key(rule)] = 0.5
        rig[module.stretch_property_key(rule)] = True
        rig.keyframe_insert(
            data_path=module.id_property_data_path(
                module.ik_fk_property_key(rule)
            ),
            frame=1,
            group=module.ik_fk_property_key(rule),
        )
        rig.keyframe_insert(
            data_path=module.id_property_data_path(
                module.stretch_property_key(rule)
            ),
            frame=1,
            group=module.stretch_property_key(rule),
        )

    module.migrate_shot_rig_system_property_channels(
        rig,
        props.bone_rules,
    )

    assert module.ik_fk_property_key(fk_only) not in rig
    assert module.stretch_property_key(fk_only) not in rig
    assert module.ik_fk_property_key(ik_only) not in rig
    assert module.stretch_property_key(ik_only) in rig
    assert module.ik_fk_property_key(mixed) in rig
    assert module.stretch_property_key(mixed) in rig
    assert module.ik_fk_property_key(target) not in rig
    assert module.stretch_property_key(target) not in rig

    action = rig.animation_data.action
    slot = rig.animation_data.action_slot
    animated_paths = {
        fcurve.data_path
        for fcurves in module.iter_action_fcurve_collections(action, slot)
        for fcurve in fcurves
    }
    assert module.id_property_data_path(
        module.ik_fk_property_key(fk_only)
    ) not in animated_paths
    assert module.id_property_data_path(
        module.stretch_property_key(fk_only)
    ) not in animated_paths
    assert module.id_property_data_path(
        module.stretch_property_key(ik_only)
    ) in animated_paths
    assert module.id_property_data_path(
        module.ik_fk_property_key(mixed)
    ) in animated_paths
    assert module.id_property_data_path(
        module.stretch_property_key(mixed)
    ) in animated_paths
    assert module.id_property_data_path(
        module.ik_fk_property_key(target)
    ) not in animated_paths
    assert module.id_property_data_path(
        module.stretch_property_key(target)
    ) not in animated_paths

    module.save_runtime_rules_to_rig(rig, props.bone_rules)
    assert module.stretch_property_key(fk_only) not in rig
    assert module.stretch_property_key(target) not in rig
    assert module.stretch_property_key(ik_only) in rig
    assert module.stretch_property_key(mixed) in rig

    module.unregister()
    print("RUNTIME_PROPERTY_CLEANUP_TEST_OK")


if __name__ == "__main__":
    main()
