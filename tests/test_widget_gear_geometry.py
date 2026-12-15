from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[1]
WIDGET_LIBRARY_PATH = ROOT / "widgets.blend"


def main():
    with bpy.data.libraries.load(
        str(WIDGET_LIBRARY_PATH),
        link=False,
    ) as (data_from, data_to):
        assert "WGT-Gear" in data_from.objects
        assert "WGT-Gears" in data_from.objects
        data_to.objects = ["WGT-Gear", "WGT-Gears"]

    gear = data_to.objects[0]
    gears = data_to.objects[1]
    assert gear is not None
    assert gear.type == "MESH"
    assert len(gear.data.vertices) == 100
    assert len(gear.data.edges) == 100
    assert len(gear.data.polygons) == 0
    assert all(abs(vertex.co.y) < 1e-7 for vertex in gear.data.vertices)

    radii = sorted(
        round((vertex.co.x ** 2 + vertex.co.z ** 2) ** 0.5, 2)
        for vertex in gear.data.vertices
    )
    assert radii[0] == 0.42
    assert radii[-1] == 0.90

    assert gears is not None
    assert gears.type == "MESH"
    assert len(gears.data.vertices) == 239
    assert len(gears.data.edges) == 235
    assert len(gears.data.polygons) == 0
    assert all(abs(vertex.co.y) < 1e-7 for vertex in gears.data.vertices)
    degrees = [0] * len(gears.data.vertices)
    for edge in gears.data.edges:
        for vertex_index in edge.vertices:
            degrees[vertex_index] += 1
    assert degrees.count(1) == 8
    assert all(degree in {1, 2} for degree in degrees)
    dimensions = tuple(round(value, 2) for value in gears.dimensions)
    assert dimensions[0] >= 1.55, dimensions
    assert dimensions[2] >= 1.50, dimensions

    print("WGT-Gear geometry regression passed")


if __name__ == "__main__":
    main()
