# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""File > Export wrapper around Blender's FBX writer."""

from contextlib import contextmanager
from pathlib import Path
from types import FunctionType, SimpleNamespace

import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper, axis_conversion
from numpy.linalg import LinAlgError

from . import common, export_modifiers, export_rig, export_slots, localization, mixamo, posing, retarget, visibility


EXPORT_ERROR = (AttributeError, RuntimeError, ValueError, OSError, ImportError, LinAlgError)


def _zero_muted_shapes(scene_data, channels):
    # Blender samples raw ShapeKey.value even on muted keys. FBX writes
    # both the blend channel and a duplicate mesh-property curve.
    for mesh_key, _, shapes in scene_data.data_deformers_shape.values():
        for shape, (channel_key, *_) in shapes.items():
            if not shape.mute:
                continue
            for key, prop in ((channel_key, "DeformPercent"), (mesh_key, shape.name)):
                if key in channels and prop in channels[key][1]:
                    for _, _, (_, values), _ in channels[key][1][prop][1].values():
                        values.fill(0.)


def _private_writer(writer, sample, preserve=False):
    """Bind the sampling hook locally. Never modify Blender's global FBX exporter."""
    namespace = dict(vars(writer), fbx_animations=sample)
    functions = ["fbx_data_from_scene", "save_single"]
    if preserve:
        namespace["fbx_data_object_elements"] = export_modifiers.model_writer(writer)
        functions.append("fbx_objects_elements")
    for name in functions:
        fn = getattr(writer, name)
        if not isinstance(fn, FunctionType):
            raise RuntimeError("Unsupported Blender FBX writer.")
        local = FunctionType(fn.__code__, namespace, name, fn.__defaults__, fn.__closure__)
        local.__kwdefaults__ = fn.__kwdefaults__
        namespace[name] = local
    return namespace["save_single"]


def _report(level, message):
    if "ERROR" in level:
        raise RuntimeError(message)
    print("Shot_Rig FBX:", message)


@contextmanager
def export_take(batch, slots, preserve=False):
    """Write one stack per clip. Keep the native mesh, skin and curve writer."""
    from io_scene_fbx import export_fbx_bin as writer

    # The stock operator names a global take after the scene and re-samples
    # even static bones at simplify=0. Neither is configurable per bone/take.
    armature = batch.armature.data
    if not armature.bones or any(not b.use_deform or not b.name.startswith(common.DEF_PREFIX)
                                 for b in armature.bones):
        raise ValueError("Skeleton changed. Use Add EXPORT again.")
    pose_position = armature.pose_position
    anim = batch.armature.animation_data
    previous = anim.action, anim.action_slot
    use_nla = anim.use_nla

    def named_takes(scene_data):
        wrappers = {obj.bdata: obj.key for obj in scene_data.objects}
        if batch.armature not in wrappers or any(b not in wrappers for b in armature.bones):
            raise ValueError("Skeleton changed. Use Add EXPORT again.")
        stacks, animated = [], set()
        for action, slot, first, last in slots:
            export_slots.assign_clip(anim, action, slot)
            scene_data.scene.frame_set(first)
            # Distinct reference names give every stack/layer/curve its own
            # FBX identifier without Blender's local Action name suffixes.
            ref = SimpleNamespace(name=slot.name_display, rna_type=anim.action.rna_type)
            stack = writer.fbx_animations_do(scene_data, ref, first, last, False, force_keep=True)
            if not stack:
                raise ValueError("The export slot has no bone animation.")
            key, channels, layer, name, start, end = stack
            if not export_slots.object_motion(anim.action, slot):
                channels.pop(wrappers[batch.armature], None)
            _zero_muted_shapes(scene_data, channels)
            animated.update((owner, path) for owner, (_, groups) in channels.items() for path in groups)
            stacks.append((key, channels, layer, name, start, end))
        # Without a skin these defaults are the only bind pose on import.
        export_slots.assign_clip(anim, *previous)
        armature.pose_position = "REST"
        scene_data.scene.frame_set(slots[0][2])
        return stacks, animated, min(s[4] for s in stacks), max(s[5] for s in stacks)

    try:
        # The source NLA result is already baked. Do not mix in any preview
        # strips on the prepared armature while sampling individual takes.
        anim.use_nla = False
        yield _private_writer(writer, named_takes, preserve)
    finally:
        export_slots.assign_clip(anim, *previous)
        anim.use_nla = use_nla
        armature.pose_position = pose_position


