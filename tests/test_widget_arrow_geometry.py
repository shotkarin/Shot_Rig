import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from addon_source import load_source_module
import importlib.util

import bpy


ROOT = Path(__file__).resolve().parents[1]
ADDON_PATH = ROOT / "shotrig" / "__init__.py"
WIDGET_LIBRARY_PATH = ROOT / "widgets.blend"


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "shot_rig_widget_arrow_geometry_test",
        ADDON_PATH,
    )
    module = load_source_module(spec)
    module.register()
    for timer in (
        module.shot_rig_name_sync_timer,
        module.shot_rig_context_sync_timer,
        module.shot_rig_visibility_timer,
        module.shot_rig_rule_storage_timer,
        module.shot_rig_post_register_initialize,
    ):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    return module


def local_dimensions(mesh):
    coordinates = [vertex.co for vertex in mesh.vertices]
    minimum = [min(co[axis] for co in coordinates) for axis in range(3)]
    maximum = [max(co[axis] for co in coordinates) for axis in range(3)]
    return tuple(maximum[axis] - minimum[axis] for axis in range(3))


def main():
    module = load_addon()

    with bpy.data.libraries.load(
        str(WIDGET_LIBRARY_PATH),
        link=False,
    ) as (data_from, data_to):
        assert "WGT-Arrow" in data_from.objects
        data_to.objects = ["WGT-Arrow"]

    arrow = data_to.objects[0]
    assert arrow is not None
    assert tuple(round(value, 6) for value in arrow.scale) == (1.0, 1.0, 1.0)

    dimensions = local_dimensions(arrow.data)
    assert abs(dimensions[0] - 0.675) < 1e-5, dimensions
    assert abs(dimensions[1] - 1.05) < 1e-5, dimensions

    rule = bpy.context.scene.shot_rig_props.bone_rules.add()
    assert abs(rule.bb_shape_uniform_scale - 1.0) < 1e-6

    print("WGT-Arrow geometry regression passed")


if __name__ == "__main__":
    main()
