"""Placements of 3D items in a scene view (ADR 0034): how one item sits in the view's
scene, per item key, from the view's ``params.placements``.

An item's point goes to the scene, innermost first: its up (the placement's, else the
file's declared up, else the view-wide ``up``) turns that axis to the scene's +Y; then
``scale``; then ``rotation`` (degrees about X, then Y, then Z); then ``position``. The
page builds the same chain of nodes (``web/3d/main.js``); the host needs it to carry a
pick ray from the scene into an item's own coordinates, where its kd-tree is.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np

#: the up presets: the item axis that becomes the scene's +Y (right-handed, Y up)
UP_PRESETS = ("+x", "-x", "+y", "-y", "+z", "-z")
#: the view-wide ``up`` param's values, as presets
VIEW_UP = {"y": "+y", "z": "+z"}


def _rx(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)


def _ry(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)


def _rz(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


#: preset -> the rotation taking that item axis to +Y (the page's ``UP_TURNS`` agrees)
UP_ROTATIONS: dict[str, np.ndarray] = {
    "+y": np.eye(3),
    "-y": _rx(180),
    "+z": _rx(-90),
    "-z": _rx(90),
    "+x": _rz(90),
    "-x": _rz(-90),
}


def placements(params: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The view's placements by item key (only the well-formed entries)."""
    raw = params.get("placements")
    if not isinstance(raw, Mapping):
        return {}
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, Mapping)}


def effective_up(params: Mapping[str, Any], entry: Mapping[str, Any]) -> str:
    """The up preset an item stands on: its placement's, else its file's declared up,
    else the view-wide ``up``."""
    own = placements(params).get(str(entry.get("id", "")), {}).get("up")
    if own in UP_PRESETS:
        return str(own)
    declared = entry.get("up")
    if isinstance(declared, str) and declared in VIEW_UP:
        return VIEW_UP[declared]
    return VIEW_UP.get(str(params.get("up", "y")), "+y")


def _real(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x)


def _vec3(value: Any, default: float) -> np.ndarray:
    """A field as the page reads it (``web/3d/placement.js``'s ``vec3``): one finite
    number for all three, or exactly three finite numbers; anything else (a bool, a
    string, a nested list, a non-finite entry, another length) is the default."""
    if _real(value):
        return np.full(3, float(value))
    if isinstance(value, list | tuple) and len(value) == 3 and all(_real(x) for x in value):
        return np.asarray(value, dtype=np.float64)
    return np.full(3, default)


def item_matrix(params: Mapping[str, Any], entry: Mapping[str, Any]) -> np.ndarray:
    """The 4x4 matrix (column vectors) taking an item's own coordinates to the scene's."""
    p = placements(params).get(str(entry.get("id", "")), {})
    up = UP_ROTATIONS[effective_up(params, entry)]
    scale = np.diag(_vec3(p.get("scale"), 1.0))
    rx, ry, rz = _vec3(p.get("rotation"), 0.0)
    turn = _rz(rz) @ _ry(ry) @ _rx(rx)  # X first, then Y, then Z
    m = np.eye(4)
    m[:3, :3] = turn @ scale @ up
    m[:3, 3] = _vec3(p.get("position"), 0.0)
    return m


def to_item(
    matrix: np.ndarray, origin: Any, direction: Any
) -> tuple[np.ndarray, np.ndarray] | None:
    """A scene ray in an item's own coordinates (``matrix`` from :func:`item_matrix`);
    None when the item is flattened (a zero scale) and no ray can reach its points."""
    try:
        inv = np.linalg.inv(matrix)
    except np.linalg.LinAlgError:
        return None
    if not np.all(np.isfinite(inv)):
        return None
    o = inv @ np.append(np.asarray(origin, dtype=np.float64).reshape(3), 1.0)
    d = inv[:3, :3] @ np.asarray(direction, dtype=np.float64).reshape(3)
    return o[:3], d


def to_scene(matrix: np.ndarray, point: Any) -> np.ndarray:
    """An item's point in the scene's coordinates."""
    return (matrix @ np.append(np.asarray(point, dtype=np.float64).reshape(3), 1.0))[:3]


__all__ = [
    "UP_PRESETS",
    "UP_ROTATIONS",
    "effective_up",
    "item_matrix",
    "placements",
    "to_item",
    "to_scene",
]
