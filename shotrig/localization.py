# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Register Blender-native labels and translate formatted UI/report text."""

import bpy
import json
from functools import lru_cache
from pathlib import Path
import re
from string import Formatter

CATALOG_DIRECTORY = Path(__file__).with_name("locales")
# Keep Shot_Rig wording independent of built-in Blender labels with the same msgid.
CONTEXT = "Shot_Rig"
_catalogs = {}
_compiled_reports = {}
_registered = False


def fields(message):
    return {name for _literal, name, _spec, _conversion in Formatter().parse(message) if name is not None}


def load_catalogs():
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate translation key: {key!r}")
            result[key] = value
        return result

    result = {}
    for path in sorted(CATALOG_DIRECTORY.glob("*.json")):
        catalog = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        for category in ("ui", "reports"):
            for source, target in catalog[category].items():
                if fields(source) != fields(target):
                    raise ValueError(f"Translation placeholders differ in {path.name}: {source!r}")
        result[path.stem] = catalog
    return result


def register(operator_classes=()):
    global _registered
    if _registered:
        return
    catalogs = load_catalogs()
    descriptions = tuple(
        description for cls in operator_classes
        if (description := getattr(cls, "bl_description", "")) and "\nShortcut: " in description
    )
    for catalog in catalogs.values():
        messages = catalog["ui"]
        for description in descriptions:
            messages.setdefault(description, _tooltip_lines(description, lambda text: messages.get(text, text)))
    contexts = bpy.app.translations.contexts
    bpy.app.translations.register(__name__, {
        language: {
            (context, source): target
            for source, target in catalog["ui"].items()
            for context in (CONTEXT, contexts.default, contexts.operator_default)
        }
        for language, catalog in catalogs.items()
    })
    _catalogs.update(catalogs)
    _compiled_reports.update({
        language: tuple(_report_patterns(catalog["reports"])) for language, catalog in catalogs.items()
    })
    _registered = True


def unregister():
    global _registered
    if _registered:
        bpy.app.translations.unregister(__name__)
        _catalogs.clear()
        _compiled_reports.clear()
        _translated_report_line.cache_clear()
        _registered = False


def interface(message, **values):
    translated = bpy.app.translations.pgettext_iface(message, CONTEXT)
    return translated.format(**values) if values else translated


def tooltip(message, **values):
    """Translate dynamic descriptions only when Blender translates tooltips."""
    exact = bpy.app.translations.pgettext_tip(message)
    if values:
        return exact.format(**values)
    if exact != message or "\n" not in message:
        return exact
    return _tooltip_lines(message, bpy.app.translations.pgettext_tip)


def _tooltip_lines(message, translate):
    translated = []
    for line in message.split("\n"):
        caption, separator, shortcut = line.partition(": ")
        if separator and caption == "Shortcut":
            translated.append(f"{translate(caption)}: {shortcut}")
        else:
            translated.append(translate(line))
    return "\n".join(translated)


def _report_patterns(messages):
    # A reason template can also match a complete report as its first field.
    # Prefer the fixed report heading, then translate the captured reason.
    templates = sorted(
        ((list(Formatter().parse(message)), translation)
         for message, translation in messages.items() if "{" in message),
        key=lambda item: (len(item[0][0][0]), sum(len(part[0]) for part in item[0])),
        reverse=True,
    )
    for parts, translation in templates:
        expression = ""
        localized_fields = {}
        for literal, field, spec, _conversion in parts:
            expression += re.escape(literal)
            if field is not None:
                capture = {"n": r"[\d.+-]+", "system": r"FK|IK|SPL", "segment": r"[^;]+?"}.get(spec, r".+?")
                expression += f"(?P<{field}>{capture})"
                if spec in {"system", "mode", "label"}:
                    localized_fields[field] = spec
        yield re.compile(expression), translation, localized_fields


def _display_report_part(text, messages, patterns, labels, depth=0):
    if text in messages:
        return messages[text]
    for prefix in ("Problem:", "Result:", "Context:", "Tip:", "Action:", "Details:", "WARNING:", "ERROR:"):
        if text.startswith(prefix + " "):
            rest = text[len(prefix) + 1:]
            return f"{messages.get(prefix, prefix)} " + " | ".join(
                _display_report_part(part, messages, patterns, labels) for part in rest.split(" | ")
            )
    for regex, translation, localized_fields in patterns:
        if (match := regex.fullmatch(text)) is not None:
            fields = match.groupdict()
            for field, kind in localized_fields.items():
                value = fields[field]
                if kind == "mode":
                    fields[field] = messages.get(f"Mode: {value}", value)
                else:
                    fields[field] = labels.get(value, value)
            if depth < 4 and fields.get("reason") and fields["reason"] != text:
                fields["reason"] = _display_report_part(fields["reason"], messages, patterns, labels, depth + 1)
            return translation.format(**fields)
    if depth < 4 and "; " in text:
        return "; ".join(_display_report_part(part, messages, patterns, labels, depth + 1)
                         for part in text.split("; "))
    return text


def report(message):
    """Translate at display time; saved reports and diagnostic IDs stay canonical."""
    if not _catalogs or not bpy.context.preferences.view.use_translate_reports:
        return message
    locale = bpy.app.translations.locale
    catalog = _catalogs.get(locale)
    if not catalog:
        return message
    return "\n".join(_translated_report_line(locale, line) for line in message.split("\n"))


@lru_cache(maxsize=512)
def _translated_report_line(locale, line):
    catalog = _catalogs[locale]
    return _display_report_part(line, catalog["reports"], _compiled_reports[locale], catalog["ui"])
