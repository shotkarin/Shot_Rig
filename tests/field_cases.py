"""Additional native Blender cases for test_force_fields.py."""
import math
import tempfile

import bpy


def check_fields(addon, dyn, meta, rig, wind, pose, tips):
    ctx = bpy.context
    scene = ctx.scene
    addon.switch_to_object_mode(ctx)
    wind.field.apply_to_location = False
    root = rig.pose.bones["Root"]
    for frame, x in [(1, 0.), (3, .25), (12, 0.)]:
        root.location.x = x
        root.keyframe_insert("location", frame=frame)

    def trace():
        dyn.restart(rig)
        result = []
        for frame in range(1, 13):
            pose(frame)
            bones = rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones
            result.append((bones["DEF-Rigid"].tail.copy(), bones["TweakE-Whip"].head.copy()))
        return result

    baseline = trace()

    def compare(kind):
        test = trace()
        errors = [max((a[i]-b[i]).length for a,b in zip(baseline, test)) for i in range(2)]
        print(kind, "FK / Tweak", errors, flush=True)
        assert min(errors) > .0001, kind

    for kind in sorted(dyn.force_fields.TYPES - {"FLUID_FLOW"}):
        bpy.ops.object.effector_add(type=kind, location=(-.6, .2, .4))
        obj = ctx.object
        f = obj.field
        if kind == "WIND":
            obj.rotation_euler.y = math.pi / 2
        if kind == "TEXTURE":
            f.texture = bpy.data.textures.new("Gradient", type="BLEND")
            f.texture.use_color_ramp = True
        if kind == "DRAG":
            f.linear_drag, f.quadratic_drag = 5., 2.
        else:
            f.strength = 6.
        compare(kind)
        if kind in {"DRAG", "MAGNET"}:
            still = trace()[0]
            assert max((p-q).length for p,q in zip(still, baseline[0])) < 1e-5
        if kind == "TEXTURE":
            for mode in ("GRADIENT", "CURL"):
                f.texture_mode = mode
                compare(mode)
        bpy.data.objects.remove(obj, do_unlink=True)

    with tempfile.TemporaryDirectory() as tmp:
        bpy.ops.mesh.primitive_cube_add(size=1., location=(.5, 0, -.3))
        emitter = ctx.object
        flow = emitter.modifiers.new("Flow", "FLUID")
        flow.fluid_type = "FLOW"
        ctx.view_layer.update()
        settings = flow.flow_settings
        settings.flow_type, settings.flow_behavior = "SMOKE", "INFLOW"
        settings.use_initial_velocity = True
        settings.velocity_coord = (2., .2, 1.)
        bpy.ops.mesh.primitive_cube_add(size=4.)
        domain = ctx.object
        mod = domain.modifiers.new("Domain", "FLUID")
        mod.fluid_type = "DOMAIN"
        ctx.view_layer.update()
        settings = mod.domain_settings
        settings.cache_directory, settings.cache_type = tmp, "REPLAY"
        settings.resolution_max = 12
        settings.cache_frame_start, settings.cache_frame_end = 1, 12
        bpy.ops.object.effector_add(type="FLUID")
        field = ctx.object
        field.field.source_object = domain
        compare("FLUID_FLOW")
        for obj in (field, emitter, domain):
            bpy.data.objects.remove(obj, do_unlink=True)

    rig.animation_data_clear()
    root.location.x = 0.
    wind.field.apply_to_location = True
    wind.field.type = "WIND"
    wind.rotation_euler.y = math.pi / 2
    parent = bpy.data.collections.new("Outer")
    nested = bpy.data.collections.new("Nested")
    other = bpy.data.collections.new("Other")
    scene.collection.children.link(parent)
    parent.children.link(nested)
    scene.collection.children.link(other)
    nested.objects.link(wind)
    addon.select_active(ctx, meta)
    props = scene.shot_rig_props
    props.bone_rules[0].dynamics_field_collection = parent.name
    props.bone_rules[1].tweak_field_collection = other.name
    props.bone_rules[2].dynamics_field_collection = parent.name
    props.bone_rules[2].tweak_field_collection = other.name
    assert addon.serialize_bone_rule(props.bone_rules[2])["tweak_field_collection"] == other.name
    assert addon.serialize_bone_rule_storage(props.bone_rules[2])["dynamics_field_collection"] == parent.name
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    fk, tweak, *_ = tips()
    assert fk.x > .05 and abs(tweak.x - 1.) < 1e-5, (fk, tweak)
    nested.objects.unlink(wind)
    assert all(abs(tip.x - i) < 1e-5 for i, tip in enumerate(tips()))
    assert not dyn._states[rig.session_uid].fields.samples
    other.objects.link(wind)
    fk, tweak, *_ = tips()
    assert abs(fk.x) < 1e-5 and tweak.x > 1.05, (fk, tweak)
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, meta)
    props.bone_rules[0].dynamics_field_collection = ""
    props.bone_rules[1].tweak_field_collection = ""
    props.bone_rules[2].dynamics_field_collection = ""
    props.bone_rules[2].tweak_field_collection = ""
    assert bpy.ops.shot_rig.generate(reuse_ik_angles=True) == {"FINISHED"}, props.status_message
    assert dyn.force_fields.FILTERS not in rig
    wind.field.type = "TURBULENCE"
    wind.rotation_euler.y = 0.
    tips()
