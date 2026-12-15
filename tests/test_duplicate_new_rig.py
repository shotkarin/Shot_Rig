import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util
from types import SimpleNamespace

import bpy


ADDON_PATH = Path(__file__).resolve().parents[1] / "shotrig" / "__init__.py"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_duplicate_new_rig_test",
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


def new_armature(name):
    armature = bpy.data.armatures.new(f"{name}_Data")
    obj = bpy.data.objects.new(name, armature)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def add_bone(obj, name="Bone"):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = obj.data.edit_bones.new(name)
    bone.head = (0.0, 0.0, 0.0)
    bone.tail = (0.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")


def duplicate_armature(obj, name):
    duplicate = obj.copy()
    duplicate.data = obj.data.copy()
    duplicate.name = name
    bpy.context.scene.collection.objects.link(duplicate)
    return duplicate


def activate(obj):
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def new_bound_mesh(name, source, parenting):
    data = bpy.data.meshes.new(name)
    data.from_pydata([(0.0, 0.0, .1), (.1, 0.0, .2), (0.0, .1, .2)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = (.2, .4, .6)
    if parenting:
        obj.parent = source
        obj.parent_type = parenting
        if parenting == "BONE":
            obj.parent_bone = "Bone"
    if parenting != "BONE":
        weights = obj.vertex_groups.new(name="Bone")
        weights.add((0, 1, 2), 1.0, "REPLACE")
        obj.modifiers.new("Skin", "ARMATURE").object = source
    return obj


def world_error(a, b):
    return max(abs(x - y) for row_a, row_b in zip(a, b) for x, y in zip(row_a, row_b))


class FakeLayout:
    def __init__(self):
        self.calls = []
        self.enabled = True

    def context_pointer_set(self, *_args):
        pass

    def row(self, **_kwargs):
        return self

    def operator(self, operator_id, text="", icon="NONE"):
        self.calls.append((operator_id, text, icon))
        return SimpleNamespace()


def main():
    module = load_addon()
    props = bpy.context.scene.shot_rig_props

    meta = new_armature("META-Original")
    rig = new_armature("RIG-Original")
    add_bone(meta)
    module.ensure_meta_uid(meta)
    module.ensure_rig_pair_identity(meta, rig)
    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    rule = props.bone_rules.add()
    module.mark_rule_owner(rule, meta)
    rule.bone_name = "Bone"
    rule.bone_uid = module.ensure_unique_bone_uid(
        meta,
        meta.data.bones["Bone"],
    )
    rule.enabled = True
    rule.deform = True
    rule.fk = True
    module.save_bone_rules_to_meta(props, meta, force=True)
    original_payload = meta.get(module.RULE_STORAGE_KEY, "")
    assert module.bone_rule_payload_count(original_payload) == 1

    assert module.rig_pair_for_object(meta, repair=False) == (meta, rig)
    assert module.rig_pair_for_object(rig, repair=False) == (meta, rig)

    duplicate_meta = duplicate_armature(meta, "AAA-CopiedMeta")
    carrier = bpy.data.objects.new("External Parent", None)
    bpy.context.scene.collection.objects.link(carrier)
    carrier.location = (-4.2, 1.0, 2.0)
    carrier.rotation_euler = (0.1, 0.2, -0.5)
    carrier.scale = (1.3, .7, 1.1)
    duplicate_meta.parent = carrier
    duplicate_meta.location = (2.0, -3.0, 1.0)
    duplicate_meta.rotation_euler = (0.25, 0.35, -0.12)
    attached = new_bound_mesh("Object parent", duplicate_meta, "OBJECT")
    bone_bound = new_bound_mesh("Bone parent", duplicate_meta, "BONE")
    modifier_only = new_bound_mesh("Modifier only", duplicate_meta, None)
    activate(duplicate_meta)
    bpy.context.view_layer.update()
    before_new = duplicate_meta.matrix_world.copy()
    before_meshes = {obj: obj.matrix_world.copy() for obj in (attached, bone_bound, modifier_only)}
    assert module.rig_pair_for_object(duplicate_meta, repair=False) == (None, None)
    layout = FakeLayout()
    module.SHOTRIG_PT_main.draw(
        SimpleNamespace(layout=layout),
        bpy.context,
    )
    assert layout.calls == [
        ("shot_rig.new_rig", "New", "OUTLINER_OB_ARMATURE")
    ], layout.calls
    assert module.SHOTRIG_OT_new_rig.poll(bpy.context)
    assert "FINISHED" in bpy.ops.shot_rig.new_rig()
    duplicate_meta = props.meta_object
    generated_rig = props.rig_object
    assert duplicate_meta.data.display_type == "BBONE"
    for bone in duplicate_meta.data.bones:
        assert abs(bone.bbone_x - module.BBONE_SIZE_META) < 1e-8
        assert abs(bone.bbone_z - module.BBONE_SIZE_META) < 1e-8
    assert generated_rig.parent == carrier
    assert world_error(duplicate_meta.matrix_world, before_new) < 1e-5
    assert world_error(generated_rig.matrix_world, before_new) < 1e-5
    assert attached.parent == duplicate_meta and attached.modifiers["Skin"].object == duplicate_meta
    assert modifier_only.parent is None and modifier_only.modifiers["Skin"].object == duplicate_meta
    assert bone_bound.parent == duplicate_meta and bone_bound.parent_bone == "Bone"
    assert all(world_error(obj.matrix_world, before) < 1e-5 for obj, before in before_meshes.items())
    assert not duplicate_meta.hide_get()
    assert not generated_rig.hide_get()
    assert duplicate_meta not in {meta, rig}
    assert generated_rig not in {meta, rig}
    assert module.rig_pair_for_object(duplicate_meta, repair=False) == (
        duplicate_meta,
        generated_rig,
    )
    assert module.rig_pair_for_object(meta, repair=False) == (meta, rig)
    assert meta.get(module.RULE_STORAGE_KEY, "") == original_payload
    assert module.stored_bone_rule_count(meta) == 1
    assert module.stored_bone_rule_count(duplicate_meta) == 1

    module.switch_stored_rig_context(props, meta_obj=meta, rig_obj=rig)
    assert len(props.bone_rules) == 1
    assert props.bone_rules[0].bone_name == "Bone"
    module.switch_stored_rig_context(
        props,
        meta_obj=duplicate_meta,
        rig_obj=generated_rig,
    )
    assert len(props.bone_rules) == 1
    assert props.bone_rules[0].bone_name == "Bone"

    activate(duplicate_meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    bpy.context.view_layer.update()
    assert world_error(generated_rig.matrix_world, before_new) < 1e-5
    assert all(world_error(obj.matrix_world, before) < 1e-5 for obj, before in before_meshes.items()), [
        (obj.name, world_error(obj.matrix_world, before)) for obj, before in before_meshes.items()
    ]
    assert attached.parent == generated_rig and attached.modifiers["Skin"].object == generated_rig
    assert modifier_only.parent is None and modifier_only.modifiers["Skin"].object == generated_rig
    assert bone_bound.parent == generated_rig and bone_bound.parent_bone == "DEF-Bone"
    assert attached.vertex_groups.get("DEF-Bone") and modifier_only.vertex_groups.get("DEF-Bone")

    duplicate_rig = duplicate_armature(rig, "RIG-Original.001")
    activate(duplicate_rig)
    assert module.rig_pair_for_object(duplicate_rig, repair=False) == (None, None)
    assert module.SHOTRIG_OT_new_rig.poll(bpy.context)

    # Renaming an actual member of a pair must still recover through its UID.
    bpy.data.objects.remove(duplicate_rig, do_unlink=True)
    bpy.data.objects.remove(generated_rig, do_unlink=True)
    bpy.data.objects.remove(duplicate_meta, do_unlink=True)
    meta.name = "META-Renamed"
    assert module.rig_pair_for_object(meta, repair=False) == (meta, rig)
    rig.name = "RIG-Renamed"
    assert module.rig_pair_for_object(rig, repair=False) == (meta, rig)

    module.unregister()
    print("DUPLICATE_NEW_RIG_TEST_OK")


if __name__ == "__main__":
    main()
