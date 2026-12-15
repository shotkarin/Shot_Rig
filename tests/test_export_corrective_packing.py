"""Verify that packed nonnegative weights reproduce the original signed modes."""

from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shotrig.export_corrections import corrective_modes, fit_correctives, packed_shape_keys, write_correctives


def unpack(shapes, frames, dimensions):
    result = np.zeros((frames, dimensions))
    for _, delta, weights in shapes:
        assert np.all((0 <= weights) & (weights <= 1))
        result += weights[:, None] * delta.reshape(1, -1)
    return result


def test_packing():
    modes = np.eye(6, dtype=np.float32)
    coefficients = np.array([
        [-.6, .25, -2.0, .9, -.00002, -.4],
        [0, -.75, -.4, 0, .0001, .0001],
        [.7, 0, 0, .2, 0, 0],
        [.05, .2, -.8, .3, -.0001, -.2],
    ], dtype=np.float32)
    shapes = packed_shape_keys(coefficients, modes, .001)
    assert len(shapes) == 6  # Five retained components plus one shared offset.
    assert sum(name == "Corrective.Offset" for name, _, _ in shapes) == 1
    expected = coefficients.copy()
    expected[:, 4] = 0
    expected[:, 5] = np.minimum(expected[:, 5], 0)
    np.testing.assert_allclose(unpack(shapes, 4, 6), expected, atol=1e-7)

    negative = coefficients[:, 2:3]
    one = packed_shape_keys(negative, modes[2:3], .001)
    assert len(one) == 1 and one[0][0] != "Corrective.Offset"
    np.testing.assert_allclose(unpack(one, 4, 6), negative @ modes[2:3], atol=1e-7)
    assert not packed_shape_keys(coefficients[:, 4:5], modes[4:5], .001)


def test_compact_and_fallback():
    modes = np.eye(3)[:2]
    # A signed mode supported by a positive one needs no extra offset.
    clip = np.array([[0., 0.], [1., -1.], [.7, .2], [1., 1.]])
    shapes = packed_shape_keys(clip, modes, 0.)
    assert len(shapes) == 2
    np.testing.assert_allclose(unpack(shapes, len(clip), 3), clip @ modes, atol=1e-12)
    # Opposite directions on both axes cannot share a nonnegative basis.
    for data in (np.vstack([np.eye(2), -np.eye(2)]), np.tile(clip, (300, 1))):
        shapes = packed_shape_keys(data, modes, 0.)
        assert len(shapes) == 3 and shapes[-1][0] == "Corrective.Offset"
        np.testing.assert_allclose(unpack(shapes, len(data), 3), data @ modes, atol=1e-12)


def test_peak_fit():
    # One localized feature competes with the eight strongest broad modes.
    rng = np.random.default_rng(42)
    data = rng.normal(size=(45, 8)) @ rng.normal(size=(8, 120))
    data[8:11, 24:27] += 3.
    data = data.astype(np.float32)
    initial = packed_shape_keys(*corrective_modes(data), 0.)
    fitted = fit_correctives(data, 0.)
    assert len(fitted) <= len(initial)
    def errors(shapes):
        diff = unpack(shapes, *data.shape) - data
        return np.linalg.norm(diff.reshape(len(data), -1, 3), axis=2)
    old, new = errors(initial), errors(fitted)
    assert new.max() < old.max()
    assert np.linalg.norm(new) <= 1.2 * np.linalg.norm(old)
    # A rank-deficient clip must retain the original reconstruction.
    data = np.tile(np.arange(12, dtype=np.float32), (15, 1))
    np.testing.assert_allclose(unpack(fit_correctives(data, 0.), *data.shape), data, atol=2e-6)


def test_native_shape_animation(amplitude=1.0):
    scene = bpy.context.scene
    data = bpy.data.meshes.new("Correction Packing")
    points = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], dtype=np.float32)
    data.from_pydata(points.tolist(), [], [(0, 1, 2)])
    mesh = bpy.data.objects.new("Correction Packing", data)
    scene.collection.objects.link(mesh)
    frames = range(1, 6)
    offsets = np.zeros((len(frames), len(points), 3), dtype=np.float32)
    offsets[:, 0, 0] = [.1, -.09, 0, .23, -.12]
    offsets[:, 1, 2] = np.array([-.07, .13, 0, -.15, .16]) * amplitude
    assert write_correctives(mesh, frames, offsets, "Packing Native") == 2
    key_data = mesh.data.shape_keys
    assert list(key_data.key_blocks.keys()) == ["Basis", f"SRC-{mesh.name}.Packing Native.001",
                                               f"SRC-{mesh.name}.Packing Native.002"]
    np.testing.assert_allclose([tuple(v.co) for v in key_data.reference_key.data], points, atol=1e-7)
    for index, frame in enumerate(frames):
        scene.frame_set(frame)
        evaluated = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
        np.testing.assert_allclose([tuple(v.co) for v in evaluated.data.vertices], points + offsets[index], atol=2e-7)


if __name__ == "__main__":
    test_packing()
    test_compact_and_fallback()
    test_peak_fit()
    test_native_shape_animation()
    test_native_shape_animation(.001)
    print("PACKED_CORRECTIONS_PRESERVE_BASIS_AND_ANIMATION")
