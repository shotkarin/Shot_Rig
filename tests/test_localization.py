"""Exercise the extension translation catalog and native preferences in Blender."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shotrig
from shotrig import blocks, common, localization, operators, orientation, posing, retarget


def main():
    view = bpy.context.preferences.view
    prefs = (view.language, view.use_translate_interface, view.use_translate_tooltips,
             view.use_translate_reports, view.use_translate_new_dataname)
    bpy.context.preferences.view.language = "ru_RU"
    title = "Generate RIG"
    tooltip = "Move the selected block up within its current level.\nShortcut: Ctrl+Up Arrow"
    message = "Result: Rig generated successfully: RIG-Target\nGenerate RIG time: 1.22 s"
    shotrig.register()
    try:
        assert "ru_RU" in localization.load_catalogs()
        view.use_translate_interface = view.use_translate_tooltips = view.use_translate_reports = True
        view.use_translate_new_dataname = False
        assert localization.report("Details: Skipped mesh Body.LP: Armature disabled in viewport").endswith(
            "Меш Body.LP пропущен: Модификатор Armature выключен во вьюпорте")
        assert localization.interface(title) == "Создать RIG"
        assert localization.interface("FK") == "FK"
        assert localization.interface("IK") == "IK"
        assert localization.interface("IK Stretch") == "Растяжение IK"
        assert localization.interface("IK Rotation") == "Вращение IK"
        assert localization.interface("Add Animation to EXPORT") == "Добавить анимацию в EXPORT"
        assert localization.interface("All Export Actions") == "Все Анимации Экспорта"
        assert "без подтверждения" in localization.tooltip(bpy.ops.shot_rig.add_export_action.get_rna_type().description)
        assert "NLA" in localization.tooltip(bpy.ops.shot_rig.sync_bake_range.get_rna_type().description)
        assert "перезаписана" in localization.report("Updated export Action Walk on EXPORT-Armature.")
        assert "уже существует" in localization.report("Export slot was not added: Export slot already exists: Walk.")
        for correction in (
            bpy.types.Object.bl_rna.properties["shot_rig_export_shape_corrections"],
            bpy.ops.shot_rig.export_fbx.get_rna_type().properties["correct_mesh"],
        ):
            assert correction.name == "Automatic Mesh Correction" and not correction.default
            assert bpy.app.translations.pgettext_iface(correction.name, correction.translation_context) == "Автокоррекция мешей"
            translated_tip = bpy.app.translations.pgettext_tip(correction.description, correction.translation_context)
            assert "только там, где они нужны" in translated_tip and "Кости не добавляются" in translated_tip
        meta_export_hints = ("tweak", "bbone_segments", "smooth_bb_angle", "subdivide", "spline_ik", "stretch_ik")
        for key in meta_export_hints:
            prop = blocks.ShotRigBoneRule.bl_rna.properties[key]
            assert common.EXPORT_DEFORMATION_ADVICE in prop.description
            tip = bpy.app.translations.pgettext_tip(prop.description, prop.translation_context)
            assert "Автокоррекция мешей" in tip and "FBX" in tip
        stretch_operator = bpy.ops.shot_rig.toggle_stretch.get_rna_type()
        assert stretch_operator.description == common.IK_STRETCH_TIP
        assert "Автокоррекция мешей" in localization.tooltip(stretch_operator.description)
        examples = {
            "WARNING: Pose restored on 6 compatible controls; 2 changed controls were left at generated values.":
                "Предупреждение: Поза восстановлена на совместимых контроллерах (6). Изменённые контроллеры (2) остались в позе после генерации.",
            "WARNING: Vertex Groups need attention: Body: locked groups preserved for Shin.R; Cape: linked Mesh data is read-only":
                "Предупреждение: Проблемы с группами вершин: Body: заблокированные группы кости «Shin.R» оставлены без изменений; Cape: данные связанного меша доступны только для чтения",
            "Problem: Collection was not pasted: Arm.L already exists under another parent.":
                "Проблема: Коллекция не вставлена: «Arm.L» уже находится под другим родителем.",
            "Result: TARGET opened: Mocap in Pose Mode.":
                "Результат: Открыт объект TARGET «Mocap» в режиме позы.",
            "Result: Parent snapped to Head.":
                "Результат: Выбран родитель «Head» с сохранением позы.",
            "Result: Bake current pose to FK completed: 2 block(s), 5 frame(s), 10 system property key(s).":
                "Результат: Текущая поза запечена в FK. Блоков: 2; кадров: 5; ключей системных свойств: 10.",
            "Result: Bake Tweak & BB completed: 2 control(s), frames 1-3, 0 system property key(s).":
                "Результат: Запекание «Tweak & BB» завершено. Контроллеров: 2; кадры 1–3; ключей системных свойств: 0.",
        }
        for original, translated in examples.items():
            assert localization.report(original) == translated, localization.report(original)
        for distance, severity, result, action in (
            (0.001, "INFO", "снап выполнен", ""),
            (0.02, "WARNING", "поза немного отличается", "Для большей точности разблокируйте нужные каналы трансформации, если это допустимо для рига."),
            (0.11, "ERROR", "поза заметно отличается", "Для большей точности разблокируйте нужные каналы трансформации, если это допустимо для рига."),
        ):
            snap, level = posing.snap_result_message("IK", "FK", "Shin.R", distance, 0.0, 1.0)
            assert level == severity
            common.set_status(bpy.context, snap, level == "ERROR", severity=level)
            display = localization.report(bpy.context.scene.shot_rig_props.status_message).splitlines()
            assert display == [
                f"Результат: IK → FK (Shin.R): {result}.",
                f"Подробности: Совпадение позы: {(1-distance)*100:.1f}%.",
                *([f"Действие: {action}"] if action else []),
            ]
        clipboard = SimpleNamespace(clipboard="")
        context = SimpleNamespace(scene=bpy.context.scene, window_manager=clipboard)
        assert operators.SHOTRIG_OT_copy_status.execute(None, context) == {"FINISHED"}
        assert clipboard.clipboard == "\n".join(display)
        assert common.format_actionable_status("Finished.\nAction: No action required.") == "Result: Finished."
        assert common.format_actionable_status(
            "Problem: Test.\nContext: Current Shot_Rig operation.\nAction: Check the pose in the viewport.\nDetails: Test."
        ) == "Problem: Test.\nDetails: Test.\nAction: Check the pose in the viewport."
        assert common.format_actionable_status("Result: Test.\nTip: Example.") == "Result: Test.\nAction: Example."
        owner = bpy.data.objects.new("Info Test", None)
        try:
            retarget.set_retarget_status(owner, "Problem: Test.\nSolution: Check the pose in the viewport.", True)
            assert localization.report(owner.shot_rig_retarget_status_message) == (
                "Проблема: Test.\nДействие: Проверьте позу во вьюпорте."
            )
            assert not owner.shot_rig_retarget_messages_collapsed
            with patch.object(orientation, "orientation_context_meta", return_value=owner), patch.object(
                retarget, "retarget_context_rig", return_value=None,
            ):
                assert retarget.SHOTRIG_OT_copy_retarget_status.execute(None, context) == {"FINISHED"}
            assert clipboard.clipboard == "Ориентация: Проблема: Test.\nДействие: Проверьте позу во вьюпорте."
        finally:
            bpy.data.objects.remove(owner)
        for key, english, russian in (
            ("keep_rig_overrides", "Keep RIG Overrides", "Сохранить Ручные Настройки RIG"),
            ("keep_rig_constraints", "Constraints", "Ограничения"),
            ("keep_rig_shapes", "Bone Shapes", "Формы Костей"),
            ("keep_rig_relations", "Relations", "Связи"),
        ):
            prop = blocks.ShotRigBoneRule.bl_rna.properties[key]
            assert prop.name == english
            assert bpy.app.translations.pgettext_iface(prop.name, prop.translation_context) == russian
            assert bpy.app.translations.pgettext_tip(prop.description, prop.translation_context) != prop.description
        assert localization.report("Result: FK-Forearm.L: switched to IK.") == (
            "Результат: FK-Forearm.L: выбрана система IK."
        )
        assert common.info_disclosure_icon(True) == "RIGHTARROW"
        assert common.info_disclosure_icon(False) == "DOWNARROW_HLT"
        for key, label, description in (
            ("fk", "FK", "прямой кинематики"),
            ("ik", "IK", "инверсной кинематики"),
            ("spline_ik", "Spline IK", "сплайновую IK"),
        ):
            prop = blocks.ShotRigBoneRule.bl_rna.properties[key]
            assert bpy.app.translations.pgettext_iface(prop.name, prop.translation_context) == label
            assert description in bpy.app.translations.pgettext_tip(prop.description, prop.translation_context)
        assert bpy.app.translations.pgettext_iface(
            "Add Bone Block", bpy.app.translations.contexts.operator_default
        ) == "Добавить Блок Кости"
        assert localization.interface("Move to First") == "Переместить в Начало"
        assert localization.interface("Move to Last") == "Переместить в Конец"
        damped_track = blocks.ShotRigBoneRule.bl_rna.properties["damped_track"]
        assert bpy.app.translations.pgettext_iface(
            damped_track.name, damped_track.translation_context
        ) == "Динамика FK"
        assert localization.interface("Orientation Blocks ({count})", count=3) == "Блоки Ориентации (3)"
        assert localization.interface("Enable / Disable Mapping Block") == "Включить / Отключить Блок Сопоставления"
        assert localization.interface("Missing META ({name})", name="Target") == "Нет META (Target)"
        assert localization.tooltip(tooltip) == (
            "Переместить выбранный блок вверх на текущем уровне.\nКлавиша: Ctrl+Up Arrow"
        )
        assert localization.report(message) == (
            "Результат: Риг успешно создан: RIG-Target\nВремя генерации: 1.22 с"
        )
        assert localization.report("Result: Mirrored 6 Bone Blocks; created 0 and moved 0 Collection Blocks.") == (
            "Результат: Зеркально вставлено блоков костей: 6. Коллекций создано: 0, перемещено: 0."
        )
        ik_message = localization.report(
            "Problem: IK chain 'Shin.R' is completely straight.\n"
            "Context: Blender cannot determine the direction in which a straight IK chain should bend.\n"
            "Action: Create a slight curve in the META bone chain in the intended bend direction, or disable IK for this block."
        )
        assert "Проблема: Цепочка IK «Shin.R» полностью прямая." in ik_message
        assert "Контекст: Blender не может определить" in ik_message
        assert "Действие: Слегка согните цепочку костей META" in ik_message
        common.set_status(bpy.context, message)
        assert "RIG-Target" in bpy.context.scene.shot_rig_props.status_message
        assert "Результат" not in bpy.context.scene.shot_rig_props.status_message
        view.use_translate_interface = view.use_translate_tooltips = False
        assert localization.interface("FK") == "FK"
        assert bpy.app.translations.pgettext_iface(
            damped_track.name, damped_track.translation_context
        ) == "FK Dynamics"
        assert localization.interface(title) == title
        assert localization.tooltip(tooltip) == tooltip
        assert localization.report(message).startswith("Результат:")
        view.use_translate_interface = view.use_translate_tooltips = True
        view.use_translate_reports = False
        assert localization.interface(title) != title
        assert localization.tooltip(tooltip) != tooltip
        assert localization.report(message) == message
        assert localization.report(snap) == snap
        view.language = "en_US"
        view.use_translate_reports = True
        assert localization.interface(title) == title
        assert localization.tooltip(tooltip) == tooltip
        assert localization.report(message) == message
    finally:
        shotrig.unregister()
        (view.language, view.use_translate_interface, view.use_translate_tooltips,
         view.use_translate_reports, view.use_translate_new_dataname) = prefs
    assert not localization._registered
    print("BLENDER_NATIVE_RUSSIAN_LOCALE_AND_PREFERENCE_TOGGLES_OK")


if __name__ == "__main__":
    main()
