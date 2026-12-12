"""A triangle mesh cut by a level: where its triangles cross the level of a value each of its points holds.

A point's value is whatever the level is a level of: its height along a plane's normal (``points @ normal``), one of
its coordinates, its distance along a joint's axis. A point stands above the level when its value is greater, and
under it otherwise (a point on the level stands under), so a triangle the level crosses has exactly two of its edges
cut, each where its ends' values meet the level by linear interpolation. ``section`` gives those crossings as points,
every cut edge once for each triangle holding it; ``segments`` gives each crossed triangle's two as one segment. Cut
from the triangles rather than from a band of points, a section goes round a tube however far apart its loops of
vertices stand.

Owns: a triangle mesh's section by a level of a value its points hold (section, segments).
"""
from __future__ import annotations

import numpy as np

# A triangle's edges, each from its first corner toward its second, in the order a section lists their crossings
EDGES = ((0, 1), (1, 2), (2, 0))


def _cut(points, triangles, heights, level: float) -> tuple[np.ndarray, np.ndarray]:
    """Each crossed triangle's three edges: whether the level crosses each, ``(m, 3)``, and where, ``(m, 3, d)``
    (an uncut edge's row is its first corner). ``triangles`` None reads ``points`` as the triangles' corners,
    ``(m, 3, d)``, and ``heights`` as their corners' values, ``(m, 3)``. An edge is read from its lower point toward
    its higher, so the triangles either side of it cut it at the very same place. Refused where the shapes disagree,
    a triangle is not three whole indices of points that are there, or a corner's value or a crossed triangle's point is
    not a finite number."""
    points = np.asarray(points, dtype=np.float64)
    heights = np.asarray(heights, dtype=np.float64)
    if triangles is None:
        if points.ndim != 3 or points.shape[1] != 3 or heights.shape != points.shape[:2]:
            raise ValueError(f"a cut of corners needs them (m, 3, d) and their heights (m, 3), not {points.shape} and "
                             f"{heights.shape}.")
        triangles = np.arange(len(points) * 3).reshape(-1, 3)
        points, heights = points.reshape(-1, points.shape[2]), heights.reshape(-1)
    triangles = np.asarray(triangles)
    if triangles.size and triangles.dtype.kind not in "iu":
        raise ValueError(f"the triangles are indices of points, whole numbers, not {triangles.dtype}.")
    triangles = triangles.astype(np.intp)
    if points.ndim != 2 or triangles.ndim != 2 or triangles.shape[1] != 3 or heights.shape != points.shape[:1]:
        raise ValueError(f"a cut needs points (n, d), triangles (m, 3) and heights (n,), not {points.shape}, "
                         f"{triangles.shape} and {heights.shape}.")
    if len(triangles) and (triangles.min() < 0 or triangles.max() >= len(points)):
        raise ValueError(f"the triangles name points from {triangles.min()} to {triangles.max()}, and there are "
                         f"{len(points)}.")
    side = heights[triangles] - float(level)
    if not np.isfinite(side).all():
        raise ValueError(f"{int((~np.isfinite(side)).any(axis=1).sum())} triangles hold a corner whose height or the "
                         "level is not a finite number, which no level can be read against.")
    above = side > 0
    crossed = above.any(axis=1) & ~above.all(axis=1)
    triangles, side, above = triangles[crossed], side[crossed], above[crossed]
    if not np.isfinite(points[triangles]).all():
        raise ValueError("a triangle the level crosses holds a point that is not a finite number.")
    cuts = np.stack([above[:, i] != above[:, j] for i, j in EDGES], axis=1)
    ends = np.empty((len(triangles), 3, points.shape[1]))
    for k, (i, j) in enumerate(EDGES):
        # from the edge's lower point toward its higher, whichever way round this triangle holds it
        flip = triangles[:, i] > triangles[:, j]
        low, high = np.where(flip, triangles[:, j], triangles[:, i]), np.where(flip, triangles[:, i], triangles[:, j])
        rise_low, rise_high = np.where(flip, side[:, j], side[:, i]), np.where(flip, side[:, i], side[:, j])
        # a cut edge's ends stand either side of the level, so its rise is never zero
        share = np.divide(rise_low, rise_low - rise_high, out=np.zeros(len(triangles)), where=cuts[:, k])
        ends[:, k] = points[low] + share[:, None] * (points[high] - points[low])
    return cuts, ends


def section(points, triangles, heights, level: float = 0.0) -> np.ndarray:
    """Where ``triangles`` (rows of three ``points`` rows, ``points`` ``(n, d)``; None where ``points`` are the
    triangles' corners, ``(m, 3, d)``, and ``heights`` theirs) cross the level ``level`` of ``heights`` (one value a
    point), as points ``(k, d)``: every edge whose ends stand either side of it, cut there,
    once for each triangle holding it; the triangles' first edges' crossings first, then their second's, then their
    third's (``EDGES``)."""
    cuts, ends = _cut(points, triangles, heights, level)
    return np.concatenate([ends[cuts[:, k], k] for k in range(3)])


def segments(points, triangles, heights, level: float = 0.0) -> np.ndarray:
    """``section``'s crossings a triangle at a time: each triangle the level crosses, in ``triangles``' order, as the
    segment ``(2, d)`` between its two cut edges' crossings, in its edges' order (``EDGES``); ``(m, 2, d)``. A triangle
    with one corner on the level and the others above it gives a segment of no length at that corner."""
    cuts, ends = _cut(points, triangles, heights, level)
    return ends[cuts].reshape(-1, 2, ends.shape[2])
