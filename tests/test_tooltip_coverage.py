"""Check tooltips on Shot_Rig operators and RNA fields drawn by the add-on."""

import ast
from pathlib import Path
import sys
from types import SimpleNamespace

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import shotrig
from shotrig import localization


def drawn_properties():
    result = set()
    for path in (ROOT / "shotrig").glob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr in {"prop", "prop_search"} and len(call.args) >= 2
                    and isinstance(call.args[1], ast.Constant) and isinstance(call.args[1].value, str)):
                result.add(call.args[1].value)
    return result


def main():
    shotrig.register()
    from shotrig import registry, blocks
    view = bpy.context.preferences.view
    view.language = "ru_RU"
    view.use_translate_tooltips = view.use_translate_interface = True
    drawn = drawn_properties()
    missing = []
    untranslated = []

    def check(description, context, where):
        if not description or description == bpy.types.Operator.bl_rna.properties["bl_description"].default:
            missing.append(where)
        elif bpy.app.translations.pgettext_tip(description, context) == description:
            untranslated.append((where, description))

    for cls in registry.classes:
        if issubclass(cls, bpy.types.Operator):
            if "description" not in vars(cls) and cls.bl_idname != "shot_rig.sidebar_hotkey_listener":
                check(getattr(cls, "bl_description", ""),
                      getattr(cls, "bl_translation_context", bpy.app.translations.contexts.operator_default),
                      cls.bl_idname)
        elif issubclass(cls, bpy.types.Menu):
            check(getattr(cls, "bl_description", ""),
                  getattr(cls, "bl_translation_context", bpy.app.translations.contexts.default),
                  cls.__name__)
        elif issubclass(cls, bpy.types.PropertyGroup):
            for prop in cls.bl_rna.properties:
                if not prop.is_hidden and (
                    prop.identifier in drawn
                    or (cls is blocks.ShotRigBoneRule and "_shape_" in prop.identifier)
                ):
                    check(prop.description, prop.translation_context, (cls.__name__, prop.identifier))
    for prop in bpy.types.Object.bl_rna.properties:
        if prop.identifier.startswith("shot_rig_") and prop.identifier in drawn:
            check(prop.description, prop.translation_context, ("Object", prop.identifier))
    for identifier, label in (("target", "Простой Контроллер"), ("tweak", "Локальная Правка"),
                              ("smooth_bb_angle", "Автоматический Угол BB")):
        prop = blocks.ShotRigBoneRule.bl_rna.properties[identifier]
        assert localization.interface(prop.name) == label
    from shotrig import operators, posing
    dynamic_cases = (
        (blocks.SHOTRIG_OT_set_block_enabled, "folder", (False, True)),
        (blocks.SHOTRIG_OT_collection_block, "action", ("ADD", "TOGGLE", "TOGGLE_ALL", "ASSIGN", "DELETE", "DISSOLVE")),
        (blocks.SHOTRIG_OT_block_menu_action, "action", ("FIRST", "LAST", "DISSOLVE", "THEME01")),
        (operators.SHOTRIG_OT_generate, "reuse_ik_angles", (False, True)),
        (operators.SHOTRIG_OT_toggle_global_visibility, "group", ("CONTROLS", "DEF", "TWEAK_BB", "HIDDEN")),
        (posing.SHOTRIG_OT_set_chain_system, "system", ("FK", "IK", "SPL")),
    )
    for cls, prop, values in dynamic_cases:
        for value in values:
            args = SimpleNamespace(**{prop: value})
            view.use_translate_tooltips = False
            english = cls.description(bpy.context, args)
            view.use_translate_tooltips = True
            russian = cls.description(bpy.context, args)
            assert russian and english and russian != english, (cls.__name__, value)
    shotrig.unregister()
    assert not missing and not untranslated, (missing, untranslated)
    print("SHOT_RIG_RNA_TOOLTIPS_AND_RUSSIAN_TRANSLATIONS_OK")


if __name__ == "__main__":
    main()
