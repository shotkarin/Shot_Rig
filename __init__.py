# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Blender Extensions entry point for Shot Rig."""

from . import shotrig


def register():
    shotrig.register()


def unregister():
    shotrig.unregister()
