"""One shared Bake panel; only real controls and systems are offered."""

from pathlib import Path
from types import SimpleNamespace
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from test_bake_control_groups import action_paths, load_addon
from test_subdivide_weights import make_meta
from test_three_system_visibility import make_chain


class BakeLayout:
    def __init__(self):
        self.boxes = 0
        self.labels = []
        self.props = []
        self.buttons = []

    def box(self):
        self.boxes += 1
        return self

    def row(self, **kwargs):
        return self

    def split(self, factor, **kwargs):
        assert 0 < factor < 1
        return self

    def grid_flow(self, columns, **kwargs):
        assert columns > 0
        return self

    def label(self, text, **kwargs):
        self.labels.append(text)

    def prop(self, owner, prop, **kwargs):
        self.props.append((owner, prop))

    def operator(self, operator, text, **kwargs):
        button = SimpleNamespace()
        self.buttons.append((operator, text, button))
        return button


def assert_panel(addon, rig, names):
    layout = BakeLayout()
    addon.draw_retarget_bake(layout, rig)
    export = [name for op, name, _ in layout.buttons if op == "shot_rig.prepare_export_rig"]
    available = addon.rig_has_runtime_rules(rig) and any(b.use_deform and b.name.startswith("DEF-") for b in rig.data.bones)
    assert export == (["Add EXPORT"] if available else [])
    assert layout.boxes == 1 + int(available)
    assert layout.labels == ["RIG Controls Bake" if names else "Retarget Bake"] + (["EXPORT Preview"] if available else [])
    if available:
        assert [op for op, _, _ in layout.buttons[-2:]] == ["shot_rig.prepare_export_rig", "shot_rig.add_export_action"]
    assert layout.props == [(rig, "shot_rig_retarget_only_selected"), (rig, "shot_rig_sync_length"),
                            (rig, "shot_rig_retarget_frame_start"), (rig, "shot_rig_retarget_frame_end")] + (
        [(rig, "shot_rig_export_target"), (rig, "shot_rig_export_action"), (rig, "shot_rig_export_slot"),
         (rig, "shot_rig_export_shape_corrections"),
         (rig, "shot_rig_apply_modifiers"), (rig, "shot_rig_preserve_modifier_settings")] if available else [])
    actions = [name for op, name, _ in layout.buttons if op == "shot_rig.add_export_action"]
    assert actions == (["Add Animation to EXPORT"] if available else [])
    assert any(op == "shot_rig.sync_bake_range" and name == "" for op,name,_ in layout.buttons)
    for width in (280, 900):
        resized = BakeLayout()
        addon.draw_retarget_bake(resized, rig, width)
        assert [x[:2] for x in resized.buttons] == [x[:2] for x in layout.buttons]
        assert sorted(name for _, name in resized.props) == sorted(name for _, name in layout.props)
    bake_buttons = [(op, name, button) for op, name, button in layout.buttons
                    if op not in {"shot_rig.prepare_export_rig", "shot_rig.add_export_action", "shot_rig.sync_bake_range"}]
    assert [name for _, name, _ in bake_buttons] == names, (
        layout.buttons, names, [b.name for b in addon.control_group_pose_bones(rig, "TGT")],
    )
    for operator, name, button in bake_buttons:
        if operator == "shot_rig.bake_current_pose_to_system":
            assert button.target_system == name and button.rule_index == -1
        else:
            assert button.control_group == ("TGT" if name == "CTRL" else "TWEAK_BB")


def generate(addon, meta, props):
    addon.switch_to_object_mode(bpy.context)
    addon.select_active(bpy.context, meta)
    assert bpy.ops.shot_rig.generate() == {"FINISHED"}, props.status_message
    return props.rig_object


