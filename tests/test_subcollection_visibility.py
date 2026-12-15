import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_subcollection_visibility_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    return module


def main():
    module = load_addon()
    data = bpy.data.armatures.new("META-Subcollection_Data")
    meta = bpy.data.objects.new("META-Subcollection", data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.context.view_layer.objects.active = meta
    meta.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for side_index, side in enumerate(("L", "R")):
        parent = None
        for index, part in enumerate(("Upper", "Lower", "End")):
            bone = data.edit_bones.new(f"{part}.{side}")
            x = float(side_index) * 2.0
            bone.head = (x, 0.15 * max(index - 1, 0), float(index))
            bone.tail = (x, 0.15 * index, float(index + 1))
            bone.parent = parent
            bone.use_connect = parent is not None
            parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")

    props = bpy.context.scene.shot_rig_props
    props.meta_object = meta
    rules = {}
    module.IS_UPDATING_RULE_DEPENDENCIES = True
    for side in ("L", "R"):
        bone_name = f"Upper.{side}"
        rule = props.bone_rules.add()
        rule.bone_name = bone_name
        rule.bone_uid = module.ensure_unique_bone_uid(
            meta,
            data.bones[bone_name],
        )
        rule.rig_chain_name = f"Finger.{side}"
        rule.collection_group = "Finger"
        rule.subcollection_group = f"Finger.{side}"
        rule.enabled = True
        rule.deform = False
        rule.tweak = False
        rule.fk = True
        rule.ik = True
        rules[side] = rule

    module.IS_UPDATING_RULE_DEPENDENCIES = False
    module.migrate_collection_blocks(meta, props.bone_rules)
    rules = {side: next(rule for rule in props.bone_rules if rule.bone_name == f"Upper.{side}")
             for side in ("L", "R")}
    rig = module.build_rig_from_meta(
        bpy.context,
        meta,
        "RIG-Subcollection",
        props.bone_rules,
    )
    parent = module.find_bone_collection(rig.data, "Finger")
    assert parent is not None
    for side in ("L", "R"):
        subgroup = module.find_bone_collection(rig.data, f"Finger.{side}")
        assert subgroup is not None, side
        assert subgroup.parent == parent, (side, subgroup.parent)
        for prefix in ("FK", "IK"):
            collection = module.find_bone_collection(
                rig.data,
                f"{prefix}-Finger.{side}",
            )
            assert collection is not None, (prefix, side)
            assert collection.parent == subgroup, (prefix, side, collection.parent)

    module.set_factor_id_property(
        rig,
        module.ik_fk_property_key(rules["L"]),
        1.0,
    )
    module.set_factor_id_property(
        rig,
        module.ik_fk_property_key(rules["R"]),
        0.0,
    )
    module.update_ik_fk_collection_visibility(rig)
    assert not module.bone_collection_is_visible(
        module.find_bone_collection(rig.data, "FK-Finger.L")
    )
    assert module.bone_collection_is_visible(
        module.find_bone_collection(rig.data, "IK-Finger.L")
    )
    assert module.bone_collection_is_visible(
        module.find_bone_collection(rig.data, "FK-Finger.R")
    )
    assert not module.bone_collection_is_visible(
        module.find_bone_collection(rig.data, "IK-Finger.R")
    )

    # If several sliders share the same system collection, its collection
    # must remain visible for either chain while each chain's bones still obey
    # only its own blend value.
    visibility_prefixes = {}
    for side in ("L", "R"):
        property_key = module.ik_fk_property_key(rules[side])
        visibility_prefixes[side] = next(
            str(key)[:-len("_blend")]
            for key in rig.keys()
            if str(key).startswith("shot_rig_visibility_")
            and str(key).endswith("_blend")
            and str(rig.get(key, "")) == property_key
        )
        rig[f"{visibility_prefixes[side]}_fk"] = "FK-Finger.L"
        rig[f"{visibility_prefixes[side]}_ik"] = "IK-Finger.L"
    module.IK_FK_VISIBILITY_CACHE.pop(rig.as_pointer(), None)
    module.update_ik_fk_collection_visibility(rig)
    assert module.bone_collection_is_visible(
        module.find_bone_collection(rig.data, "FK-Finger.L")
    )
    assert module.bone_collection_is_visible(
        module.find_bone_collection(rig.data, "IK-Finger.L")
    )
    assert rig.data.bones["FK-Upper.L"].hide
    assert not rig.data.bones["IK-Upper.L"].hide
    assert not rig.data.bones["FK-Upper.R"].hide
    assert rig.data.bones["IK-Upper.R"].hide

    module.unregister()
    print("SUBCOLLECTION_VISIBILITY_TEST_OK")


if __name__ == "__main__":
    main()
