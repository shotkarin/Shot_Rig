"""Check adapted Action Constraints, Action Slots and Bézier motion in Blender."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ik_fk_only_follow_constraints import load_addon, make_meta, add_rule


def main():
    addon = load_addon()
    ctx = bpy.context
    meta = make_meta()
    props = ctx.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    separate = ("Dial", "FkBone", "TgtBone", "FkObj", "TgtObj", "FkMapped", "Org", "Mech", "External")
    bpy.ops.object.mode_set(mode="EDIT")
    for x, name in enumerate(separate, 2):
        bone = meta.data.edit_bones.new(name)
        bone.head, bone.tail = (x, 0, 0), (x, 1, 0)
    for x, names in enumerate((("IkRoot", "IkTip"), ("SplRoot", "SplMid", "SplTip", "SplFollow")), 14):
        parent = None
        for i, name in enumerate(names):
            bone = meta.data.edit_bones.new(name)
            bone.head = parent.tail if parent else (x, 0, 0)
            bone.tail = (x + (.25 if i == 1 else 0), i + 1, 0)
            bone.parent = parent
            bone.use_connect = parent is not None
            parent = bone
    bpy.ops.object.mode_set(mode="OBJECT")

    def rule(name, **values):
        item = add_rule(addon, props, meta, name, ik=values.pop("ik", False))
        for key, value in values.items():
            setattr(item, key, value)
        return item

    addon.IS_UPDATING_RULE_DEPENDENCIES = True
    rule("Upper", ik=True)
    rule("Toe.001")
    for name in separate:
        values = dict(include_children=False)
        if name in ("Dial", "TgtBone", "TgtObj"):
            values.update(target=True, fk=False, deform=False)
        if name in ("Org", "Mech"):
            values.update(fk=False, deform=name == "Org")
        rule(name, **values)
    rule("IkRoot", ik=True, fk=False)
    rule("SplRoot", spline_ik=True, fk=False, children_depth=2)
    rule("SplFollow", include_children=False)
    addon.IS_UPDATING_RULE_DEPENDENCIES = False

    external = bpy.data.objects.new("External Dial", None)
    ctx.collection.objects.link(external)

    def make_action(name, paths):
        action = bpy.data.actions.new(name)
        strip = action.layers.new("Test Layer").strips.new(type="KEYFRAME")
        # Use a non-first slot, so auto-selecting the first would give a wrong pose.
        for label, amplitude in (("Decoy", 9.0), ("Constraint Slot", 2.0)):
            slot = action.slots.new("OBJECT", label)
            bag = strip.channelbag(slot, ensure=True)
            for path in paths:
                curve = bag.fcurves.new(path, index=2)
                a = curve.keyframe_points.insert(1, 0)
                b = curve.keyframe_points.insert(21, amplitude)
                # Reacquire wrappers after inserting both keys.
                a, b = curve.keyframe_points
                for point in (a, b):
                    point.interpolation = "BEZIER"
                    point.handle_left_type = point.handle_right_type = "FREE"
                a.handle_left, a.handle_right = (-17/3, 0), (23/3, 0)
                b.handle_left, b.handle_right = (43/3, amplitude), (83/3, amplitude)
                curve.update()
        return action, slot

    owners = ("Upper", "Toe.001", "Toe.002", "FkBone", "TgtBone", "FkObj", "TgtObj", "FkMapped",
              "Org", "Mech", "IkRoot", "SplRoot", "SplFollow", "External")
    originals = {}
    for name in owners:
        source = meta.pose.bones[name]
        object_action = name not in ("FkBone", "TgtBone", "FkMapped")
        paths = ["location"] if object_action else [source.path_from_id("location")]
        if name == "FkMapped":
            paths.append('pose.bones["FK-FkMapped"].location')
        action, slot = make_action("Action " + name, paths)
        con = source.constraints.new("ACTION")
        con.name = "Input " + name
        con.target = external if name == "External" else meta
        con.subtarget = "" if name == "External" else "Dial"
        con.transform_channel = "LOCATION_X"
        con.target_space = "LOCAL"
        con.action, con.action_slot = action, slot
        con.use_bone_object_action = object_action
        con.frame_start, con.frame_end = 1, 21
        con.min, con.max = 0, 1
        originals[name] = (action, slot)

    def evaluate(obj, names, driver, steps):
        readings = {name: [] for name in names}
        for step in steps:
            driver.location.x = step
            ctx.view_layer.update()
            pose = obj.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
            for name in names:
                pb = pose[name]
                readings[name].append((pb.bone.matrix_local.inverted() @ pb.matrix).translation.z)
        driver.location.x = 0
        ctx.view_layer.update()
        return readings

    steps = (0, .25, .5, .75, 1)
    expected = (0, .3125, 1, 1.6875, 2)

    def close(values, expected):
        return max(abs(a - b) for a, b in zip(values, expected)) < 2e-5

    for name, values in evaluate(meta, ("FkBone", "TgtBone", "FkObj", "TgtObj", "FkMapped"), meta.pose.bones["Dial"], steps).items():
        assert close(values, expected), (name, values)

    def generate(fast=False):
        addon.switch_to_object_mode(ctx)
        addon.select_active(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
        return props.rig_object

    rig = generate()
    placements = {name: [] for name in owners}
    for bone in rig.pose.bones:
        for con in bone.constraints:
            if con.type != "ACTION":
                continue
            name = con.name.removeprefix("Input ")
            placements[name].append(bone.name)
            original, slot = originals[name]
            if name in {"FkBone", "TgtBone"}:
                assert con.action != original and con.action.get(addon.CONSTRAINT_ACTION_COPY_KEY)
                assert con.action_slot.handle == slot.handle
                assert all(curve.data_path == bone.path_from_id("location")
                           for curve in addon.iter_action_fcurves(con.action, con.action_slot))
                assert all(curve.data_path == meta.pose.bones[name].path_from_id("location")
                           for curve in addon.iter_action_fcurves(con.action, con.action.slots[0]))
                assert all(curve.data_path == meta.pose.bones[name].path_from_id("location")
                           for curve in addon.iter_action_fcurves(original, slot))
            else:
                assert con.action == original and con.action_slot == slot, (bone.name, name, con.action_slot)
            if name == "External":
                assert con.target == external and not con.subtarget
            else:
                assert con.target == rig and con.subtarget == "CTRL-Dial", (bone.name, con.target, con.subtarget)
    for name, destinations in placements.items():
        print("ACTION_ROUTING", name, sorted(destinations), flush=True)
    assert placements["Upper"] == ["FK-Upper"]
    assert not placements["IkRoot"]
    assert placements["Org"] == ["ORG-Org"] and placements["Mech"] == ["MCH-Mech"]
    assert any(name.endswith("_Target") for name in placements["Toe.001"])
    assert set(placements["Toe.002"]) == {"FK-Toe.002", "IK-Toe.002"}
    assert placements["SplRoot"] == ["ORG-SplRoot"]
    assert set(placements["SplFollow"]) == {"FK-SplFollow", "SPL-SplFollow"}

    readings = evaluate(rig, ("FK-FkBone", "CTRL-TgtBone", "FK-FkObj", "CTRL-TgtObj", "FK-FkMapped", "DEF-FkObj"),
                        rig.pose.bones["CTRL-Dial"], steps)
    for name, values in readings.items():
        print("ACTION_SAMPLES", name, [round(v, 6) for v in values], flush=True)
        assert close(values, expected), (name, values, expected)
    assert close(evaluate(rig, ("FK-External",), external, steps)["FK-External"], expected)

    # Full Generate also keeps edits to a copied Action Constraint, including
    # the adapted RIG-specific Action and its assigned slot.
    generated = rig.pose.bones["FK-FkBone"].constraints["Input FkBone"]
    kept_action, kept_slot = generated.action, generated.action_slot.handle
    generated.max = 2.0
    next(rule for rule in props.bone_rules if rule.bone_name == "FkBone").preserve_generated_constraints = True
    assert generate() == rig
    generated = rig.pose.bones["FK-FkBone"].constraints["Input FkBone"]
    assert generated.action == kept_action and generated.action_slot.handle == kept_slot
    assert abs(generated.max - 2.0) < 1e-6
    next(rule for rule in props.bone_rules if rule.bone_name == "FkBone").preserve_generated_constraints = False
    assert generate() == rig
    assert abs(rig.pose.bones["FK-FkBone"].constraints["Input FkBone"].max - 1.0) < 1e-6

    def forbid(*args, **kwargs):
        raise AssertionError("Fast Regenerate reached a heavy generation step")

    for name in ("iter_build_rig_from_meta", "redistribute_subdivide_weights", "iter_calibrate_ik_pole_angle"):
        setattr(addon, name, forbid)
    meta.pose.bones["FkObj"].constraints["Input FkObj"].max = 2
    # Switching slots must also reach the copied Action Constraint without a full rebuild.
    source = meta.pose.bones["TgtObj"].constraints["Input TgtObj"]
    source.action_slot = source.action.slots[0]
    source_action, source_slot = originals["FkBone"]
    adapted_curve = next(addon.iter_action_fcurves(source_action, source_slot))
    last = adapted_curve.keyframe_points[-1]
    last.co.y = last.handle_left.y = last.handle_right.y = 3
    adapted_curve.update()
    source_action.update_tag()
    assert generate(fast=True) == rig
    con = rig.pose.bones["CTRL-TgtObj"].constraints["Input TgtObj"]
    assert con.action_slot == source.action_slot
    fn = evaluate(rig, ("FK-FkObj", "CTRL-TgtObj", "FK-FkBone"), rig.pose.bones["CTRL-Dial"], (0, .5, 1, 2))
    assert close(fn["FK-FkObj"], (0, .3125, 1, 2)), fn
    assert close(fn["CTRL-TgtObj"], (0, 4.5, 9, 9)), fn
    assert close(fn["FK-FkBone"], (0, 1.5, 3, 3)), fn
    assert len([action for action in bpy.data.actions if action.get(addon.CONSTRAINT_ACTION_COPY_KEY)]) == 2
    print("ACTION_FAST_REFRESH", fn, flush=True)
    shared_action, shared_slot = originals["FkObj"]
    curve = next(addon.iter_action_fcurves(shared_action, shared_slot))
    last = curve.keyframe_points[-1]
    last.co.y = last.handle_left.y = last.handle_right.y = 3
    curve.update()
    shared_action.update_tag()
    samples = evaluate(rig, ("FK-FkObj", "DEF-FkObj"), rig.pose.bones["CTRL-Dial"], (0, .5, 1, 2))
    assert all(close(values, (0, .46875, 1.5, 3)) for values in samples.values()), samples
    print("ACTION_SHARED_CURVE_EDIT_WITHOUT_REGENERATE", samples, flush=True)
    # Keep RIG Constraints must allow a user to opt out of the fast refresh.
    generated = rig.pose.bones["FK-FkBone"].constraints["Input FkBone"]
    kept_action = generated.action
    next(item for item in props.bone_rules if item.bone_name == "FkBone").preserve_generated_constraints = True
    adapted_curve.keyframe_points[-1].co.y = 4
    adapted_curve.update()
    assert generate(fast=True) == rig
    assert rig.pose.bones["FK-FkBone"].constraints["Input FkBone"].action == kept_action
    assert close(evaluate(rig, ("FK-FkBone",), rig.pose.bones["CTRL-Dial"], steps)["FK-FkBone"],
                 (0, .46875, 1.5, 2.53125, 3))
    addon.unregister()


if __name__ == "__main__":
    main()