def write_shot_rig_fbx(context, rig, filepath, start, end, *, meshes, correct_mesh, scale, all_slots=False,
                        apply_modifiers=False, preserve_modifier_settings=False):
    with export_rig.preserve_export_state(context, scene_range=True):
        prepared = export_slots.prepared(rig)
        if start > end and not (prepared and all_slots):
            raise ValueError("Bake frame range is invalid.")
        if prepared:
            clips = export_slots.export_clips(rig) if all_slots else [export_slots.active_clip(rig)]
            copies = export_slots.bound_meshes(context.scene, rig) if meshes else ()
            count = sum(len(export_slots.corrective_blocks(o)) for o in copies)
            batch = export_rig.ExportBatch(None, rig, clips[0][1].name_display, copies, count, [], [])
            correct_mesh = meshes and bool(rig.get(export_slots.CORRECTION, count))
            if all_slots:
                slots = [(*clip, *export_slots.slot_range(*clip)) for clip in clips]
                start = min(s[2] for s in slots)
                end = max(s[3] for s in slots)
            else:
                slots = [(*clips[0], start, end)]
        else:
            batch = export_rig.prepare_export_rig(
                context, rig, start, end, correct_mesh=correct_mesh, include_meshes=meshes, persistent=False,
                apply_modifiers=apply_modifiers,
            )
            data = batch.armature.animation_data
            slots = [(data.action, data.action_slot, start, end)]
        try:
            visibility.switch_to_object_mode(context)
            visibility.select_active(context, batch.armature)
            for mesh in batch.meshes:
                mesh.select_set(True)
            scene = context.scene
            scene.frame_end = max(scene.frame_end, start, end)
            scene.frame_start = start
            scene.frame_end = end
            if (scene.frame_start, scene.frame_end) != (start, end):
                raise ValueError("The chosen frame range is not supported by the FBX exporter.")
            scene.frame_set(start)
            with export_take(batch, slots, meshes and preserve_modifier_settings) as save:
                # Match the native FBX operator's axis, unit and mesh defaults.
                result = save(
                    SimpleNamespace(report=_report), scene, context.evaluated_depsgraph_get(),
                    filepath=filepath, context_objects=sorted(
                        (batch.armature, *batch.meshes), key=lambda obj: obj.name),
                    axis_forward="-Z", axis_up="Y", apply_unit_scale=True,
                    global_matrix=axis_conversion(to_forward="-Z", to_up="Y").to_4x4(),
                    mesh_smooth_type="OFF", use_mesh_edges=False, use_tspace=False,
                    object_types={"ARMATURE", "MESH"} if meshes else {"ARMATURE"},
                    use_armature_deform_only=True, use_mesh_modifiers=False,
                    add_leaf_bones=False, bake_anim=True, bake_anim_use_all_actions=False,
                    bake_anim_use_nla_strips=False, bake_anim_step=1.0, bake_anim_simplify_factor=0.0,
                    global_scale=scale,
                )
            if "FINISHED" not in result:
                raise RuntimeError("Blender's FBX exporter did not finish.")
            details = export_rig.export_details(batch, correct_mesh)
            return details, bool(batch.missing_meshes or batch.missing_shapes)
        finally:
            if not prepared:
                export_rig.discard_export_collection(batch.collection)


def _fbx_source(context):
    if context.mode in {"OBJECT", "POSE"} and export_slots.prepared(context.object):
        return context.object
    return export_rig.export_source(context)


def _clip_range(context, rig):
    if export_slots.prepared(rig):
        try:
            clip = export_slots.active_clip(rig)
        except ValueError:
            clips = export_slots.export_clips(rig)
            if not clips:
                raise
            clip = clips[0]
        return export_slots.slot_range(*clip)
    return posing.retarget_frame_range(context, rig)


