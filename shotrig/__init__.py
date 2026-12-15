# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shot_Rig implementation package."""

from .common import bl_info


def register():
    from .registry import register as register_addon

    register_addon()


def unregister():
    from .registry import unregister as unregister_addon

    unregister_addon()
