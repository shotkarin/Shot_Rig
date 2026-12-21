# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bake optional pre-skin corrective morphs onto private export meshes."""

from contextlib import contextmanager
from dataclasses import dataclass

import bpy
import numpy as np


MAX_COMPONENTS = 8
MAX_VERTEX_FRAMES = 4_000_000
# Bound the optional search independently of the SVD/mesh capture budget.
MAX_PACK_FRAMES = 1024
MAX_PACK_COORDINATES = 3_000_000


@dataclass
class MeshCapture:
    item: object
    offsets: object


@contextmanager
def capture_meshes(meshes, frame_count, enabled):
    states = {}
    skipped = []
    modifier_states = []
    budget = MAX_VERTEX_FRAMES
    try:
        if enabled:
            for item in meshes:
                count = len(item.copy.data.vertices)
                required = count * frame_count
                if required > budget:
                    skipped.append(item.source.name)
                    continue
                if not count:
                    continue
                budget -= required
                states[item.source.name] = MeshCapture(item, np.empty((frame_count, count, 3), dtype=np.float32))
                # Compare the same base mesh on both sides of the temporary
                # rebind. Keep post-skin subdivision on the output afterward.
                for modifier in item.copy.modifiers:
                    if modifier.type in {"SUBSURF", "MULTIRES", "SMOOTH"} and modifier.show_viewport:
                        modifier_states.append(modifier)
                        modifier.show_viewport = False
        yield states, skipped
    finally:
        for modifier in modifier_states:
            try:
                modifier.show_viewport = True
            except ReferenceError:  # Moving mirror or another rejected mesh.
                pass


def mesh_positions(mesh, depsgraph):
    evaluated = mesh.evaluated_get(depsgraph)
    matrix = np.asarray(evaluated.matrix_world, dtype=np.float64)
    coordinates = np.empty((len(evaluated.data.vertices), 3), dtype=np.float32)
    evaluated.data.vertices.foreach_get("co", coordinates.ravel())
    return coordinates @ matrix[:3, :3].T + matrix[:3, 3]


def capture_reference(states, depsgraph, index):
    for state in states.values():
        # A subdivision after skinning is not equal to skinning the subdivided
        # bind mesh. Fit that difference against the actual source stack.
        item = state.item
        reference = item.source if item.applied else item.copy
        coords = mesh_positions(reference, depsgraph)
        if coords.shape != state.offsets[index].shape:
            raise ValueError(f"Modifier topology changed: {item.source.name}")
        state.offsets[index] = coords


def linear_skin_weights(mesh, bone_names):
    group_names = {group.index: group.name for group in mesh.vertex_groups if group.name in bone_names}
    weighted_vertices = {}
    totals = np.zeros(len(mesh.data.vertices), dtype=np.float64)
    for vertex in mesh.data.vertices:
        for group in vertex.groups:
            name = group_names.get(group.group)
            if name is not None and group.weight > 0.0:
                weighted_vertices.setdefault(name, []).append((vertex.index, group.weight))
                totals[vertex.index] += group.weight
    weights = {}
    for name, entries in weighted_vertices.items():
        indices = np.array([vertex for vertex, _ in entries], dtype=np.intp)
        amount = np.array([weight for _, weight in entries]) / totals[indices]
        weights[name] = (indices, amount)
    return weights, totals <= 0.0


def inverse_skin_offset(mesh, output, depsgraph, weights, unweighted, desired):
    # Shape keys are applied before the Armature modifier. Undo the blended
    # linear skin transform on the difference, not on the absolute vertex.
    pose = output.evaluated_get(depsgraph)
    mesh_world = mesh.evaluated_get(depsgraph).matrix_world
    arm_world = pose.matrix_world
    mesh_into_arm = arm_world.inverted() @ mesh_world
    gradients = np.zeros((len(desired), 3, 3), dtype=np.float64)
    for name, (indices, weight) in weights.items():
        bone = pose.pose.bones[name]
        transform = arm_world @ bone.matrix @ bone.bone.matrix_local.inverted() @ mesh_into_arm
        gradients[indices] += weight[:, None, None] * np.asarray(transform.to_3x3())
    gradients[unweighted] = np.asarray(mesh_world.to_3x3())
    difference = desired - mesh_positions(mesh, depsgraph)
    offsets = np.linalg.solve(gradients, difference[:, :, None])[:, :, 0]
    if not np.isfinite(offsets).all():
        raise ValueError("Non-finite corrective mesh offsets.")
    return offsets


