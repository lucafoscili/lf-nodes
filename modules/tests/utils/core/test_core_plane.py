"""The core's plane cut: a triangle mesh's section by a level of a value its points hold, as points or segments."""
from __future__ import annotations

import numpy as np
import pytest

from modules.utils.core import plane

# A unit square in x and y, its two triangles meeting on the diagonal from (0, 0) to (1, 1)
SQUARE = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]])
HALVES = np.array([[0, 1, 2], [0, 2, 3]])


def tube(rings: int = 6, around: int = 12, radius: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
    """An open tube along z, from 0 to 1: ``rings`` loops of ``around`` points, each quad between them two triangles."""
    angle = np.linspace(0.0, 2 * np.pi, around, endpoint=False)
    points = np.array([[radius * np.cos(a), radius * np.sin(a), z]
                       for z in np.linspace(0.0, 1.0, rings) for a in angle])
    triangles = []
    for ring in range(rings - 1):
        for k in range(around):
            a, b = ring * around + k, ring * around + (k + 1) % around
            triangles += [[a, b, b + around], [a, b + around, a + around]]
    return points, np.array(triangles)


def test_a_square_cut_down_its_middle_lists_its_crossings_edge_by_edge() -> None:
    found = plane.section(SQUARE, HALVES, SQUARE[:, 0], 0.5)
    # the first edges' crossings (0-1, 0-2), then the second's (2-3: 1-2 stays at x = 1), then the third's (2-0: 3-0
    # stays at x = 0)
    assert np.allclose(found, [[0.5, 0.0, 0.0], [0.5, 0.5, 0.0], [0.5, 1.0, 0.0], [0.5, 0.5, 0.0]])


def test_segments_are_each_crossed_triangles_two_crossings_in_its_edges_order() -> None:
    found = plane.segments(SQUARE, HALVES, SQUARE[:, 0], 0.5)
    assert found.shape == (2, 2, 3)
    assert np.allclose(found[0], [[0.5, 0.0, 0.0], [0.5, 0.5, 0.0]])
    assert np.allclose(found[1], [[0.5, 0.5, 0.0], [0.5, 1.0, 0.0]])


@pytest.mark.parametrize("seed", range(4))
def test_every_crossing_stands_on_the_level_of_a_planes_height(seed: int) -> None:
    rng = np.random.default_rng(seed)
    points, triangles = rng.normal(size=(200, 3)), rng.integers(0, 200, size=(400, 3))
    normal = rng.normal(size=3)
    normal /= np.linalg.norm(normal)
    level = float(rng.normal() * 0.3)
    heights = points @ normal
    found = plane.segments(points, triangles, heights, level)
    assert len(found) > 0
    assert np.allclose(found @ normal, level)
    # each crossed triangle is one segment, and the points are the segments' ends by edge
    above = heights[triangles] > level
    assert len(found) == int((above.any(axis=1) & ~above.all(axis=1)).sum())
    assert len(plane.section(points, triangles, heights, level)) == 2 * len(found)


def test_a_tubes_section_is_one_closed_loop_round_it() -> None:
    points, triangles = tube()
    found = plane.segments(points, triangles, points[:, 2], 0.3)
    assert np.allclose(np.linalg.norm(found[..., :2], axis=-1).min(), 0.5 * np.cos(np.pi / 12))
    ends = [tuple(np.round(end, 9)) for end in found.reshape(-1, 3)]
    # every crossing is shared by the two segments either side of it, so the loop closes
    assert set(ends.count(end) for end in ends) == {2}
    assert len(set(ends)) == 12 * 2  # each ring's edges and each quad's diagonal crossed once round


def test_the_triangles_either_side_of_an_edge_cut_it_at_the_very_same_place() -> None:
    rng = np.random.default_rng(7)
    points, (heights, level) = rng.normal(size=(4, 3)) * 1e3, (rng.normal(size=4), 0.0)
    heights[[0, 2]], heights[[1, 3]] = -abs(heights[[0, 2]]), abs(heights[[1, 3]])  # 0 and 2 under, 1 and 3 above
    found = plane.section(points, np.array([[0, 1, 2], [2, 1, 3]]), heights, level)
    # four crossings: 0-1 and 3-2 once, and the shared edge 1-2 once by each triangle, held 1-2 by the first and 2-1 by
    # the second, bit for bit alike
    alike = (found[:, None] == found[None]).all(axis=-1).sum(axis=1)
    assert len(found) == 4 and sorted(alike.tolist()) == [1, 1, 2, 2]


def test_a_point_on_the_level_stands_under_it() -> None:
    triangle = np.array([[0, 1, 2]])
    corners = np.array([[0.0, 0.0], [1.0, 1.0], [2.0, 1.0]])
    # one corner on the level, the others above: two edges cut at that corner, a segment of no length there
    assert np.allclose(plane.segments(corners, triangle, corners[:, 1], 0.0), [[[0.0, 0.0], [0.0, 0.0]]])
    # one corner on the level, the others under it: nothing crosses
    assert plane.segments(corners, triangle, -corners[:, 1], 0.0).shape == (0, 2, 2)
    assert plane.section(corners, triangle, -corners[:, 1], 0.0).shape == (0, 2)


@pytest.mark.parametrize("seed", range(3))
def test_corners_cut_as_their_triangles_do(seed: int) -> None:
    rng = np.random.default_rng(seed)
    points, triangles = rng.normal(size=(60, 3)), rng.integers(0, 60, size=(90, 3))
    heights = points[:, 1]
    for cut in (plane.section, plane.segments):
        # alike to rounding: an edge of corners is read from its first corner, an indexed one from its lower point
        assert np.allclose(cut(points[triangles], None, heights[triangles], 0.1), cut(points, triangles, heights, 0.1),
                           rtol=0.0, atol=1e-12)


def test_corners_and_their_heights_must_agree() -> None:
    with pytest.raises(ValueError, match=r"\(2, 3, 2\) and \(2, 2\)"):
        plane.segments(np.zeros((2, 3, 2)), None, np.zeros((2, 2)))


def test_a_level_crossing_nothing_and_no_triangles_give_none() -> None:
    assert plane.section(SQUARE, HALVES, SQUARE[:, 0], 5.0).shape == (0, 3)
    assert plane.segments(SQUARE, np.zeros((0, 3), dtype=int), SQUARE[:, 0], 0.5).shape == (0, 2, 3)


@pytest.mark.parametrize("points, triangles, heights, says", [
    (SQUARE, HALVES, SQUARE[:3, 0], r"and \(3,\)"),
    (SQUARE, HALVES.ravel(), SQUARE[:, 0], r"\(6,\) and"),
    (SQUARE, HALVES + 2, SQUARE[:, 0], "there are 4"),
    (SQUARE, HALVES, np.array([0.0, np.nan, 1.0, 0.0]), "not a finite number"),
    (SQUARE, HALVES, np.array([0.0, np.inf, 1.0, 0.0]), "not a finite number"),
    (np.array([[0.0, 0.0], [np.inf, 0.0], [1.0, 1.0], [0.0, 1.0]]), HALVES, SQUARE[:, 0], "point that is not"),
    (SQUARE, HALVES.astype(float), SQUARE[:, 0], "whole numbers"),
])
def test_a_cut_it_cannot_read_is_refused_by_name(points, triangles, heights, says) -> None:
    with pytest.raises(ValueError, match=says):
        plane.section(points, triangles, heights, 0.5)
