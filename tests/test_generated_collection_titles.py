"""Generate publishes META folder titles; the fast path keeps built titles."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_generated_system_ui import RecordingLayout, load_addon, make_meta


class CollectionLayout(RecordingLayout):
    def _child(self):
        return CollectionLayout(self.calls)

    def prop(self, data, property_name, **kwargs):
        if property_name == "generated_ui_group_name":
            self.calls.append(("title", getattr(data, property_name)))
        super().prop(data, property_name, **kwargs)

    def operator(self, operator_id, **kwargs):
        operator = super().operator(operator_id, **kwargs)
        if operator_id == "shot_rig.toggle_local_collection":
            self.calls.append(("eye", operator))
        if operator_id == "shot_rig.toggle_generated_ui_block":
            self.calls.append(("block_eye", operator))
        return operator


def main():
    addon = load_addon()
    meta = make_meta()
    props = bpy.context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    try:
        for uid, parent, title in (("arms", "", "Arms"), ("hand", "arms", "Fingers")):
            folder = props.bone_rules.add()
            folder.is_collection_block = True
            folder.collection_uid = uid
            folder.parent_collection_uid = parent
            folder.collection_tree_migrated = True
            folder.collection_title = title
            addon.mark_rule_owner(folder, meta)
        rule = props.bone_rules.add()
        rule.bone_name = "Bone.001"
        rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
        rule.fk, rule.ik, rule.target = True, True, False
        rule.collection_tree_migrated = True
        rule.parent_collection_uid = "hand"
        addon.mark_rule_owner(rule, meta)
    finally:
        addon.IS_UPDATING_RULE_DEPENDENCIES = False

    def folder(uid):
        return next(rule for rule in props.bone_rules if rule.collection_uid == uid)

    def activate_meta():
        addon.switch_to_object_mode(bpy.context)
        addon.select_active(bpy.context, meta)

    def runtime_folder(uid):
        rows = json.loads(addon.runtime_rule_payload_from_rig(rig))["rules"]
        return next(row for row in rows if row["collection_uid"] == uid)

    folder("arms")["_generated_ui_group_name"] = "Frozen old title"
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}
    rig = props.rig_object
    assert folder("hand").generated_ui_group_name == "Fingers"
    assert folder("arms").generated_ui_group_name == "Arms"
    assert runtime_folder("hand")["generated_ui_group_name"] == ""
    folder("arms").generated_ui_group_name = "Arm controls"

    # Upgrade a rig built with the old cache and a stale, persisted UI label.
    cache = json.loads(rig[addon.FAST_RIG_CACHE_KEY])
    cache.pop("collection_titles")
    rig[addon.FAST_RIG_CACHE_KEY] = json.dumps(cache)
    activate_meta()
    folder("hand").generated_ui_built_collection_title = ""
    folder("hand")["_generated_ui_group_name"] = "Old legacy label"
    folder("hand").collection_title = "Hand"
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}
    assert folder("hand").collection_title == "Hand"
    assert folder("hand").generated_ui_group_name == "Old legacy label"
    assert folder("hand").generated_ui_built_collection_title == "Fingers"
    assert runtime_folder("hand")["collection_title"] == "Fingers"
    assert "Fingers" in rig.data.collections_all and "Hand" not in rig.data.collections_all

    activate_meta()
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}
    assert folder("hand").generated_ui_group_name == "Hand"
    assert folder("arms").generated_ui_group_name == "Arm controls"
    assert runtime_folder("hand")["collection_title"] == "Hand"
    assert rig.data.collections_all["Hand"].parent.name == "Arms"
    assert "Fingers" not in rig.data.collections_all

    # The modern draft title stays separate immediately, and through Regenerate.
    activate_meta()
    folder("hand").collection_title = "Palm"
    assert folder("hand").generated_ui_group_name == "Hand"
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}
    assert folder("hand").collection_title == "Palm"
    assert folder("hand").generated_ui_group_name == "Hand"
    assert runtime_folder("hand")["collection_title"] == "Hand"
    assert "Palm" not in rig.data.collections_all
    layout = CollectionLayout()
    addon.draw_generated_ui_tree(layout, bpy.context, props, rig)
    assert ("title", "Hand") in layout.calls
    assert [eye.collection_name for kind, eye in layout.calls if kind == "eye"].count("Hand") == 1
    eye, = [op for kind, op in layout.calls if kind == "block_eye" and op.block_kind == "SYSTEM"]
    for hidden in (True, False):
        assert bpy.ops.shot_rig.toggle_generated_ui_block(
            rule_index=eye.rule_index, block_kind=eye.block_kind) == {"FINISHED"}
        assert props.bone_rules[eye.rule_index].generated_ui_hidden == hidden
        assert rig.data.collections_all["Hand"].is_visible_effectively
        assert not folder("hand").generated_ui_group_hidden
    addon.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    assert folder("hand").collection_title == "Palm"
    assert folder("hand").generated_ui_group_name == "Hand"
    activate_meta()
    folder("hand").parent_collection_uid = ""
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"CANCELLED"}
    assert "Use Generate RIG" in props.status_message
    addon.unregister()
    print("GENERATE_PUBLISHES_COLLECTION_TITLES_FAST_REFRESH_PRESERVES_THEM")


if __name__ == "__main__":
    main()
