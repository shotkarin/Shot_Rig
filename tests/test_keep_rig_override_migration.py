"""Old checkboxes migrate without turning on additional protections."""

import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_multi_bone_block_selection import make_armature
from test_regeneration_preservation import load_addon


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_armature("META-Keep-Overrides")
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)

    fields = ("keep_rig_overrides", "keep_rig_constraints", "keep_rig_shapes", "keep_rig_relations")
    old = ("preserve_generated_constraints", "preserve_generated_shapes")

    def choices(rule, weights=False):
        assert rule.keep_rig_weights == weights
        return tuple(getattr(rule, field) for field in fields)

    defaults = (False, True, True, True)
    mixed = (True, True, False, False)
    presets = (
        ((False, False), defaults),
        ((True, False), mixed),
        ((False, True), (True, False, True, True)),
        ((True, True), (True, True, True, True)),
    )
    for (constraints, shapes), expected in presets:
        legacy = dict(zip(old, (constraints, shapes)))
        payload = {"bone_name": "A", **legacy}
        assert addon.load_bone_rules_from_payload(props, json.dumps({"rules": [payload]}), owner_meta=meta) == 1
        assert choices(props.bone_rules[0]) == expected

        # These are the raw RNA ID properties in a scene saved by the old addon.
        raw = props.bone_rules.add()
        assert choices(raw, weights=True) == defaults
        for field in old:
            raw[field] = legacy[field]
        assert choices(raw) == expected
        canonical = addon.serialize_bone_rule_storage(raw)
        assert not any(field in canonical for field in old)
        assert tuple(canonical[field] for field in fields) == expected

        # An older clipboard or a mirror paste is normalized the same way.
        addon.apply_bone_rule_values(raw, payload, "A", "B", meta)
        assert choices(raw) == expected

    rule = props.bone_rules[0]
    rule.keep_rig_constraints = True
    rule.keep_rig_shapes = rule.keep_rig_relations = False
    rule.keep_rig_overrides = False
    assert not addon.keeps_rig_override(rule, "constraints")
    clip = addon.serialize_bone_rule(rule)
    assert not any(field in clip for field in old)
    fresh = props.bone_rules[1]
    addon.apply_bone_rule_values(fresh, clip, "A", "B", meta)
    assert choices(fresh) == (False, True, False, False)
    fresh.keep_rig_overrides = True
    assert choices(fresh) == mixed
    # A previous version did not record Weights in some saved/copied blocks.
    fresh.keep_rig_weights = True
    addon.apply_bone_rule_values(fresh, {"keep_rig_overrides": True}, "A", "B", meta)
    assert not fresh.keep_rig_weights
    fresh.keep_rig_weights = True
    payload = addon.serialize_bone_rule_storage(fresh)
    assert payload["keep_rig_weights"] is True
    assert addon.load_bone_rules_from_payload(props, json.dumps({"rules": [payload]}), owner_meta=meta) == 1
    rule, = props.bone_rules
    assert addon.keeps_rig_override(rule, "weights")
    rule.keep_rig_overrides = False
    assert rule.keep_rig_weights and not addon.keeps_rig_override(rule, "weights")
    fresh = props.bone_rules.add()
    fresh.keep_rig_overrides = True
    assert addon.keeps_rig_override(fresh, "weights")
    saved_raw = props.bone_rules.add()
    saved_raw["keep_rig_overrides"] = True
    assert not addon.keeps_rig_override(saved_raw, "weights")
    addon.unregister()
    print("KEEP_RIG_OVERRIDE_MIGRATION_OK")


if __name__ == "__main__":
    main()
