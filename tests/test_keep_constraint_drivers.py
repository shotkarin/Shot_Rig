"""Native driver round-trip on both transferred and RIG-only constraints."""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_constraint_preservation import load_addon, make_meta


def main():
    addon = load_addon()
    ctx = bpy.context
    props = ctx.scene.shot_rig_props
    meta = make_meta()
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "RootControl"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk = rule.keep_rig_overrides = rule.keep_rig_constraints = True
    source = meta.pose.bones["RootControl"].constraints.new("LIMIT_ROTATION")
    source.name = 'Limit "A".001'

    def generate(fast=False):
        addon.activate_object(ctx, meta)
        assert bpy.ops.shot_rig.generate(reuse_ik_angles=fast) == {"FINISHED"}, props.status_message
        return props.rig_object

    rig = generate()
    rig["blend"] = 0.0
    root = rig.pose.bones["FK-RootControl"]
    child = rig.pose.bones["FK-ChildControl"]
    manual = child.constraints.new("LIMIT_LOCATION")
    armature = child.constraints.new("ARMATURE")
    target = armature.targets.new()
    target.target, target.subtarget = rig, root.name

    def drive(owner, field, expression):
        curve = owner.driver_add(field)
        var = curve.driver.variables.new()
        var.type = "SINGLE_PROP"
        var.name = "amount"
        var.targets[0].id = rig
        var.targets[0].data_path = '["blend"]'
        curve.driver.expression = expression
        return curve.data_path

    influence = drive(root.constraints[source.name], "influence", "amount")
    maximum = drive(manual, "max_x", "2 * amount")
    weight = drive(target, "weight", "1 - amount")
    curve = rig.animation_data.drivers.find(maximum)
    limits = curve.modifiers.new("LIMITS")
    limits.use_max_y, limits.max_y = True, 1.5
    paths = (influence, maximum, weight)
    rig.update_tag()
    ctx.view_layer.update()
    for fast in (False, False, True):
        assert generate(fast) == rig
        for path in paths:
            curves = [f for f in rig.animation_data.drivers if f.data_path == path]
            assert len(curves) == 1, (path, len(curves))
            var = curves[0].driver.variables[0]
            assert var.targets[0].id == rig and var.targets[0].data_path == '["blend"]'
        for mix in (0., .375, 1.):
            rig["blend"] = mix
            rig.update_tag()
            ctx.view_layer.update()
            evaluated = rig.evaluated_get(ctx.evaluated_depsgraph_get())
            actual = tuple(evaluated.path_resolve(path) for path in paths)
            assert actual == (mix, min(2 * mix, 1.5), 1 - mix), actual
        assert source.influence == 1.

    # A same-name replacement of another type must not inherit the driver.
    name = source.name
    meta.pose.bones["RootControl"].constraints.remove(source)
    replacement = meta.pose.bones["RootControl"].constraints.new("LIMIT_SCALE")
    replacement.name = name
    generate()
    assert rig.animation_data.drivers.find(influence) is None
    assert rig.animation_data.drivers.find(maximum) is not None
    replacement.influence = .75
    drive(rig.pose.bones["FK-RootControl"].constraints[name], "influence", "amount")
    props.bone_rules[0].keep_rig_constraints = False
    generate()
    assert all(rig.animation_data.drivers.find(path) is None for path in paths)
    assert rig.path_resolve(influence) == .75
    assert "Constraint drivers" not in bpy.data.objects
    addon.unregister()
    print("KEEP_CONSTRAINT_DRIVERS_OK")


if __name__ == "__main__":
    main()