def test_group(addon):
    context = bpy.context
    scene = context.scene
    props = scene.shot_rig_props
    meta = make_meta()
    assert_panel(addon, meta, [])
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Bone"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones["Bone"])
    rule.deform = rule.tweak = rule.fk = True
    rule.subdivide = 1
    rule.bbone_segments = 4
    for automatic in (False, True):
        rule.smooth_bb_angle = automatic
        rig = generate(addon, meta, props)
        rig.animation_data.action = None
        assert_panel(addon, rig, ["FK", "Tweak & BB"])
        rig.shot_rig_retarget_frame_start = 1
        rig.shot_rig_retarget_frame_end = 3
        rig.shot_rig_retarget_bake_scale = True
        rig.shot_rig_retarget_bake_properties = False
        rig.shot_rig_retarget_only_selected = False
        assert bpy.ops.shot_rig.bake_current_pose_to_system(target_system="FK") == {"FINISHED"}
        assert rig.pose.bones["FK-Bone"].path_from_id("location") in action_paths(addon, rig)
        assert not any(path.startswith('["shot_rig_ik_fk_') for path in action_paths(addon, rig))

        left, right = addon.rig_deform_segment_map(rig)["Bone"]
        tweak = rig.pose.bones["Tweak-Bone.001"]
        end = rig.pose.bones[rig.data.bones[left].bbone_custom_handle_end.name]
        start = rig.pose.bones[rig.data.bones[right].bbone_custom_handle_start.name]
        tweak.rotation_mode = end.rotation_mode = "XYZ"
        for frame, x in ((1, .10), (3, .35)):
            tweak.location.x = x
            tweak.rotation_euler.x = x
            tweak.scale.x = 1 + x
            end.rotation_euler.z = x * .5
            for bone, paths in ((tweak, ("location", "rotation_euler", "scale")), (end, ("rotation_euler",))):
                for path in paths:
                    bone.keyframe_insert(path, frame=frame)

        collections = {c.name: (c.is_visible, c.is_solo) for c in rig.data.collections_all}
        for col in rig.data.collections_all:
            if addon.rig_collection_visibility_group(col) in {"TWEAK", "BB"}:
                col.is_visible = False
                collections[col.name] = (False, col.is_solo)
        assert_panel(addon, rig, ["FK", "Tweak & BB"])

        def matrices(frame):
            scene.frame_set(frame)
            context.view_layer.update()
            bones = rig.evaluated_get(context.evaluated_depsgraph_get()).pose.bones
            return (bones[tweak.name].matrix.copy(), bones[end.name].matrix.copy(), bones[start.name].matrix.copy(),
                    bones[left].matrix @ bones[left].bbone_segment_matrix(3, rest=False),
                    bones[right].matrix @ bones[right].bbone_segment_matrix(1, rest=False))

        frames = (1, 2, 3)
        before = {frame: matrices(frame) for frame in frames}
        for bone in rig.pose.bones:
            bone.select = bone.name in {tweak.name, end.name}
        scene.frame_set(2, subframe=.25)
        selected = {bone.name for bone in rig.pose.bones if bone.select}
        assert selected == {tweak.name, end.name}, selected
        rig.shot_rig_retarget_only_selected = True
        assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}, props.status_message
        paths = action_paths(addon, rig)
        assert tweak.path_from_id("location") in paths and end.path_from_id("scale") in paths
        assert start.path_from_id("scale") not in paths
        assert scene.frame_current == 2 and scene.frame_subframe == .25
        assert {bone.name for bone in rig.pose.bones if bone.select} == selected
        assert {c.name: (c.is_visible, c.is_solo) for c in rig.data.collections_all} == collections
        for frame in frames:
            for a, b in zip(before[frame], matrices(frame)):
                assert max(abs(x - y) for A, B in zip(a, b) for x, y in zip(A, B)) < 2e-5, (automatic, frame)
        # Test all controls while the collections remain hidden.
        rig.shot_rig_retarget_only_selected = False
        assert bpy.ops.shot_rig.bake_control_group(control_group="TWEAK_BB") == {"FINISHED"}, props.status_message
        assert start.path_from_id("scale") in action_paths(addon, rig)
        for frame in frames:
            for a, b in zip(before[frame], matrices(frame)):
                assert max(abs(x - y) for A, B in zip(a, b) for x, y in zip(A, B)) < 2e-5, (automatic, frame)

    rule.bbone_segments = 1
    rig = generate(addon, meta, props)
    assert not addon.control_group_pose_bones(rig, "BB")
    assert_panel(addon, rig, ["FK", "Tweak & BB"])
    rule.tweak = False
    rule.bbone_segments = 3
    rig = generate(addon, meta, props)
    assert not addon.control_group_pose_bones(rig, "TWEAK")
    assert_panel(addon, rig, ["FK", "Tweak & BB"])


def test_systems(addon):
    addon.switch_to_object_mode(bpy.context)
    meta = make_chain()
    props = bpy.context.scene.shot_rig_props
    addon.switch_stored_rig_context(props, meta_obj=meta)
    rule = props.bone_rules.add()
    rule.bone_name = "Upper.L"
    rule.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[rule.bone_name])
    rule.fk = rule.ik = True
    rule.deform = rule.tweak = False
    rig = generate(addon, meta, props)
    assert_panel(addon, rig, ["FK", "IK", "CTRL"])
    ctx = bpy.context
    addon.switch_to_object_mode(ctx)
    addon.select_active(ctx, rig)
    assert bpy.ops.shot_rig.go_to_retarget_object(target="META") == {"FINISHED"}
    assert ctx.object == meta and ctx.mode == "EDIT_ARMATURE"
    for role, obj, mode in (("RIG", rig, "POSE"), ("META", meta, "EDIT_ARMATURE")):
        assert bpy.ops.shot_rig.switch_retarget_rig(destination=role) == {"FINISHED"}
        assert ctx.object == obj and ctx.mode == mode
    addon.switch_to_object_mode(ctx)
    assert bpy.ops.shot_rig.go_to_retarget_object(target="RIG") == {"FINISHED"}
    assert ctx.object == rig and ctx.mode == "POSE"
    for obj in (meta, rig):
        assert bpy.ops.shot_rig.sidebar_shortcut(scope="RETARGET", action="SWITCH") == {"FINISHED"}
        assert ctx.object == obj
    rule.ik = False
    rule.spline_ik = True
    # Pending edits in META do not describe the existing generated rig.
    assert_panel(addon, rig, ["FK", "IK", "CTRL"])
    ctrl = props.bone_rules.add()
    ctrl.bone_name = "Upper.R"
    ctrl.bone_uid = addon.ensure_unique_bone_uid(meta, meta.data.bones[ctrl.bone_name])
    ctrl.fk = ctrl.deform = ctrl.tweak = False
    ctrl.target = True
    rig = generate(addon, meta, props)
    assert_panel(addon, rig, ["FK", "SPL", "CTRL"])


if __name__ == "__main__":
    module = load_addon()
    test_group(module)
    test_systems(module)
    module.unregister()
    print("RETARGET_BAKE_ONE_PANEL_AND_HIDDEN_COMBINED_GROUP_OK")
