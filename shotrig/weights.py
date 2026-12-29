# SPDX-FileCopyrightText: 2026 shot_karin
# SPDX-License-Identifier: GPL-3.0-or-later

"""Skin bindings, META/RIG vertex-group aliases, and subdivision weights."""

import bpy
import json
import math
import re
import struct
import uuid

def load_mesh_vertex_group_bindings(mesh_obj):
    try:
        payload = json.loads(
            str(mesh_obj.get(_m_common.MESH_VERTEX_GROUP_BINDINGS_KEY, "{}"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        return {"version": 1, "pairs": {}}
    if not isinstance(payload, dict):
        return {"version": 1, "pairs": {}}
    pairs = payload.get("pairs", {})
    if not isinstance(pairs, dict):
        pairs = {}
    return {"version": 1, "pairs": pairs}

def save_mesh_vertex_group_bindings(mesh_obj, payload):
    return _m_common.set_id_property(
        mesh_obj,
        _m_common.MESH_VERTEX_GROUP_BINDINGS_KEY,
        json.dumps(payload, ensure_ascii=False, sort_keys=True),
    )

def pair_vertex_group_entry(mesh_obj, pair_uid, create=False):
    payload = load_mesh_vertex_group_bindings(mesh_obj)
    pairs = payload["pairs"]
    entry = pairs.get(pair_uid)
    if not isinstance(entry, dict):
        entry = None
    if entry is None and create:
        entry = {"mode": "RIG", "bindings": []}
        pairs[pair_uid] = entry
    if entry is not None and not isinstance(entry.get("bindings"), list):
        entry["bindings"] = []
    return payload, entry

def record_mesh_vertex_group_bindings(
    mesh_obj,
    meta_obj,
    rig_obj,
    bindings,
    mode=None,
):
    pair_uid = _m_pairing.ensure_rig_pair_identity(meta_obj, rig_obj)
    if not pair_uid or not _m_common.id_data_is_editable(mesh_obj):
        return False
    payload, entry = pair_vertex_group_entry(mesh_obj, pair_uid, create=True)
    by_rig_name = {
        str(item.get("rig", "")): item
        for item in entry["bindings"]
        if isinstance(item, dict) and item.get("rig")
    }
    changed = False
    for source_name, meta_name, rig_name in bindings:
        if not meta_name or not rig_name or meta_name == rig_name:
            continue
        values = {
            "source": str(source_name or ""),
            "meta": str(meta_name),
            "rig": str(rig_name),
        }
        if by_rig_name.get(values["rig"]) != values:
            by_rig_name[values["rig"]] = values
            changed = True
    normalized = sorted(by_rig_name.values(), key=lambda item: item["rig"])
    if entry["bindings"] != normalized:
        entry["bindings"] = normalized
        changed = True
    if mode in {"META", "RIG"} and entry.get("mode") != mode:
        entry["mode"] = mode
        changed = True
    return save_mesh_vertex_group_bindings(mesh_obj, payload) if changed else True

def rebind_meshes_to_rig(meta_obj, rig_obj, source_bone_names, *, keep_meta_binding=False):
    rebound_objects = set()
    renamed_groups = 0
    skipped_groups = []

    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue

        uses_meta = obj.parent == meta_obj
        armature_modifiers = [
            modifier
            for modifier in obj.modifiers
            if modifier.type == "ARMATURE" and modifier.object == meta_obj
        ]
        if not uses_meta and not armature_modifiers:
            continue

        if not keep_meta_binding:
            world_matrix = obj.matrix_world.copy()
            if uses_meta:
                obj.parent = rig_obj
                obj.matrix_world = world_matrix
            for modifier in armature_modifiers:
                modifier.object = rig_obj

        rebound_objects.add(obj)
        for bone_name in source_bone_names:
            vertex_group = obj.vertex_groups.get(bone_name)
            if vertex_group is None:
                continue

            destination_name = f"{_m_common.DEF_PREFIX}{bone_name}"
            existing_group = obj.vertex_groups.get(destination_name)
            if existing_group and existing_group != vertex_group:
                skipped_groups.append(f"{obj.name}: {bone_name}")
                continue

            if not keep_meta_binding:
                vertex_group.name = destination_name
                remap_mesh_vertex_group_references(obj, {bone_name: destination_name})
                renamed_groups += 1
            record_mesh_vertex_group_bindings(
                obj,
                meta_obj,
                rig_obj,
                ((bone_name, bone_name, destination_name),),
                mode="META" if keep_meta_binding else "RIG",
            )

    return len(rebound_objects), renamed_groups, skipped_groups

POSE_BONE_PATH_PATTERN = re.compile(
    r'pose\.bones\["((?:\\.|[^"\\])*)"\]'
)

POSE_BONE_TRANSFORM_PROPERTIES = {
    "location",
    "rotation_euler",
    "rotation_quaternion",
    "rotation_axis_angle",
    "scale",
}

def mesh_uses_armature_pair(mesh_obj, meta_obj, rig_obj):
    pair = {obj for obj in (meta_obj, rig_obj) if obj is not None}
    if mesh_obj.parent in pair:
        return True
    return any(
        modifier.type == "ARMATURE"
        and modifier.object in pair
        for modifier in mesh_obj.modifiers
    )

def remap_mesh_vertex_group_references(mesh, name_map):
    """RNA group renames do not repair modifier/Shape Key mask strings."""
    if not _m_common.id_data_is_editable(mesh) or _m_common.id_data_is_library_linked(mesh.data):
        return
    owners = list(mesh.modifiers) + list(mesh.particle_systems)
    owners.extend(owner for modifier in mesh.modifiers
                  for owner in (getattr(modifier, "settings", None),
                                getattr(modifier, "collision_settings", None)) if owner is not None)
    if mesh.soft_body is not None:
        owners.append(mesh.soft_body)
    if mesh.data.shape_keys is not None:
        owners.extend(mesh.data.shape_keys.key_blocks)
    for owner in owners:
        for prop in owner.bl_rna.properties:
            if prop.type != "STRING" or prop.is_readonly or "vertex_group" not in prop.identifier:
                continue
            value = getattr(owner, prop.identifier)
            if value in name_map and value != name_map[value]:
                setattr(owner, prop.identifier, name_map[value])

_FLOAT = struct.Struct("f")


def _stored_weight(value):
    """Compare at Blender's storage precision, not with a paint tolerance."""
    return _FLOAT.unpack(_FLOAT.pack(min(1.0, value)))[0] if value > 1e-8 else 0.0


class _WeightBatch:
    """Sparse weights for one mesh pass. Never kept across edits or Undo."""

    def __init__(self, mesh, names):
        # Removing a proxy shifts indices, so use them only during the read.
        self.groups = {name: {} for name in names}
        by_index = {group.index: self.groups[group.name] for group in mesh.vertex_groups
                    if group.name in self.groups}
        if by_index:
            for vertex in mesh.data.vertices:
                for assignment in vertex.groups:
                    values = by_index.get(assignment.group)
                    if values is not None:
                        values[vertex.index] = assignment.weight

    def read(self, group):
        return self.groups[group.name] if group is not None else {}

    def replace(self, group, desired):
        current = self.groups.setdefault(group.name, {})
        edits = {}
        for i, value in desired.items():
            value = _stored_weight(value)
            if value and current.get(i) != value:
                edits.setdefault(value, []).append(i)
        removed = [i for i in current if desired.get(i, 0.0) <= 1e-8]
        if removed:
            group.remove(removed)
            for i in removed:
                del current[i]
        for value, indices in edits.items():
            group.add(indices, value, "REPLACE")
            current.update(dict.fromkeys(indices, value))


def vertex_group_weight_array(mesh_obj, vertex_group):
    weights = [0.0] * len(mesh_obj.data.vertices)
    group_index = vertex_group.index
    for vertex in mesh_obj.data.vertices:
        for assignment in vertex.groups:
            if assignment.group == group_index:
                weights[vertex.index] = float(assignment.weight)
                break
    return weights

def set_vertex_group_weight_array(mesh_obj, vertex_group, weights):
    vertex_indices = list(range(len(mesh_obj.data.vertices)))
    if vertex_indices:
        vertex_group.remove(vertex_indices)
    for vertex_index, weight in enumerate(weights):
        if weight > 1e-8:
            vertex_group.add(
                [vertex_index],
                min(1.0, max(0.0, float(weight))),
                "REPLACE",
            )

def subdivide_weight_factors(factor, segment_count):
    if segment_count <= 1:
        return (1.0,)
    position = min(1.0, max(0.0, factor)) * segment_count - 0.5
    if position <= 0.0:
        return (1.0,) + (0.0,) * (segment_count - 1)
    if position >= segment_count - 1:
        return (0.0,) * (segment_count - 1) + (1.0,)
    left_index = int(math.floor(position))
    right_index = left_index + 1
    blend = position - left_index
    blend = blend * blend * (3.0 - 2.0 * blend)
    result = [0.0] * segment_count
    result[left_index] = 1.0 - blend
    result[right_index] = blend
    return tuple(result)

def load_mesh_subdivide_weight_state(mesh_obj):
    try:
        payload = json.loads(
            str(mesh_obj.get(_m_common.MESH_SUBDIVIDE_WEIGHT_GROUPS_KEY, "{}"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {
        str(source_name): [
            str(group_name)
            for group_name in group_names
            if group_name
        ]
        for source_name, group_names in payload.items()
        if isinstance(group_names, list)
    }

def rig_generated_segment_map(rig_obj, property_key):
    try:
        payload = json.loads(
            str(rig_obj.get(property_key, "{}"))
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {
        str(source_name): [
            str(group_name)
            for group_name in group_names
            if group_name
        ]
        for source_name, group_names in payload.items()
        if isinstance(group_names, list) and group_names
    }

def rig_deform_segment_map(rig_obj):
    return rig_generated_segment_map(
        rig_obj,
        _m_common.RIG_DEFORM_SEGMENT_MAP_KEY,
    )

def rig_org_segment_map(rig_obj):
    return rig_generated_segment_map(
        rig_obj,
        _m_common.RIG_ORG_SEGMENT_MAP_KEY,
    )


def kept_rig_weight_bindings(meta_obj, rig_obj, rules):
    """Find existing deform groups, in either RIG naming or their META aliases."""
    if rig_obj is None or not any(_m_rules.keeps_rig_override(rule, "weights") for rule in rules if rule.enabled):
        return {}
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    destinations = {source: names for source, names in rig_deform_segment_map(rig_obj).items()
                    if _m_rules.keeps_rig_override(rule_map.get(source), "weights")}
    if not destinations:
        return {}
    pair_uid = str(rig_obj.get(_m_common.PAIR_UID_KEY, ""))
    # Vertex group names and weights live on Mesh data. Treat linked duplicates
    # of the same mesh consistently even if only one recorded the pair aliases.
    meshes = []
    kept_by_data = {}
    for mesh in bpy.data.objects:
        if (mesh.type != "MESH" or not mesh_uses_armature_pair(mesh, meta_obj, rig_obj)
                or _m_common.id_data_is_library_linked(mesh) or _m_common.id_data_is_library_linked(mesh.data)):
            continue
        meshes.append(mesh)
        _payload, entry = pair_vertex_group_entry(mesh, pair_uid)
        aliases = {item.get("rig"): item.get("meta") for item in (entry or {}).get("bindings", ())
                   if isinstance(item, dict)}
        names = set(mesh.vertex_groups.keys())
        protected = {source for source, groups in destinations.items()
                     if any(name in names or (alias := aliases.get(name)) and alias in names for name in groups)}
        if protected:
            kept_by_data.setdefault(mesh.data, set()).update(protected)
    return {mesh.name: kept_by_data[mesh.data] for mesh in meshes if mesh.data in kept_by_data}


def incompatible_kept_weight_sources(rig_obj, kept, specs, layout):
    """Changing the identities/order of DEFs cannot preserve their exact binding."""
    current = rig_deform_segment_map(rig_obj)
    planned = {spec["source_name"]: layout[spec["name"]] for spec in specs if spec["name"] in layout}
    return sorted(source for source in set().union(*kept.values()) if current[source] != planned.get(source))

def refresh_pair_vertex_group_bindings(
    meta_obj,
    rig_obj,
    mark_all_generated=False,
):
    """Record only exact generated DEF groups belonging to this META/RIG pair."""
    pair_uid = _m_pairing.ensure_rig_pair_identity(meta_obj, rig_obj)
    if not pair_uid:
        return {"objects": 0, "bindings": 0, "warnings": []}
    segment_map = rig_deform_segment_map(rig_obj)
    result = {"objects": 0, "bindings": 0, "warnings": []}
    for mesh_obj in bpy.data.objects:
        if (
            mesh_obj.type != "MESH"
            or not mesh_uses_armature_pair(mesh_obj, meta_obj, rig_obj)
        ):
            continue
        if (
            _m_common.id_data_is_library_linked(mesh_obj)
            or _m_common.id_data_is_library_linked(mesh_obj.data)
        ):
            result["warnings"].append(
                f"{mesh_obj.name}: linked Mesh data is read-only"
            )
            continue

        payload, entry = pair_vertex_group_entry(
            mesh_obj,
            pair_uid,
            create=False,
        )
        existing_rig_names = {
            str(item.get("rig", ""))
            for item in (entry or {}).get("bindings", [])
            if isinstance(item, dict) and item.get("rig")
        }
        subdivision_state = load_mesh_subdivide_weight_state(mesh_obj)
        bindings = []
        for source_name, destination_names in segment_map.items():
            stored_names = set(subdivision_state.get(source_name, ()))
            for rig_name in destination_names:
                meta_name = (
                    rig_name[len(_m_common.DEF_PREFIX):]
                    if rig_name.startswith(_m_common.DEF_PREFIX)
                    else source_name
                )
                is_known = (
                    mark_all_generated
                    or rig_name in existing_rig_names
                    or rig_name in stored_names
                )
                if not is_known:
                    continue
                if (
                    mesh_obj.vertex_groups.get(rig_name) is None
                    and mesh_obj.vertex_groups.get(meta_name) is None
                ):
                    continue
                bindings.append((source_name, meta_name, rig_name))
        if not bindings:
            continue
        if record_mesh_vertex_group_bindings(
            mesh_obj,
            meta_obj,
            rig_obj,
            bindings,
        ):
            result["objects"] += 1
            result["bindings"] += len(bindings)
        else:
            result["warnings"].append(
                f"{mesh_obj.name}: vertex-group binding state could not be stored"
            )
    return result

def subdivide_proxy_binding_groups(entry):
    grouped = {}
    for binding in entry.get("bindings", ()):
        if not isinstance(binding, dict):
            continue
        source_name = str(binding.get("source", ""))
        meta_name = str(binding.get("meta", ""))
        rig_name = str(binding.get("rig", ""))
        if source_name and meta_name and rig_name and meta_name != source_name:
            grouped.setdefault(source_name, []).append((meta_name, rig_name))
    return {
        source_name: bindings
        for source_name, bindings in grouped.items()
        if len(bindings) > 1
    }

def create_meta_subdivide_weight_proxies(mesh_obj, entry):
    proxy_names = set(entry.get("subdivide_proxies", ()))
    changed = False
    warnings = []
    sources = subdivide_proxy_binding_groups(entry)
    batch = _WeightBatch(mesh_obj, (name for bindings in sources.values() for name, _ in bindings))
    for source_name, bindings in sources.items():
        segment_groups = [
            mesh_obj.vertex_groups.get(meta_name)
            for meta_name, _rig_name in bindings
        ]
        segment_groups = [group for group in segment_groups if group is not None]
        if not segment_groups:
            continue
        proxy_group = mesh_obj.vertex_groups.get(source_name)
        if proxy_group is not None and source_name in proxy_names:
            # Already in META: preserve edits to the aggregate instead of
            # rebuilding it from stale segment weights on a repeated switch.
            continue
        if proxy_group is not None and source_name not in proxy_names:
            warnings.append(
                f"{mesh_obj.name}: existing user group {source_name} was preserved"
            )
            continue
        if proxy_group is not None and getattr(proxy_group, "lock_weight", False):
            warnings.append(
                f"{mesh_obj.name}: locked META proxy group {source_name} was preserved"
            )
            continue
        if proxy_group is None:
            proxy_group = mesh_obj.vertex_groups.new(name=source_name)
            proxy_names.add(source_name)
            changed = True
        totals = {}
        for group in segment_groups:
            for index, weight in batch.read(group).items():
                totals[index] = totals.get(index, 0.0) + weight
        batch.replace(proxy_group, totals)
        changed = True
    normalized = sorted(proxy_names)
    if list(entry.get("subdivide_proxies", ())) != normalized:
        entry["subdivide_proxies"] = normalized
        changed = True
    return changed, warnings

def restore_rig_subdivide_weights_from_proxies(mesh_obj, rig_obj, mesh_world, entry, deferred=()):
    proxy_names = set(entry.get("subdivide_proxies", ()))
    if not proxy_names:
        return False, []
    mesh_to_rig = rig_obj.matrix_world.inverted_safe() @ mesh_world
    segment_map = rig_deform_segment_map(rig_obj)
    changed = False
    warnings = []
    sources = subdivide_proxy_binding_groups(entry)
    names = {name for src, bindings in sources.items() if src in proxy_names and src not in deferred
             for pair in bindings for name in pair}
    batch = _WeightBatch(mesh_obj, names | proxy_names)
    for source_name, bindings in sources.items():
        if source_name not in proxy_names or source_name in deferred:
            continue
        segment_names = segment_map.get(source_name)
        if segment_names and len(segment_names) > 1:
            # The binding history is sorted by name and can retain removed
            # segments. Use the current spatial order, including after renames.
            by_rig_name = {rig_name: meta_name for meta_name, rig_name in bindings}
            if all(name in by_rig_name for name in segment_names):
                bindings = [(by_rig_name[name], name) for name in segment_names]
        proxy_group = mesh_obj.vertex_groups.get(source_name)
        if proxy_group is None:
            proxy_names.discard(source_name)
            changed = True
            continue
        segment_groups = [
            mesh_obj.vertex_groups.get(meta_name)
            or (None if proxy_group.lock_weight else mesh_obj.vertex_groups.get(rig_name))
            for meta_name, rig_name in bindings
        ]
        if not any(segment_groups):
            continue
        proxy_weights = batch.read(proxy_group)
        segment_weights = [batch.read(group) for group in segment_groups]
        unlocked_indices = [
            index
            for index, group in enumerate(segment_groups)
            if group is not None and not getattr(group, "lock_weight", False)
        ]
        # An untouched META proxy is the float32 sum of the segment weights.
        # Keep their precise ratios. Include erased vertices and only project
        # genuinely new paint; a changed segment layout must be reconciled.
        # Older files may only contain the binding list, not the segment map.
        unchanged_layout = (not segment_names or list(segment_names) == [name for _, name in bindings])
        destination_weights = {}
        projection = None
        for vertex_index in set(proxy_weights).union(*segment_weights):
            total = proxy_weights.get(vertex_index, 0.0)
            if unchanged_layout:
                previous = sum(w.get(vertex_index, 0.0) for w in segment_weights)
                if previous <= 1.0 + 1e-7 and _stored_weight(previous) == total:
                    continue
            if not destination_weights:
                destination_weights = {i: segment_weights[i].copy() for i in unlocked_indices}
            locked_total = sum(
                segment_weights[index].get(vertex_index, 0.0)
                for index, group in enumerate(segment_groups)
                if group is not None and getattr(group, "lock_weight", False)
            )
            available = max(0.0, total - locked_total)
            old_unlocked_total = sum(
                segment_weights[index].get(vertex_index, 0.0)
                for index in unlocked_indices
            )
            if old_unlocked_total > 1e-8:
                factors = {
                    index: segment_weights[index].get(vertex_index, 0.0)
                    / old_unlocked_total
                    for index in unlocked_indices
                }
            elif unlocked_indices:
                if projection is None:
                    projection = subdivide_weight_projection(
                        rig_obj, segment_names or [name for _, name in bindings], mesh_to_rig,
                    )
                factor = projection(mesh_obj.data.vertices[vertex_index].co) if projection is not None else 0.0
                all_factors = subdivide_weight_factors(
                    factor,
                    len(segment_groups),
                )
                factor_total = sum(all_factors[index] for index in unlocked_indices)
                factors = {
                    index: (
                        all_factors[index] / factor_total
                        if factor_total > 1e-8
                        else (1.0 if index == unlocked_indices[0] else 0.0)
                    )
                    for index in unlocked_indices
                }
            else:
                factors = {}
            for index in unlocked_indices:
                destination_weights[index][vertex_index] = (
                    available * factors.get(index, 0.0)
                )
        for index, desired in destination_weights.items():
            batch.replace(segment_groups[index], desired)
        if getattr(proxy_group, "lock_weight", False):
            warnings.append(
                f"{mesh_obj.name}: locked META proxy group {source_name} was preserved"
            )
        else:
            mesh_obj.vertex_groups.remove(proxy_group)
            proxy_names.discard(source_name)
        changed = True
    normalized = sorted(proxy_names)
    if list(entry.get("subdivide_proxies", ())) != normalized:
        entry["subdivide_proxies"] = normalized
        changed = True
    return changed, warnings

def paired_mesh_parent_bone(mesh, meta_obj, rig_obj, target):
    current = mesh.parent_bone
    names = target.data.bones
    if current in names:
        return current
    if target == rig_obj:
        return next((name for name in (
            _m_common.generated_bone_name(_m_common.DEF_PREFIX, current),
            _m_common.generated_segment_bone_name(_m_common.DEF_PREFIX, current, 0, 2),
        ) if name in names), "")
    if target == meta_obj and current.startswith(_m_common.DEF_PREFIX):
        source = current[len(_m_common.DEF_PREFIX):]
        if source in names:
            return source
        base, side = _m_common.split_side_suffix(source)
        stem, _, segment = base.rpartition(".")
        if segment.isdigit() and len(segment) == 3 and stem + side in names:
            return stem + side
    return ""


def reparent_bone_bound_mesh(mesh, target, bone, world_matrix):
    mesh.parent = target
    mesh.parent_bone = bone
    view_layer = bpy.context.view_layer
    if view_layer and mesh.name in view_layer.objects:
        view_layer.update()
        current = mesh.matrix_world.copy()
        if any(abs(a - b) > 1e-6 for ra, rb in zip(current, world_matrix) for a, b in zip(ra, rb)):
            basis = mesh.matrix_basis.copy()
            mesh.matrix_parent_inverse = (mesh.matrix_parent_inverse @ basis @ current.inverted_safe()
                                          @ world_matrix @ basis.inverted_safe())
    else:
        mesh.matrix_world = world_matrix


def set_pair_vertex_group_mode(meta_obj, rig_obj, mode, discover=False, defer_collapses=(),
                               keep_weights=None, restore_proxy_weights=True):
    """Switch managed mesh bindings and optionally reconcile META proxy weights."""
    mode = str(mode or "").upper()
    result = {
        "objects": 0,
        "renamed": 0,
        "rebound": 0,
        "conflicts": [],
        "warnings": [],
    }
    if mode not in {"META", "RIG"}:
        result["warnings"].append(f"Unsupported vertex-group mode: {mode}")
        return result
    pair_uid = _m_pairing.ensure_rig_pair_identity(meta_obj, rig_obj)
    if not pair_uid:
        result["warnings"].append("META/RIG pair identity is unavailable")
        return result
    if discover:
        discovered = refresh_pair_vertex_group_bindings(
            meta_obj,
            rig_obj,
            mark_all_generated=True,
        )
        result["warnings"].extend(discovered["warnings"])

    for mesh_obj in bpy.data.objects:
        if (
            mesh_obj.type != "MESH"
            or not mesh_uses_armature_pair(mesh_obj, meta_obj, rig_obj)
        ):
            continue
        if (
            _m_common.id_data_is_library_linked(mesh_obj)
            or _m_common.id_data_is_library_linked(mesh_obj.data)
        ):
            warning = f"{mesh_obj.name}: linked Mesh data is read-only"
            if warning not in result["warnings"]:
                result["warnings"].append(warning)
            continue

        target_armature = meta_obj if mode == "META" else rig_obj
        pair_objects = {meta_obj, rig_obj}
        armature_modifiers = [
            modifier
            for modifier in mesh_obj.modifiers
            if modifier.type == "ARMATURE" and modifier.object in pair_objects
        ]
        binding_changed = False
        world_matrix = mesh_obj.matrix_world.copy()
        source_armature = (
            mesh_obj.parent
            if mesh_obj.parent in pair_objects
            else next(
                (
                    modifier.object
                    for modifier in armature_modifiers
                    if modifier.object != target_armature
                ),
                target_armature,
            )
        )
        target_world_matrix = (
            target_armature.matrix_world
            @ source_armature.matrix_world.inverted_safe()
            @ world_matrix
            if source_armature != target_armature
            else world_matrix
        )
        try:
            if mesh_obj.parent in pair_objects:
                if mesh_obj.parent != target_armature:
                    if mesh_obj.parent_type == "BONE":
                        matched = paired_mesh_parent_bone(mesh_obj, meta_obj, rig_obj, target_armature)
                        if matched:
                            reparent_bone_bound_mesh(mesh_obj, target_armature, matched, target_world_matrix)
                            binding_changed = True
                        else:
                            result["warnings"].append(f"{mesh_obj.name}: paired parent bone was not found")
                    else:
                        # Blender resets the parent inverse on assignment. FBX
                        # meshes can store their entire unit/axis conversion
                        # here. Preserve it without decomposing the world TRS.
                        inverse = mesh_obj.matrix_parent_inverse.copy()
                        mesh_obj.parent = target_armature
                        mesh_obj.matrix_parent_inverse = inverse
                        binding_changed = True
            elif source_armature != target_armature:
                # With only an Armature modifier keep the user's object
                # hierarchy. A newly assigned parent can introduce shear
                # or move a mesh even when the armatures are aligned.
                if any(abs(a - b) > 1e-6 for ra, rb in zip(world_matrix, target_world_matrix) for a, b in zip(ra, rb)):
                    mesh_obj.matrix_world = target_world_matrix
                    binding_changed = True
            for modifier in armature_modifiers:
                if modifier.object != target_armature:
                    modifier.object = target_armature
                    binding_changed = True
        except (AttributeError, RuntimeError, TypeError, ValueError) as error:
            try:
                mesh_obj.matrix_world = world_matrix
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
            result["warnings"].append(
                f"{mesh_obj.name}: Armature binding could not be switched: {error}"
            )
        if binding_changed:
            result["rebound"] += 1

        payload, entry = pair_vertex_group_entry(
            mesh_obj,
            pair_uid,
            create=False,
        )
        if entry is None:
            continue

        proxy_changed = False
        deferred = set()
        if mode == "RIG" and restore_proxy_weights:
            if defer_collapses:
                deferred = {str(item.get("source") or "") for item in entry["bindings"]
                            if isinstance(item, dict) and str(item.get("source") or "") in defer_collapses
                            and item.get("meta") != item.get("source")}
            proxy_changed, proxy_warnings = (
                restore_rig_subdivide_weights_from_proxies(
                    mesh_obj,
                    rig_obj,
                    target_world_matrix,
                    entry,
                    deferred | (keep_weights or {}).get(mesh_obj.name, set()),
                )
            )
            result["warnings"].extend(proxy_warnings)

        operations = []
        for binding in entry.get("bindings", []):
            if not isinstance(binding, dict):
                continue
            meta_name = str(binding.get("meta", ""))
            rig_name = str(binding.get("rig", ""))
            if not meta_name or not rig_name or meta_name == rig_name:
                continue
            if mode == "RIG" and meta_name in deferred and meta_name == binding.get("source"):
                # Full Generate must see the original META weights, including
                # intentional zeroes, before it retires the old segment groups.
                continue
            current_name = rig_name if mode == "META" else meta_name
            destination_name = meta_name if mode == "META" else rig_name
            current_group = mesh_obj.vertex_groups.get(current_name)
            destination_group = mesh_obj.vertex_groups.get(destination_name)
            if current_group is None:
                continue
            if destination_group is not None and destination_group != current_group:
                result["conflicts"].append(
                    f"{mesh_obj.name}: {current_name} -> {destination_name}"
                )
                continue
            operations.append((current_group, destination_name))

        if operations:
            temporary = []
            try:
                for group, destination_name in operations:
                    original_name = group.name
                    temp_name = f"__SHOT_RIG_VG_{uuid.uuid4().hex}"
                    group.name = temp_name
                    temporary.append((group, original_name, destination_name))
                for group, _original_name, destination_name in temporary:
                    group.name = destination_name
                    result["renamed"] += 1
                remap_mesh_vertex_group_references(mesh_obj, {
                    original: destination for _group, original, destination in temporary
                })
                result["objects"] += 1
            except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                for group, original_name, _destination_name in temporary:
                    try:
                        group.name = original_name
                    except (AttributeError, RuntimeError, TypeError, ValueError):
                        pass
                result["warnings"].append(f"{mesh_obj.name}: {error}")

        if mode == "META":
            created_proxy, proxy_warnings = create_meta_subdivide_weight_proxies(
                mesh_obj,
                entry,
            )
            proxy_changed = proxy_changed or created_proxy
            result["warnings"].extend(proxy_warnings)

        if entry.get("mode") != mode or proxy_changed:
            entry["mode"] = mode
            if not save_mesh_vertex_group_bindings(mesh_obj, payload):
                result["warnings"].append(
                    f"{mesh_obj.name}: vertex-group mode could not be stored"
                )
    return result

def vertex_group_switch_warning(result):
    messages = list(result.get("warnings", ()))
    conflicts = result.get("conflicts", ())
    if conflicts:
        messages.append(
            "existing user groups were preserved: " + "; ".join(conflicts[:5])
        )
    return "; ".join(messages[:6])

def collapse_obsolete_subdivide_weights(mesh, meta_obj, rig_obj, segment_map, keep_sources=()):
    """Consolidate only recorded, now-obsolete segments of a surviving DEF."""
    state = load_mesh_subdivide_weight_state(mesh)
    payload, entry = pair_vertex_group_entry(mesh, str(rig_obj.get(_m_common.PAIR_UID_KEY, "")))
    bindings = entry["bindings"] if entry else ()
    historical = {
        source: {name: name[len(_m_common.DEF_PREFIX):] if name.startswith(_m_common.DEF_PREFIX) else ""
                 for name in names}
        for source, names in state.items() if len(segment_map.get(source, ())) == 1
    }
    for item in bindings:
        if not isinstance(item, dict):
            continue
        source, name, alias = (str(item.get(key) or "") for key in ("source", "rig", "meta"))
        if len(segment_map.get(source, ())) == 1 and name and alias and alias != source:
            historical.setdefault(source, {})[name] = alias
    if not historical:
        return set(), 0, []

    active_names = {name for names in segment_map.values() for name in names}
    protected_names = active_names | set(meta_obj.data.bones.keys())
    handled, retired, collapsed, warnings = set(), {}, 0, []
    for source, names in historical.items():
        if source in keep_sources:
            continue
        target_name, = segment_map[source]
        obsolete = {name: alias for name, alias in names.items()
                    if name not in active_names and name.startswith(_m_common.DEF_PREFIX)}
        if not obsolete:
            continue
        handled.add(source)
        old_groups = {}
        ambiguous = False
        for name, alias in obsolete.items():
            candidates = [mesh.vertex_groups.get(key)
                          for key in dict.fromkeys((name, alias))
                          if key and key not in protected_names]
            candidates = [group for group in candidates if group is not None]
            if len(candidates) > 1:
                ambiguous = True
            old_groups.update((group.name, group) for group in candidates)
        source_group = mesh.vertex_groups.get(source) if source not in active_names else None
        target = mesh.vertex_groups.get(target_name)
        groups = [*old_groups.values(), source_group, target]
        if ambiguous or any(group is not None and group.lock_weight for group in groups):
            reason = "conflicting segment groups" if ambiguous else "locked groups"
            warnings.append(f"{mesh.name}: {reason} preserved for {source}")
            continue

        # A META source/proxy includes intentional zeroes. Otherwise keep any
        # weights already present on the active DEF and fill uncovered vertices
        # from the recorded segments, without adding a duplicate influence.
        if old_groups or source_group is not None:
            if source_group is not None:
                totals = vertex_group_weight_array(mesh, source_group)
            else:
                totals = [0.0] * len(mesh.data.vertices)
                for group in old_groups.values():
                    for index, weight in enumerate(vertex_group_weight_array(mesh, group)):
                        totals[index] += weight
                if target is not None:
                    for index, weight in enumerate(vertex_group_weight_array(mesh, target)):
                        if weight > 1e-8:
                            totals[index] = weight
            remove_names = set(old_groups)
            if source_group is not None:
                remove_names.add(source)
            created = target is None
            try:
                if created:
                    target = mesh.vertex_groups.new(name=target_name)
                set_vertex_group_weight_array(mesh, target, totals)
                remap_mesh_vertex_group_references(mesh, dict.fromkeys(remove_names, target_name))
                for name in remove_names:
                    mesh.vertex_groups.remove(mesh.vertex_groups[name])
            except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                if created and target is not None:
                    mesh.vertex_groups.remove(target)
                warnings.append(f"{mesh.name}: could not consolidate {source}: {error}")
                continue
            collapsed += 1
        retired[source] = set(obsolete)
        state.pop(source, None)

    if retired:
        if not _m_common.set_id_property(mesh, _m_common.MESH_SUBDIVIDE_WEIGHT_GROUPS_KEY,
                               json.dumps(state, ensure_ascii=False, sort_keys=True)):
            warnings.append(f"{mesh.name}: subdivision history could not be updated")
        if entry:
            entry["bindings"] = [item for item in bindings
                                 if not isinstance(item, dict)
                                 or item.get("rig") not in retired.get(str(item.get("source") or ""), ())]
            entry["subdivide_proxies"] = [source for source in entry.get("subdivide_proxies", ())
                                          if source not in retired]
            if not save_mesh_vertex_group_bindings(mesh, payload):
                warnings.append(f"{mesh.name}: vertex-group binding history could not be updated")
    return handled, collapsed, warnings

def sync_generated_meta_weights(meta_obj, rig_obj, keep_weights=None):
    """Discover new skin groups against the rebuilt rig, on full generation."""
    segment_map = rig_deform_segment_map(rig_obj)
    updated_groups = 0
    collapsed_groups = 0
    handled_by_mesh = {}
    warnings = []
    for mesh_obj in bpy.data.objects:
        if (
            mesh_obj.type != "MESH"
            or not mesh_uses_armature_pair(mesh_obj, meta_obj, rig_obj)
            or _m_common.id_data_is_library_linked(mesh_obj)
            or _m_common.id_data_is_library_linked(mesh_obj.data)
        ):
            continue
        keep_sources = (keep_weights or {}).get(mesh_obj.name, ())
        handled, collapsed, collapse_warnings = collapse_obsolete_subdivide_weights(
            mesh_obj, meta_obj, rig_obj, segment_map, keep_sources,
        )
        collapsed_groups += collapsed
        if handled:
            handled_by_mesh[mesh_obj.name] = handled
        warnings.extend(collapse_warnings)
        for source_name, destination_names in segment_map.items():
            # Subdivision has its own weight redistribution/proxy logic below.
            if len(destination_names) != 1 or source_name in handled or source_name in keep_sources:
                continue
            destination_name = destination_names[0]
            if destination_name == source_name:
                continue
            source_group = mesh_obj.vertex_groups.get(source_name)
            destination_group = mesh_obj.vertex_groups.get(destination_name)
            if source_group is None or destination_group is None:
                continue
            if source_group.lock_weight or destination_group.lock_weight:
                warnings.append(
                    f"{mesh_obj.name}: locked weights preserved for {source_name}"
                )
                continue
            try:
                weights = vertex_group_weight_array(mesh_obj, source_group)
                set_vertex_group_weight_array(mesh_obj, destination_group, weights)
                remap_mesh_vertex_group_references(mesh_obj, {source_name: destination_name})
                mesh_obj.vertex_groups.remove(source_group)
                updated_groups += 1
            except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                warnings.append(f"{mesh_obj.name}: {source_name}: {error}")
    result = set_pair_vertex_group_mode(
        meta_obj, rig_obj, "RIG", discover=True,
        defer_collapses=set().union(*handled_by_mesh.values()),
        keep_weights=keep_weights,
    )
    result["updated_weights"] = updated_groups
    result["collapsed_weights"] = collapsed_groups
    result["handled_subdivide_collapses"] = handled_by_mesh
    result["warnings"].extend(warnings)
    return result

def iter_apply_existing_def_weights(mesh, rig, source, destinations):
    """Apply one META group to the existing DEF layout without resplitting the rig."""
    groups = [mesh.vertex_groups.get(name) for name in destinations]
    if source.lock_weight:
        return False
    if len(groups) == 1 and groups[0] is None:
        old_name = source.name
        source.name = destinations[0]
        remap_mesh_vertex_group_references(mesh, {old_name: source.name})
        return True

    locked = [i for i, group in enumerate(groups) if group is not None and group.lock_weight]
    unlocked = [i for i in range(len(groups)) if i not in locked]
    projection = (subdivide_weight_projection(rig, destinations, rig.matrix_world.inverted_safe() @ mesh.matrix_world)
                  if len(groups) > 1 else None)
    if len(groups) > 1 and projection is None:
        return False
    slot_by_group = {group.index: i for i, group in enumerate(groups) if group is not None}
    source_index = source.index
    deltas = [[] for _ in groups]
    for vertex in mesh.data.vertices:
        current = [0.0] * len(groups)
        total = 0.0
        for assignment in vertex.groups:
            if assignment.group == source_index:
                total = assignment.weight
            elif (slot := slot_by_group.get(assignment.group)) is not None:
                current[slot] = assignment.weight
        available = total - sum(current[i] for i in locked)
        # If locked weights cannot accommodate this edit, leave the entire
        # source untouched and keep the META group for a later retry.
        if available < -1e-7 or (available > 1e-7 and not unlocked):
            return False
        if available > 1e-8:
            factors = current
            denominator = sum(factors[i] for i in unlocked)
            if denominator <= 1e-8:
                factors = subdivide_weight_factors(projection(vertex.co) if projection else 0.0, len(groups))
                denominator = sum(factors[i] for i in unlocked)
        else:
            factors, denominator = current, 0.0
        for i in unlocked:
            desired = (available * factors[i] / denominator if denominator > 1e-8
                       else max(0.0, available) if i == unlocked[0] else 0.0)
            if abs(desired - current[i]) > 1e-7:
                deltas[i].append((vertex.index, desired))
        if vertex.index % 4096 == 4095:
            yield

    for i in unlocked:
        group = groups[i]
        if group is None:
            group = mesh.vertex_groups.new(name=destinations[i])
        edits = deltas[i]
        for start in range(0, len(edits), 2048):
            batch = {}
            for index, value in edits[start:start + 2048]:
                batch.setdefault(value, []).append(index)
            for value, indices in batch.items():
                if value > 1e-8:
                    group.add(indices, value, "REPLACE")
                else:
                    group.remove(indices)
            yield
    # A segmented aggregate isn't a real DEF binding and has no single
    # corresponding destination for group references.
    if len(destinations) == 1:
        remap_mesh_vertex_group_references(mesh, {source.name: destinations[0]})
    mesh.vertex_groups.remove(source)
    return True


def iter_refresh_existing_def_weights(meta, rig, rules, rule_map):
    """Only process authored META groups, not weights already in the RIG layout."""
    result = set_pair_vertex_group_mode(meta, rig, "RIG", restore_proxy_weights=False)
    result["updated_weights"] = 0
    protected = kept_rig_weight_bindings(meta, rig, rules)
    segments = rig_deform_segment_map(rig)
    pair_uid = str(rig.get(_m_common.PAIR_UID_KEY, ""))
    users_by_data = {}
    for mesh in bpy.data.objects:
        if (mesh.type != "MESH" or not mesh_uses_armature_pair(mesh, meta, rig)
                or not _m_common.id_data_is_editable(mesh) or not _m_common.id_data_is_editable(mesh.data)):
            continue
        users_by_data.setdefault(mesh.data, []).append(mesh)
    for users in users_by_data.values():
        mesh = users[0]
        entries = [(user, *pair_vertex_group_entry(user, pair_uid)) for user in users]
        proxies = {name for _, _, entry in entries for name in (entry or {}).get("subdivide_proxies", ())}
        consumed = set()
        bindings = []
        for name in tuple(mesh.vertex_groups.keys()):
            destinations = segments.get(name)
            if not destinations or name in destinations or name in protected.get(mesh.name, ()):
                continue
            if len(destinations) > 1 and name not in proxies and not getattr(rule_map.get(name), "subdivide_weights", False):
                continue
            if not all(destination in rig.data.bones for destination in destinations):
                continue
            source = mesh.vertex_groups.get(name)
            if source is None:
                continue
            try:
                updated = yield from iter_apply_existing_def_weights(mesh, rig, source, destinations)
            except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                result["warnings"].append(f"{mesh.name}: {name}: {error}")
                continue
            if not updated:
                result["warnings"].append(f"{mesh.name}: locked or unavailable weights preserved for {name}")
                continue
            result["updated_weights"] += 1
            consumed.add(name)
            bindings.extend((name, destination.removeprefix(_m_common.DEF_PREFIX), destination)
                            for destination in destinations)
            yield
        if bindings:
            for user, payload, entry in entries:
                previous = set((entry or {}).get("subdivide_proxies", ()))
                if consumed & previous:
                    entry["subdivide_proxies"] = sorted(previous - consumed)
                    save_mesh_vertex_group_bindings(user, payload)
                record_mesh_vertex_group_bindings(user, meta, rig, bindings, mode="RIG")
                if user != mesh:
                    remap_mesh_vertex_group_references(user, {
                        source: destination for source, _alias, destination in bindings
                        if len(segments[source]) == 1
                    })
            resolved = {f"{user.name}: {source} -> {destination}"
                        for user in users for source, _alias, destination in bindings}
            result["conflicts"] = [conflict for conflict in result["conflicts"] if conflict not in resolved]
    return result


def subdivide_weight_projection(rig_obj, segment_names, mesh_to_rig):
    """Project mesh rest vertices along the generated DEF chain in RIG space."""
    if not segment_names:
        return None
    first = rig_obj.data.bones.get(segment_names[0])
    last = rig_obj.data.bones.get(segment_names[-1])
    if first is None or last is None:
        return None
    head = first.head_local
    axis = last.tail_local - head
    length_squared = axis.length_squared
    if length_squared <= 1e-12:
        return lambda _point: 0.0
    axis /= length_squared
    return lambda point: (mesh_to_rig @ point - head).dot(axis)

def _subdivide_candidates(source_name, destination_names, stored_names):
    base = _m_common.generated_bone_name(_m_common.DEF_PREFIX, source_name)
    return list(dict.fromkeys([*stored_names, source_name, base, *destination_names]))


def redistribute_mesh_subdivide_source_weights(
    mesh_obj,
    rig_obj,
    source_name,
    destination_names,
    stored_names,
    batch=None,
):
    # META can be parked beside the character. The mesh is bound to RIG by
    # this stage, so its transform must be compared to the generated rig.
    mesh_to_rig = rig_obj.matrix_world.inverted_safe() @ mesh_obj.matrix_world
    projection = subdivide_weight_projection(rig_obj, destination_names, mesh_to_rig)
    if projection is None:
        return None

    base_name = _m_common.generated_bone_name(_m_common.DEF_PREFIX, source_name)
    candidate_names = _subdivide_candidates(source_name, destination_names, stored_names)
    if batch is None:
        batch = _WeightBatch(mesh_obj, candidate_names)
    source_groups = [
        mesh_obj.vertex_groups.get(group_name)
        for group_name in candidate_names
    ]
    source_groups = [group for group in source_groups if group is not None]
    source_weights = {
        group.name: batch.read(group)
        for group in source_groups
    }

    created_count = 0
    destination_groups = []
    for group_name in destination_names:
        group = mesh_obj.vertex_groups.get(group_name)
        if group is None:
            group = mesh_obj.vertex_groups.new(name=group_name)
            created_count += 1
        destination_groups.append(group)

    locked_groups = {
        group.name: group
        for group in source_groups + destination_groups
        if getattr(group, "lock_weight", False)
    }
    locked_weights = {name: batch.read(group) for name, group in locked_groups.items()}
    unlocked_destinations = [
        (index, group)
        for index, group in enumerate(destination_groups)
        if group.name not in locked_groups
    ]

    totals = {}
    # A newly painted META source is authoritative, not an extra influence
    # to add to the previous generated segments. Without a source, reconstruct
    # its total from the existing segment groups (including locked ones).
    authoritative_name = next((name for name in (source_name, base_name)
                               if name in source_weights), None)
    total_arrays = ([source_weights[authoritative_name]] if authoritative_name
                    else source_weights.values())
    for weights in total_arrays:
        for vertex_index, weight in weights.items():
            totals[vertex_index] = totals.get(vertex_index, 0.0) + weight

    locked_totals = {}
    for weights in locked_weights.values():
        for vertex_index, weight in weights.items():
            locked_totals[vertex_index] = locked_totals.get(vertex_index, 0.0) + weight

    if authoritative_name and (
        authoritative_name in locked_groups or any(
            locked > totals.get(i, 0.0) + 1e-7 for i, locked in locked_totals.items())
    ):
        return {
            "created": created_count, "removed": 0, "locked": len(locked_groups),
            "vertices": 0, "managed_names": list(candidate_names),
            "warning": f"{mesh_obj.name}: locked groups prevent redistribution of {source_name}; weights preserved",
        }

    has_available_weight = any(
        total - locked_totals.get(i, 0.0) > 1e-8 for i, total in totals.items()
    )
    if has_available_weight and not unlocked_destinations:
        return {
            "created": created_count,
            "removed": 0,
            "locked": len(locked_groups),
            "vertices": 0,
            "managed_names": list(dict.fromkeys(
                list(destination_names) + list(locked_groups)
            )),
            "warning": (
                f"{mesh_obj.name}: all destination groups for "
                f"{source_name} are locked"
            ),
        }

    destination_weights = {
        group.name: {}
        for _index, group in unlocked_destinations
    }
    for vertex_index, total in totals.items():
        available = total - locked_totals.get(vertex_index, 0.0)
        if available <= 1e-8:
            continue
        factor = projection(mesh_obj.data.vertices[vertex_index].co)
        factors = subdivide_weight_factors(
            factor,
            len(destination_groups),
        )
        unlocked_factor_total = sum(
            factors[index]
            for index, _group in unlocked_destinations
        )
        if unlocked_factor_total <= 1e-8:
            nearest_index, nearest_group = min(
                unlocked_destinations,
                key=lambda item: abs(
                    (item[0] + 0.5) / len(destination_groups)
                    - min(1.0, max(0.0, factor))
                ),
            )
            destination_weights[nearest_group.name][vertex_index] = available
            continue
        for destination_index, destination_group in unlocked_destinations:
            destination_weights[destination_group.name][vertex_index] = (
                available
                * factors[destination_index]
                / unlocked_factor_total
            )

    for _index, destination_group in unlocked_destinations:
        batch.replace(destination_group, destination_weights[destination_group.name])

    destination_name_set = set(destination_names)
    removed_count = 0
    for group in list(source_groups):
        if (
            group.name not in destination_name_set
            and group.name not in locked_groups
        ):
            batch.groups[group.name].clear()
            mesh_obj.vertex_groups.remove(group)
            removed_count += 1

    managed_names = list(destination_names)
    managed_names.extend(
        group_name
        for group_name in locked_groups
        if group_name not in destination_name_set
    )
    return {
        "created": created_count,
        "removed": removed_count,
        "locked": len(locked_groups),
        "vertices": sum(total > 1e-8 for total in totals.values()),
        "managed_names": list(dict.fromkeys(managed_names)),
        "warning": "",
    }

def redistribute_subdivide_weights(meta_obj, rig_obj, rules, handled_collapses=None, keep_weights=None):
    segment_map = rig_deform_segment_map(rig_obj)
    rule_map = _m_rig_model.build_rule_map(meta_obj, rules)
    enabled_sources = {
        source_name: destination_names
        for source_name, destination_names in segment_map.items()
        if (
            source_name in rule_map
            and rule_map[source_name].deform
            and rule_map[source_name].subdivide_weights
        )
    }
    result = {
        "objects": 0,
        "groups_created": 0,
        "groups_removed": 0,
        "locked_groups": 0,
        "vertices": 0,
        "warnings": [],
    }
    if not enabled_sources:
        return result

    for mesh_obj in bpy.data.objects:
        if (
            mesh_obj.type != "MESH"
            or not mesh_uses_armature_pair(mesh_obj, meta_obj, rig_obj)
        ):
            continue
        if (
            _m_common.id_data_is_library_linked(mesh_obj)
            or _m_common.id_data_is_library_linked(mesh_obj.data)
        ):
            result["warnings"].append(
                f"{mesh_obj.name}: linked Mesh data is read-only"
            )
            continue
        state = load_mesh_subdivide_weight_state(mesh_obj)
        object_changed = False
        handled = (handled_collapses or {}).get(mesh_obj.name, ())
        keep_sources = (keep_weights or {}).get(mesh_obj.name, ())
        batch = _WeightBatch(mesh_obj, (
            name for source, destinations in enabled_sources.items()
            if source not in handled and source not in keep_sources
            for name in _subdivide_candidates(source, destinations, state.get(source, ()))
        ))
        for source_name, destination_names in enabled_sources.items():
            if source_name in handled or source_name in keep_sources:
                continue
            try:
                source_result = redistribute_mesh_subdivide_source_weights(
                    mesh_obj,
                    rig_obj,
                    source_name,
                    destination_names,
                    state.get(source_name, ()),
                    batch=batch,
                )
            except (AttributeError, RuntimeError, TypeError, ValueError) as error:
                result["warnings"].append(
                    f"{mesh_obj.name}: {source_name}: {error}"
                )
                continue
            if source_result is None:
                continue
            state[source_name] = source_result["managed_names"]
            result["groups_created"] += source_result["created"]
            result["groups_removed"] += source_result["removed"]
            result["locked_groups"] += source_result["locked"]
            result["vertices"] += source_result["vertices"]
            if source_result["warning"]:
                result["warnings"].append(source_result["warning"])
            object_changed = True
        if object_changed:
            if _m_common.set_id_property(
                mesh_obj,
                _m_common.MESH_SUBDIVIDE_WEIGHT_GROUPS_KEY,
                json.dumps(state, ensure_ascii=False, sort_keys=True),
            ):
                result["objects"] += 1
            else:
                result["warnings"].append(
                    f"{mesh_obj.name}: weight state could not be stored"
                )
    return result


# Runtime dependencies are imported after definitions to break import cycles.
from . import common as _m_common
from . import pairing as _m_pairing
from . import rig_model as _m_rig_model
from . import rules as _m_rules

from .common import bl_info
