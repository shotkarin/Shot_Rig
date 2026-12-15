from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[1]
WIDGET_LIBRARY_PATH = ROOT / "widgets.blend"


def main():
    with bpy.data.libraries.load(
        str(WIDGET_LIBRARY_PATH),
        link=False,
    ) as (data_from, data_to):
        assert "WGT-LineMaster" in data_from.objects
        data_to.objects = ["WGT-LineMaster"]

    widget = data_to.objects[0]
    mesh = widget.data
    assert len(mesh.polygons) == 0
    assert len(mesh.edges) == len(mesh.vertices) - 1
    assert tuple(widget.location) == (0.0, 0.0, 0.0)
    assert tuple(widget.rotation_euler) == (0.0, 0.0, 0.0)
    assert tuple(widget.scale) == (1.0, 1.0, 1.0)

    coordinates = [vertex.co for vertex in mesh.vertices]
    xs = [coordinate.x for coordinate in coordinates]
    ys = [coordinate.y for coordinate in coordinates]
    zs = [coordinate.z for coordinate in coordinates]
    assert max(abs(value) for value in zs) < 1e-6
    assert abs(min(xs) + 0.21) < 1e-6
    assert abs(max(xs) - 0.21) < 1e-6
    assert abs(min(ys)) < 1e-8
    assert abs(max(ys) - 3.01) < 1e-6
    assert any(
        abs(coordinate.x) < 1e-6 and abs(coordinate.y - 2.59) < 1e-6
        for coordinate in coordinates
    )
    assert sum(
        1
        for coordinate in coordinates
        if abs(coordinate.x) < 1e-6 and abs(coordinate.y) < 1e-6
    ) == 1
    print("WGT-LineMaster geometry regression passed")


if __name__ == "__main__":
    main()