class SHOTRIG_OT_export_fbx(bpy.types.Operator, ExportHelper):
    bl_idname = "shot_rig.export_fbx"
    bl_label = "Export Shot_Rig FBX"
    bl_translation_context = localization.CONTEXT
    bl_description = "Export DEF animation from a generated RIG or the Actions of a prepared export rig"

    filename_ext = ".fbx"
    filter_glob: bpy.props.StringProperty(default="*.fbx", options={"HIDDEN"})
    frame_start: bpy.props.IntProperty(name="Start", description="First frame to include when baking.", default=1)
    frame_end: bpy.props.IntProperty(name="End", description="Last frame to include when baking.", default=250)
    include_meshes: bpy.props.BoolProperty(
        name="Include Meshes", description="Export copies of supported meshes bound to this RIG", default=True,
    )
    all_slots: bpy.props.BoolProperty(
        name="All Export Actions", description="Write one FBX animation per export Action with its own frame range and shared meshes",
        translation_context=localization.CONTEXT, default=True,
    )
    correct_mesh: bpy.props.BoolProperty(
        name=common.EXPORT_MESH_CORRECTION_LABEL,
        description=common.EXPORT_MESH_CORRECTION_TIP,
        translation_context=localization.CONTEXT,
        default=False,
    )
    apply_modifiers: bpy.props.BoolProperty(
        name="Apply Modifiers", description=common.APPLY_MODIFIERS_TIP, translation_context=localization.CONTEXT,
    )
    preserve_modifier_settings: bpy.props.BoolProperty(
        name="Preserve Modifier Settings", description=common.PRESERVE_MODIFIERS_TIP, translation_context=localization.CONTEXT,
    )
    global_scale: bpy.props.FloatProperty(
        name="Export Scale", description="Scale the exported FBX without changing the source scene",
        default=1.0, min=.001, max=1000.0,
    )

    @classmethod
    def poll(cls, context):
        return _fbx_source(context) is not None

    def invoke(self, context, event):
        rig = _fbx_source(context)
        try:
            self.frame_start, self.frame_end = _clip_range(context, rig)
        except ValueError as error:
            common.set_status(context, str(error), True)
            return {"CANCELLED"}
        self.correct_mesh = rig.shot_rig_export_shape_corrections
        self.apply_modifiers = rig.shot_rig_apply_modifiers
        self.preserve_modifier_settings = rig.shot_rig_preserve_modifier_settings
        if not self.filepath:
            folder = Path(bpy.data.filepath).parent if bpy.data.is_saved else Path()
            name = rig.name if export_slots.prepared(rig) else export_rig.export_name(rig)
            self.filepath = str(folder / f"{bpy.path.clean_name(name)}.fbx")
        return ExportHelper.invoke(self, context, event)

    def draw(self, context):
        layout = self.layout
        prepared = export_slots.prepared(context.object)
        if prepared:
            layout.prop(self, "all_slots")
        row = layout.row(align=True)
        row.enabled = not (prepared and self.all_slots)
        row.prop(self, "frame_start", text="Start", text_ctxt=localization.CONTEXT)
        row.prop(self, "frame_end", text="End", text_ctxt=localization.CONTEXT)
        layout.prop(self, "include_meshes", text="Include Meshes", text_ctxt=localization.CONTEXT)
        if not prepared:
            row = layout.row()
            row.enabled = self.include_meshes
            row.prop(self, "correct_mesh", text=common.EXPORT_MESH_CORRECTION_LABEL, text_ctxt=localization.CONTEXT)
        row = layout.row()
        row.enabled = self.include_meshes and not prepared
        row.prop(self, "apply_modifiers")
        row = layout.row()
        row.enabled = self.include_meshes
        row.prop(self, "preserve_modifier_settings")
        if not self.include_meshes:
            layout.label(text="No meshes: bone animation only, no Shape Keys", text_ctxt=localization.CONTEXT, icon="INFO")
        layout.prop(self, "global_scale", text="Export Scale", text_ctxt=localization.CONTEXT)

    def execute(self, context):
        rig = _fbx_source(context)
        try:
            default_start, default_end = _clip_range(context, rig)
        except ValueError as error:
            common.set_status(context, str(error), True)
            return {"CANCELLED"}
        start = self.frame_start if self.properties.is_property_set("frame_start") else default_start
        end = self.frame_end if self.properties.is_property_set("frame_end") else default_end
        correct_mesh = self.include_meshes and (
            self.correct_mesh if self.properties.is_property_set("correct_mesh") else rig.shot_rig_export_shape_corrections
        )
        try:
            if not self.filepath:
                raise ValueError("Choose a destination FBX file.")
            path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), self.filename_ext)
            details, warning = write_shot_rig_fbx(
                context, rig, path, start, end, meshes=self.include_meshes,
                correct_mesh=correct_mesh, scale=self.global_scale, all_slots=self.all_slots,
                apply_modifiers=(self.apply_modifiers if self.properties.is_property_set("apply_modifiers")
                                 else rig.shot_rig_apply_modifiers),
                preserve_modifier_settings=(self.preserve_modifier_settings
                                            if self.properties.is_property_set("preserve_modifier_settings")
                                            else rig.shot_rig_preserve_modifier_settings),
            )
        except EXPORT_ERROR as error:
            message = f"Shot_Rig FBX was not exported: {error}"
            common.set_status(context, message, True)
            retarget.set_retarget_status(rig, message, True)
            return {"CANCELLED"}
        message = f"Exported Shot_Rig FBX: {Path(path).name}."
        common.set_status(context, message + details, severity="WARNING" if warning else "INFO")
        retarget.set_retarget_status(rig, message + details)
        return {"FINISHED"}