def corrective_modes(flat):
    # Exact on short clips; bounded rank approximation avoids a dense SVD
    # of very large frame by vertex matrices. Seed keeps exports reproducible.
    if min(flat.shape) <= 128:
        u, sigma, vt = np.linalg.svd(flat, full_matrices=False)
    else:
        sample = np.random.default_rng(0).standard_normal((flat.shape[1], MAX_COMPONENTS * 2), dtype=flat.dtype)
        q, _ = np.linalg.qr(flat @ sample, mode="reduced")
        for _ in range(2):
            q, _ = np.linalg.qr(flat @ (flat.T @ q), mode="reduced")
        u, sigma, vt = np.linalg.svd(q.T @ flat, full_matrices=False)
        u = q @ u
    return u[:, :MAX_COMPONENTS] * sigma[:MAX_COMPONENTS], vt[:MAX_COMPONENTS]


def _positive_basis(values, sample_frames):
    """Look for independent mixtures of mode curves that are nonnegative on every frame."""
    count = values.shape[1]
    rows = values[np.any(values, axis=1)]
    rows /= np.linalg.norm(rows, axis=1, keepdims=True)
    # Start with both signs of each mode. Project onto the most violated
    # frame constraint until feasible; a solution need not exist.
    candidates = np.vstack((np.eye(count), -np.eye(count)))
    if sample_frames:
        candidates = np.vstack((candidates, rows[::(len(rows) + 127) // 128]))
    columns = np.arange(len(candidates))
    for _ in range(128):
        scores = rows @ candidates.T
        worst = scores.argmin(axis=0)
        step = np.minimum(scores[worst, columns] - 1e-5, 0.)
        if step.min() >= -1e-10:
            break
        candidates -= 1.4 * step[:, None] * rows[worst]
    candidates = candidates[(rows @ candidates.T).min(axis=0) > 0.]
    if len(candidates) < count:
        return None
    # Pivot by the distance to the span already chosen.
    sizes = ((values @ candidates.T).max(axis=0) if sample_frames
             else np.linalg.norm(candidates, axis=1))
    if np.any(sizes <= 0.):
        return None
    candidates /= sizes[:, None]
    residual = candidates.copy()
    basis = []
    for _ in range(count):
        norms = np.linalg.norm(residual, axis=1)
        i = norms.argmax()
        if norms[i] < 1e-3:
            return None
        basis.append(candidates[i])
        unit = residual[i] / norms[i]
        residual -= (residual @ unit)[:, None] * unit
    return np.array(basis).T


def _compact_shapes(curves, directions, sample_frames):
    # Try equalized mode peaks, then a milder normalization seeded with
    # poses from the clip. This search operates only on frame x rank data.
    values = np.column_stack(curves).astype(np.float64)
    scales = np.max(np.abs(values), axis=0) ** (.75 if sample_frames else 1.)
    values /= scales
    basis = _positive_basis(values, sample_frames)
    if basis is None or np.linalg.cond(basis) > 50:
        return None
    # C @ D == (C @ B) @ (inverse(B) @ D). Preserve every retained mode.
    weights = values @ basis
    maxima = weights.max(axis=0)
    if np.any(maxima <= 0.) or np.any(weights < 0.):
        return None
    weights /= maxima
    transform = np.linalg.solve(basis, np.diag(scales)) * maxima[:, None]
    # Check the small coefficient matrix before touching vertex arrays.
    # Do not discard any additional modes, even very small ones.
    if not np.allclose(weights @ transform, values * scales, rtol=1e-10, atol=1e-12):
        return None
    deltas = transform @ directions
    return [(f"Corrective.{i:02d}", delta.reshape(-1, 3), curve)
            for i, (delta, curve) in enumerate(zip(deltas, weights.T), 1)]


def packed_shape_keys(coefficients, modes, tolerance):
    """Encode signed modes as nonnegative FBX weights without changing the bind mesh."""
    shapes = []
    curves, directions = [], []
    offset = np.zeros(modes.shape[1], dtype=np.float64)
    for index, (coefficient, direction) in enumerate(zip(coefficients.T, modes), 1):
        low = min(0.0, float(coefficient.min()))
        high = max(0.0, float(coefficient.max()))
        # Retain the former per-sign tolerance, independent of how the
        # remaining modes will be encoded.
        if np.max(np.linalg.norm((low * direction).reshape(-1, 3), axis=1)) <= tolerance:
            low = 0.0
        if np.max(np.linalg.norm((high * direction).reshape(-1, 3), axis=1)) <= tolerance:
            high = 0.0
        if low == high:
            continue
        values = np.clip(coefficient, low, high)
        curves.append(values)
        directions.append(direction)
        if low == 0.0 or high == 0.0:
            # A one-sided mode needs no offset even if its sign is negative:
            # reverse the shape delta rather than using negative weights.
            amplitude = high if low == 0.0 else low
            delta, weights = amplitude * direction, values / amplitude
        else:
            # c*d = ((c-low)/(high-low)) * ((high-low)*d) + low*d.
            # All bidirectional modes can share one always-on offset key.
            width = high - low
            delta, weights = width * direction, (values - low) / width
            offset += low * direction
        shapes.append((f"Corrective.{index:02d}", delta.reshape(-1, 3), np.clip(weights, 0.0, 1.0)))
    if np.any(offset):
        shapes.append(("Corrective.Offset", offset.reshape(-1, 3), np.ones(len(coefficients), dtype=np.float32)))
        if (1 < len(curves) <= len(coefficients) <= MAX_PACK_FRAMES
                and len(curves) * modes.shape[1] <= MAX_PACK_COORDINATES):
            # Avoid large cancelling morphs and expansion of sparse shapes.
            # A failed search is harmless: the shared offset is already built.
            limit = 4 * _max_excursion(shapes)
            affected = _affected_vertices(shapes)
            for sample in (False, True):
                try:
                    compact = _compact_shapes(curves, directions, sample)
                except np.linalg.LinAlgError:
                    continue
                if compact and (peak := _max_excursion(compact)) < limit and _affected_vertices(compact) <= affected:
                    shapes, limit = compact, peak
    return shapes


def _max_excursion(shapes):
    return np.max(sum(np.abs(delta) for _, delta, _ in shapes))


def _affected_vertices(shapes):
    return sum(np.count_nonzero(np.any(delta, axis=1)) for _, delta, _ in shapes)


def _packed_error(flat, shapes):
    """Pre-skin error per frame and vertex, including any clipped modes."""
    curves = np.column_stack([weights for _, _, weights in shapes])
    deltas = np.stack([delta.ravel() for _, delta, _ in shapes])
    residual = curves @ deltas - flat
    return np.linalg.norm(residual.reshape(len(flat), -1, 3), axis=2)


def _weighted_projection(basis, weights):
    """Small weighted least-squares solve; never form a vertex x vertex matrix."""
    weighted = basis * weights
    gram = weighted @ basis.T
    if np.linalg.cond(gram) > 1e10:
        raise np.linalg.LinAlgError("Unstable corrective basis")
    return np.linalg.solve(gram, weighted)


def fit_correctives(flat, tolerance):
    """Reduce isolated peak errors without increasing the packed shape count."""
    coefficients, modes = corrective_modes(flat)
    best = packed_shape_keys(coefficients, modes, tolerance)
    # SVD minimizes total squared error, not the worst vertex on a single
    # frame. Refine only truncated fits within the optional packing budget.
    if (not best or min(flat.shape) <= MAX_COMPONENTS
            or len(flat) > MAX_PACK_FRAMES or flat.size > MAX_PACK_COORDINATES):
        return best
    error = _packed_error(flat, best)
    peak = error.max()
    if peak <= tolerance:
        return best
    # Bound the trade-off in RMS error and the number of refinement passes.
    rms_limit_squared = np.mean(error ** 2) * 1.2 ** 2
    frame_weights = np.ones(len(flat))
    vertex_weights = np.ones(flat.shape[1] // 3)
    for _ in range(2):
        # Give more weight to frames and vertices with large residuals.
        # Keep a floor so quieter regions still participate in both solves.
        maximum = error.max()
        if maximum <= tolerance:
            break
        frame_weights *= np.maximum(.3, error.max(axis=1) / maximum) ** .8
        vertex_weights *= np.maximum(.3, error.max(axis=0) / maximum) ** .8
        try:
            coefficients = flat @ _weighted_projection(modes, np.repeat(vertex_weights, 3)).T
            modes = _weighted_projection(coefficients.T, frame_weights) @ flat
        except np.linalg.LinAlgError:
            break
        candidate = packed_shape_keys(coefficients, modes, tolerance)
        if not candidate:
            break
        error = _packed_error(flat, candidate)
        if (len(candidate) <= len(best) and error.max() < peak
                and np.mean(error ** 2) <= rms_limit_squared):
            best, peak = candidate, error.max()
    return best


def corrective_prefix(name, used, clip=""):
    # Leave room for ".Offset" within Blender's 63-byte shape key limit.
    # Mesh parts can share a morph namespace after import into a game engine.
    raw = name.encode("utf-8")
    label = clip.encode("utf-8")
    suffix = ""
    index = 0
    while True:
        budget = 52 - len(suffix)
        if label:
            budget -= 1
            limit = max(budget // 2, budget - len(label))
            stem = raw[:limit].decode("utf-8", errors="ignore")
            stem += "." + label[:budget - len(stem.encode("utf-8"))].decode("utf-8", errors="ignore")
        else:
            stem = raw[:budget].decode("utf-8", errors="ignore")
        prefix = f"SRC-{stem}{suffix}."
        if prefix.casefold() not in used:
            used.add(prefix.casefold())
            return prefix
        index += 1
        suffix = f"-{index:03d}"


def write_correctives(mesh, frames, offsets, source_label, *, prefix=None):
    base = np.empty((len(mesh.data.vertices), 3), dtype=np.float32)
    mesh.data.vertices.foreach_get("co", base.ravel())
    # Tolerance is expressed in mesh units and follows the rest mesh size.
    tolerance = max(1e-7, 1e-5 * float(np.ptp(base, axis=0).max()))
    if np.max(np.linalg.norm(offsets, axis=-1)) <= tolerance:
        return 0
    shapes = fit_correctives(offsets.reshape(len(frames), -1), tolerance)
    if not shapes:
        return 0
    if not mesh.data.shape_keys:
        mesh.shape_key_add(name="Basis", from_mix=False)
    keys = mesh.data.shape_keys
    action = bpy.data.actions.new(f"{source_label} - {mesh.name} - Correctives")
    keys.animation_data_create().action = action
    if prefix is None:
        prefix = corrective_prefix(mesh.name.removeprefix("EXPORT-"), set(), source_label)
    for index, (name, delta, weights) in enumerate(shapes, 1):
        # Very small morphs may be culled on import (notably UE Interchange).
        # Increase their geometric range and reduce the keyed coefficients
        # by the same factor. Never change Basis or add negative weights.
        peak = float(np.max(np.abs(delta)))
        if 0. < peak < .001:
            gain = min(16., .001 / peak)
            delta = delta * gain
            weights = weights / gain
        suffix = "Offset" if name == "Corrective.Offset" else f"{index:03d}"
        block = mesh.shape_key_add(name=prefix + suffix, from_mix=False)
        block.data.foreach_set("co", (base + delta).ravel())
        curve = action.fcurve_ensure_for_datablock(keys, block.path_from_id("value"), group_name="Mesh Correctives")
        points = curve.keyframe_points
        points.add(len(frames))
        points.foreach_set("co", np.column_stack((frames, weights)).astype(np.float32).ravel())
        for point in points:
            point.interpolation = "LINEAR"
        curve.update()
    return len(shapes)


def bake_corrective_shapes(context, output, frames, bound, captures, skipped, source_label):
    work = {}
    names = {bone.name for bone in output.data.bones if bone.use_deform}
    for item in bound:
        name = item.source.name
        if name in captures:
            work[name] = (item.copy, captures[name].offsets, *linear_skin_weights(item.copy, names))
    if not work:
        return 0
    for index, frame in enumerate(frames):
        context.scene.frame_set(frame)
        depsgraph = context.evaluated_depsgraph_get()
        for name, (mesh, offsets, weights, unweighted) in tuple(work.items()):
            try:
                offsets[index] = inverse_skin_offset(mesh, output, depsgraph, weights, unweighted, offsets[index])
            except (ValueError, np.linalg.LinAlgError):
                skipped.append(name)
                del work[name]
    # Unreal merges the skinned mesh parts. Identically named morphs would
    # share one animation curve even when their coefficients are different.
    used = set()
    prefixes = {name: corrective_prefix(name, used, source_label) for name in sorted(work)}
    return sum(write_correctives(mesh, frames, offsets, source_label, prefix=prefixes[name])
               for name, (mesh, offsets, _, _) in work.items())