def draw_shot_rig_fbx_export(menu, _context):
    layout = menu.layout.row()
    layout.operator_context = "INVOKE_DEFAULT"
    layout.operator(SHOTRIG_OT_export_fbx.bl_idname, text="Shot_Rig (.fbx)", text_ctxt=localization.CONTEXT)


class SHOTRIG_OT_import_fbx(bpy.types.Operator, ImportHelper):
    bl_idname = "shot_rig.import_fbx"
    bl_label = "Import Shot_Rig FBX"
    bl_description = "Import FBX animation and shapes, optionally normalizing a Mixamo skeleton"
    bl_translation_context = localization.CONTEXT
    bl_options = {"UNDO"}
    normalize_mixamo: bpy.props.BoolProperty(
        name="Normalize Mixamo", default=False, translation_context=localization.CONTEXT,
        description="Apply rotation and scale, remove the mixamorig: prefix and unused end bones, and connect the spine",
    )
    restore_modifier_settings: bpy.props.BoolProperty(
        name="Restore Modifier Settings", default=True, translation_context=localization.CONTEXT,
        description="Restore supported Shot_Rig modifiers. Already baked modifiers remain disabled",
    )
    filename_ext = ".fbx"
    filter_glob: bpy.props.StringProperty(default="*.fbx", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        existing = set(bpy.data.objects)
        previous_actions = set(bpy.data.actions)
        if "FINISHED" not in bpy.ops.wm.fbx_import(filepath=self.filepath, anim_offset=0., use_custom_props=True):
            return {"CANCELLED"}
        active = context.view_layer.objects.active
        selected = list(context.selected_objects)
        try:
            imported = set(bpy.data.objects) - existing
            actions = set(bpy.data.actions) - previous_actions
            mixamo.shift_zero_start(actions)
            context.view_layer.update()
            meshes = [o for o in imported if o.type == "MESH"]
            single = sum(o.type == "ARMATURE" for o in imported) == 1
            for rig in imported:
                if rig.type == "MESH" and self.restore_modifier_settings:
                    for message in export_modifiers.restore(context, rig):
                        self.report({"WARNING"}, f"{rig.name}: {localization.report(message)}")
                if rig.type != "ARMATURE":
                    continue
                if self.normalize_mixamo:
                    warning = mixamo.normalize(context, rig, actions if single else (), meshes)
                    if not warning:
                        continue
                    self.report({"WARNING"}, localization.report(warning))
                visibility.select_active(context, rig)
                bpy.ops.object.mode_set(mode="EDIT")
                try:
                    for bone in rig.data.edit_bones:
                        bone.use_connect = False
                finally:
                    bpy.ops.object.mode_set(mode="OBJECT")
        finally:
            for obj in context.selected_objects:
                obj.select_set(False)
            for obj in selected:
                obj.select_set(True)
            context.view_layer.objects.active = active
        context.view_layer.update()
        return {"FINISHED"}


def draw_shot_rig_fbx_import(menu, _context):
    menu.layout.operator(SHOTRIG_OT_import_fbx.bl_idname, text="Shot_Rig (.fbx)", text_ctxt=localization.CONTEXT)
