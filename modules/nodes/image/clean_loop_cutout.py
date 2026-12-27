"""Clean a cutout batch shot on one plain background colour, as a loop.

A background remover's matte on a plain-background shot is mostly right and wrong in three ways that show on any
other ground: background trapped in the subject's gaps is kept in some frames and dropped in others, part of a light
garment at the subject's edge is dropped in some frames, and the straight colour of a soft edge keeps the background
blended into it (a light rim on dark ground). This node reads the shot's own colours beside the matte and settles all
three, frame by frame and across the loop:

* The background colour comes from each frame's border (or is given), and a border that is not one plain colour is
  refused.
* The outside: a flood from the frame's border through pixels within ``tolerance`` levels of the background colour
  wraps the subject and stops at its drawn outline. It is cleared whatever the matte held. The flood passes no
  opening narrower than three pixels, so a break in an outline does not let it into a light area inside.
* Enclosed islands of the background colour (gaps between strands or limbs, and the subject's own pure light areas)
  cannot be told apart by colour. Each island is followed through the loop by overlap, circularly, and the whole
  track is kept or cleared once, by how strongly the matte held it over all its frames and whether it opens to the
  outside in a neighbouring frame: a gap is out in every frame or in in every frame, never blinking.
* A key: a background whose channels spread at least ``_KEY_CHROMA`` levels (a saturated green or blue screen) is
  a colour the subject never wears, so every enclosed island of it, of any size, is cleared whatever the matte held;
  a colour within ``light_levels`` of the key leaning its way (a video's bleed of the key, at an edge or in a gap)
  is soft edge beside an opaque pixel, its colour its reference's, and cleared elsewhere. A colour of the subject's
  own that only leans the key's way (teal beside a green key, green eyes) is not the key: it is never joined to the
  ground through others of its kind, and is a reference wherever the key's strongest channel leads its other two by
  at most ``_KEY_LEAD`` levels (teal, greys, darks; a tint of the key's bleed is no reference). Within a few pixels
  of what was cleared, a colour's lead in the key's channel beyond the lead of the subject's own colour at the
  nearest pixel further inside is taken out of it (a despill), so the bleed goes and a garment of the key's hue
  keeps its own.
* Light pixels of the subject (within ``light_levels`` of the background colour) take the matte's median over the
  neighbouring loop frames, so a light garment edge the matte drops for a frame or two comes back and a speck it
  holds for a frame or two goes.
* The soft edge is the band against what was cleared, ``_EDGE_RADIUS`` pixels wide. Each of its pixels takes its
  alpha from colour, against the subject colour beside it that best explains it as a blend with the background (a
  dark outline, not the brighter fill behind it), wherever such a colour stands past ``light_levels`` from the
  background (a pale highlight nearer the ground would explain a light fringe as opaque, a speck); its colour
  is then unblended from the background, F = (C - (1 - a) B) / a, clamped, so no background colour stays in it. A
  band pixel that no such blend explains within ``_MAX_BLEND_RESIDUAL`` levels, or that has no reference in reach
  and stands over ``light_levels`` from the background, is the subject's own colour: it keeps that colour, is opaque
  where the matte holds it, and is itself a reference for the rest of the band.
* Inside the subject, past the band, the matte's soft values are its uncertainty, not transparency: a pixel is
  opaque where the matte holds it over one half and clear elsewhere, so the subject never shows the ground through.
* What the colour cannot settle is said: a part of the subject in the ground's own colour that touches the ground with
  no outline between (a white glove on white) is the ground to the flood, and a region the matte held whole that the
  cleaner clears (``_HELD_WHOLE``, at least ``_MIN_ISLAND_PIXELS`` past a 3-pixel opening) is named in the receipt,
  its rule, pixels and box, and in one warning line a run, so a cleared glove is seen, never only counted.

A receipt reports per frame the background colour, its spread and whether it is a key, the pixels cleared, restored
and decided, the regions the matte held whole that were cleared, and the light flicker and halo before and after; and
per island track (the largest) its frames, size, hold, opening, decision and box, the share of the subject around it
that is light (a light part's shading, against an outline's dark), its wall (the fewest pixels between it and the outside) and how far its colour lies from the
background's.
"""

from __future__ import annotations

import logging
from typing import Any

import cv2
import numpy as np
import torch

from comfy_api.latest import io

from . import CATEGORY
from ._frames import show_frames
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.node import JSON, lf_schema, ui_widget


CLEAN_LOOP_CUTOUT_RECEIPT_SCHEMA = "lf.clean_loop_cutout.receipt.v1"
_LOG = logging.getLogger(__name__)
_MAX_PREVIEWS = 8
_BORDER_WIDTH = 8
_MIN_PLAIN_BORDER_SHARE = 0.95
_KERNEL3 = np.ones((3, 3), np.uint8)
_EDGE_RADIUS = 2
_REACH_FACTOR = 3
_REFERENCE_RADIUS = 6
_MIN_REFERENCE_CONTRAST = 24.0
_MAX_OUTSIDE_HELD_SHARE = 0.05
_OPEN_PEAK = 0.25
_KEY_CHROMA = 96
_KEY_SPILL = 0.5
_MAX_BLEND_RESIDUAL = 24.0
_KEY_LEAD = 24.0
_MIN_ISLAND_PIXELS = 24
_TRACK_REPORT_LIMIT = 24
_RING_RADIUS = 2
_HALF = 0.5
_HELD_WHOLE = 0.99
_HELD_REPORT_LIMIT = 8
FOLD, KEEP, CLEAR = 0, 1, 2


# region inputs
def _hex(color: np.ndarray) -> str:
    r, g, b = (int(round(float(v))) for v in color)
    return f"#{r:02x}{g:02x}{b:02x}"


def _parse_color(value: Any) -> np.ndarray | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("#"):
        text = text[1:]
    if len(text) != 6:
        raise ValueError(f"background_color must be #rrggbb or empty, not {value!r}.")
    try:
        return np.array([int(text[i : i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)
    except ValueError as error:
        raise ValueError(f"background_color must be #rrggbb or empty, not {value!r}.") from error


def _integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or (isinstance(value, float) and not value.is_integer())
        or not minimum <= int(value) <= maximum
    ):
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}, not {value!r}.")
    return int(value)


def _fraction(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
        raise ValueError(f"{name} must be a number from 0 to 1, not {value!r}.")
    return float(value)


def _frames(image: Any) -> tuple[np.ndarray, np.ndarray]:
    """The batch as levels: colour [N,H,W,3] in 0..255 and alpha [N,H,W] in 0..1, float32."""
    frames = normalize_input_image(image)
    if not frames:
        raise ValueError("image must contain at least one frame.")
    height, width = int(frames[0].shape[1]), int(frames[0].shape[2])
    for index, frame in enumerate(frames):
        if int(frame.shape[-1]) != 4:
            raise ValueError(
                f"image frame {index} must be RGBA: the cutout's colour beside the matte's alpha."
            )
        if (int(frame.shape[1]), int(frame.shape[2])) != (height, width):
            raise ValueError(
                f"image frame {index} is {int(frame.shape[2])}x{int(frame.shape[1])}, frame 0 "
                f"{width}x{height}: a loop's frames share one size."
            )
        if not bool(torch.isfinite(frame).all()):
            raise ValueError(f"image frame {index} contains NaN or infinite values.")
    batch = torch.cat([frame.to(dtype=torch.float32) for frame in frames], dim=0)
    batch = batch.clamp(0.0, 1.0).cpu().numpy()
    return batch[..., :3] * 255.0, batch[..., 3].copy()


# endregion

# region per-frame analysis
def _border(color: np.ndarray, width: int) -> np.ndarray:
    w = min(width, max(1, min(color.shape[0], color.shape[1]) // 4))
    return np.concatenate(
        [
            color[:w].reshape(-1, 3),
            color[-w:].reshape(-1, 3),
            color[w:-w, :w].reshape(-1, 3),
            color[w:-w, -w:].reshape(-1, 3),
        ]
    )


def _background(
    color: np.ndarray, index: int, given: np.ndarray | None, tolerance: int
) -> tuple[np.ndarray, dict[str, Any]]:
    ring = _border(color, _BORDER_WIDTH)
    background = given if given is not None else np.median(ring, axis=0)
    distance = np.abs(ring - background).max(axis=1)
    share = float((distance <= tolerance).mean())
    if share < _MIN_PLAIN_BORDER_SHARE:
        raise ValueError(
            f"frame {index}: its border is not one plain colour: {share:.1%} of its {_BORDER_WIDTH}-pixel border "
            f"lies within {tolerance} levels of {_hex(background)}, under the {_MIN_PLAIN_BORDER_SHARE:.0%} a "
            "plain-background cutout needs."
        )
    p50, p99 = np.percentile(distance, [50, 99])
    return background.astype(np.float32), {
        "color": _hex(background),
        "source": "given" if given is not None else "border_median",
        "key": bool(float(background.max() - background.min()) >= _KEY_CHROMA),
        "plainShare": round(share, 5),
        "spreadP50": round(float(p50), 2),
        "spreadP99": round(float(p99), 2),
    }


def _outside(near: np.ndarray) -> np.ndarray:
    """Pixels of the background colour joined to the frame's border through openings at least three pixels wide."""
    core = cv2.erode(near.astype(np.uint8), _KERNEL3)
    count, labels = cv2.connectedComponents(core, connectivity=4)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    reached = np.zeros(count, dtype=bool)
    reached[edge[edge > 0]] = True
    flooded = reached[labels].astype(np.uint8)
    return cv2.dilate(flooded, _KERNEL3).astype(bool) & near


# endregion

# region island tracks
class _Tracks:
    """Union-find over every frame's islands; an island is (frame, label)."""

    def __init__(self, counts: list[int]):
        self.offsets = np.concatenate([[0], np.cumsum(counts)]).astype(np.int64)
        self.parent = np.arange(int(self.offsets[-1]), dtype=np.int64)

    def find(self, node: int) -> int:
        root = node
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[node] != root:
            self.parent[node], node = root, self.parent[node]
        return int(root)

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _ring(
    labels: np.ndarray, count: int, outside: np.ndarray, light: np.ndarray, distance: np.ndarray
) -> np.ndarray:
    """Per island label (row 0 the rest): the subject pixels within _RING_RADIUS of it, those of them that are light
    (within light_levels of the background, past its tolerance: shading of a light part), the island's wall, the
    least distance in pixels from it to the outside, and the sum of its pixels' distance in levels from the
    background."""
    grown = cv2.dilate(labels.astype(np.float32), _KERNEL3, iterations=_RING_RADIUS).astype(np.int64)
    ring = (labels == 0) & ~outside & (grown > 0)
    table = np.zeros((count, 4), dtype=np.float64)
    table[:, 0] = np.bincount(grown[ring], minlength=count)
    table[:, 1] = np.bincount(grown[ring & light], minlength=count)
    table[:, 2] = np.inf
    island = labels > 0
    if outside.any() and island.any():
        to_outside = cv2.distanceTransform((~outside).astype(np.uint8), cv2.DIST_L2, 3)
        np.minimum.at(table[:, 2], labels[island], to_outside[island])
    table[:, 3] = np.bincount(labels[island], weights=distance[island], minlength=count)
    return table


def _join_tracks(labels: list[np.ndarray], counts: list[int], big: list[np.ndarray], loop: bool) -> _Tracks:
    """Every frame's islands, those of at least _MIN_ISLAND_PIXELS joined to the next frame's they overlap."""
    frames = len(labels)
    tracks = _Tracks([count - 1 for count in counts])
    steps = range(frames if loop and frames > 1 else frames - 1)
    for t in steps:
        u = (t + 1) % frames
        a, b = labels[t], labels[u]
        both = (a > 0) & (b > 0) & big[t][a] & big[u][b]
        if not both.any():
            continue
        pairs = np.unique(np.stack([a[both], b[both]], axis=1), axis=0)
        for la, lb in pairs:
            tracks.union(int(tracks.offsets[t] + la - 1), int(tracks.offsets[u] + lb - 1))
    return tracks


def _measure_islands(
    tracks: _Tracks,
    labels: list[np.ndarray],
    counts: list[int],
    big: list[np.ndarray],
    boxes: list[np.ndarray],
    rings: list[np.ndarray],
    outside: np.ndarray,
    alpha: np.ndarray,
    loop: bool,
) -> tuple[np.ndarray, ...]:
    """Per island of every frame: its pixels, the matte summed over them, the most of it that opens to the outside
    in a neighbouring frame, whether it is big, its box's corners and its _ring row."""
    frames = len(labels)
    total = int(tracks.offsets[-1])
    size = np.zeros(total)
    held = np.zeros(total)
    opened = np.zeros(total)
    is_big = np.zeros(total, dtype=bool)
    corner = np.zeros((total, 4), dtype=np.int64)
    ring = np.zeros((total, 4))
    for t in range(frames):
        if counts[t] <= 1:
            continue
        lab = labels[t].ravel()
        inside = lab > 0
        index = lab[inside] - 1
        node_size = np.bincount(index, minlength=counts[t] - 1).astype(np.float64)
        base, stop = int(tracks.offsets[t]), int(tracks.offsets[t + 1])
        is_big[base:stop] = big[t][1:]
        ring[base:stop] = rings[t][1:]
        corner[base:stop, :2] = boxes[t][1:, :2]
        corner[base:stop, 2:] = boxes[t][1:, :2] + boxes[t][1:, 2:4]
        size[base:stop] = node_size
        held[base:stop] = np.bincount(index, weights=alpha[t].ravel()[inside], minlength=counts[t] - 1)
        neighbours = [(t - 1) % frames, (t + 1) % frames] if loop else [s for s in (t - 1, t + 1) if 0 <= s < frames]
        for s in neighbours:
            if s == t:
                continue
            share = np.bincount(index, weights=outside[s].ravel()[inside], minlength=counts[t] - 1)
            opened[base:stop] = np.maximum(opened[base:stop], share / np.maximum(node_size, 1.0))
    return size, held, opened, is_big, corner, ring


def _decide_islands(
    labels: list[np.ndarray],
    counts: list[int],
    big: list[np.ndarray],
    boxes: list[np.ndarray],
    rings: list[np.ndarray],
    outside: np.ndarray,
    alpha: np.ndarray,
    loop: bool,
    hold: float,
) -> tuple[list[np.ndarray], list[dict[str, Any]], int]:
    """Per frame a lookup (label -> FOLD, KEEP or CLEAR) for its islands, the largest tracks' summaries and the
    count of tracks. Islands of at least _MIN_ISLAND_PIXELS are joined into tracks by overlap with the next frame's,
    and a track is decided once: kept when the matte held it over the loop and none of its islands opens to the
    outside by a quarter of its area in a neighbouring frame. A smaller island (a speck, a highlight) is read with the light
    pixels around it. BOXES are each frame's islands' x, y, width and height (OpenCV's stats); a summary names the box
    its track spans over the loop. RINGS are each frame's _ring tables; a summary names its track's light share of
    its ring, its thinnest wall and its mean distance in levels from the background."""
    frames = len(labels)
    tracks = _join_tracks(labels, counts, big, loop)

    size, held, opened, is_big, corner, ring = _measure_islands(
        tracks, labels, counts, big, boxes, rings, outside, alpha, loop
    )
    total = len(size)

    roots = np.array([tracks.find(i) for i in range(total)], dtype=np.int64)
    track_size = np.bincount(roots, weights=np.where(is_big, size, 0.0), minlength=total)
    track_held = np.bincount(roots, weights=np.where(is_big, held, 0.0), minlength=total)
    open_peak = np.zeros(total)
    np.maximum.at(open_peak, roots, np.where(is_big, opened, 0.0))
    span = np.stack([np.full(total, np.iinfo(np.int64).max)] * 2 + [np.full(total, -1)] * 2, axis=1)
    for column, reduce in ((0, np.minimum), (1, np.minimum), (2, np.maximum), (3, np.maximum)):
        reduce.at(span[:, column], roots[is_big], corner[is_big, column])
    ring_pixels = np.bincount(roots, weights=np.where(is_big, ring[:, 0], 0.0), minlength=total)
    ring_light = np.bincount(roots, weights=np.where(is_big, ring[:, 1], 0.0), minlength=total)
    apart = np.bincount(roots, weights=np.where(is_big, ring[:, 3], 0.0), minlength=total)
    wall = np.full(total, np.inf)
    np.minimum.at(wall, roots[is_big], ring[is_big, 2])
    decided = track_size > 0
    mean_hold = np.where(decided, track_held / np.maximum(track_size, 1.0), 0.0)
    keep_root = decided & (mean_hold >= hold) & (open_peak < _OPEN_PEAK)
    state = np.where(decided, np.where(keep_root, KEEP, CLEAR), FOLD).astype(np.int8)

    lookups = []
    for t in range(frames):
        start, stop = int(tracks.offsets[t]), int(tracks.offsets[t + 1])
        lookup = np.full(counts[t], FOLD, dtype=np.int8)
        lookup[1:] = state[roots[start:stop]]
        lookups.append(lookup)

    frames_of: dict[int, set[int]] = {}
    for t in range(frames):
        for node in range(int(tracks.offsets[t]), int(tracks.offsets[t + 1])):
            if is_big[node]:
                frames_of.setdefault(int(roots[node]), set()).add(t)
    summaries = []
    for root in sorted(frames_of, key=lambda r: -track_size[r])[:_TRACK_REPORT_LIMIT]:
        summaries.append(
            {
                "frames": len(frames_of[root]),
                "meanPixels": round(float(track_size[root]) / len(frames_of[root]), 1),
                "hold": round(float(mean_hold[root]), 4),
                "openPeak": round(float(open_peak[root]), 4),
                "kept": bool(keep_root[root]),
                "box": [int(v) for v in span[root]],
                "ringLight": round(float(ring_light[root] / max(ring_pixels[root], 1.0)), 4),
                "wall": round(float(wall[root]), 2) if np.isfinite(wall[root]) else None,
                "apart": round(float(apart[root] / max(track_size[root], 1.0)), 2),
            }
        )
    return lookups, summaries, len(frames_of)


# endregion

# region alpha and colour
SUBJECT, OUTSIDE, ISLAND_KEPT, ISLAND_CLEARED, EDGE_FROM_COLOR, EDGE_CLEARED, EDGE_OWN_COLOR, HOLE_FILLED = range(8)
# each class's name, by its value in a class map (clean_loop_cutout's class_maps)
CLASS_NAMES = (
    "subject",
    "outside",
    "islandKept",
    "islandCleared",
    "edgeFromColor",
    "edgeCleared",
    "edgeOwnColor",
    "holeFilled",
)


def _temporal_median(alpha: np.ndarray, t: int, radius: int, loop: bool) -> np.ndarray:
    frames = alpha.shape[0]
    if radius <= 0 or frames == 1:
        return alpha[t]
    if loop:
        picks = [(t + k) % frames for k in range(-radius, radius + 1)]
    else:
        picks = [min(max(t + k, 0), frames - 1) for k in range(-radius, radius + 1)]
    return np.median(alpha[picks], axis=0)


def _keyness(color: np.ndarray, background: np.ndarray) -> np.ndarray:
    """How far each colour leans the key's way, by its chroma (the colour less its grey) projected on the key's: 1 at
    the key, 0 for a grey or a colour across from it."""
    key = background - background.mean()
    chroma = color - color.mean(axis=-1, keepdims=True)
    return (chroma @ key) / max(float(key @ key), 1e-6)


def _reference_alpha(
    color: np.ndarray,
    references: np.ndarray,
    background: np.ndarray,
    candidate: np.ndarray,
    band: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, tuple[np.ndarray, np.ndarray], np.ndarray, np.ndarray]:
    """For each BAND pixel of COLOR (row-major order): alpha from colour against the CANDIDATE pixel's colour in
    REFERENCES within reach that best explains it as a blend with the background (the least residual, the stronger
    colour on a tie), whether any candidate was within reach, the pixels' coordinates, each pixel's reference colour,
    and how far, in levels, the pixel stands from that blend."""
    ys, xs = np.nonzero(band)
    height, width = band.shape
    pixel = color[ys, xs] - background
    best = np.full(ys.shape, np.inf, dtype=np.float32)
    values = np.zeros(ys.shape, dtype=np.float32)
    valid = np.zeros(ys.shape, dtype=bool)
    reference = np.zeros((ys.size, 3), dtype=np.float32)
    apart = np.full(ys.shape, np.inf, dtype=np.float32)
    for dy in range(-_REFERENCE_RADIUS, _REFERENCE_RADIUS + 1):
        for dx in range(-_REFERENCE_RADIUS, _REFERENCE_RADIUS + 1):
            if dy * dy + dx * dx > _REFERENCE_RADIUS * _REFERENCE_RADIUS:
                continue
            y = np.clip(ys + dy, 0, height - 1)
            x = np.clip(xs + dx, 0, width - 1)
            usable = candidate[y, x]
            direction = references[y, x] - background
            norm = np.maximum((direction * direction).sum(axis=1), 1e-6)
            a = np.clip((pixel * direction).sum(axis=1) / norm, 0.0, 1.0)
            squared = ((pixel - a[:, None] * direction) ** 2).sum(axis=1)
            residual = squared - 1e-3 * np.abs(direction).max(axis=1)
            better = usable & (residual < best)
            best[better] = residual[better]
            values[better] = a[better]
            reference[better] = references[y[better], x[better]]
            apart[better] = np.sqrt(squared[better])
            valid |= usable
    return values.astype(np.float32), valid, (ys, xs), reference, apart


def _unblend(color: np.ndarray, alpha: np.ndarray, background: np.ndarray) -> np.ndarray:
    """Straight colour with the background taken out of every partly transparent pixel; zero where clear."""
    a = alpha[..., None]
    safe = np.maximum(a, 1e-6)
    pure = (color - (1.0 - a) * background) / safe
    pure = np.where(a >= 1.0, color, pure)
    return np.where(a > 0.0, np.clip(pure, 0.0, 255.0), 0.0)


def _light_flicker(light: np.ndarray, alpha: np.ndarray, loop: bool) -> list[int]:
    """Per frame, light pixels shown (alpha over one half) that are clear (alpha under 0.1) in a neighbouring frame."""
    frames = alpha.shape[0]
    counts = []
    for t in range(frames):
        shown = light[t] & (alpha[t] > _HALF)
        clear = np.zeros_like(shown)
        for s in ((t - 1) % frames, (t + 1) % frames) if loop else (t - 1, t + 1):
            if 0 <= s < frames and s != t:
                clear |= alpha[s] < 0.1
        counts.append(int((shown & clear).sum()))
    return counts


def _halo(color: np.ndarray, alpha: np.ndarray, background: np.ndarray, light_levels: int) -> int:
    """Partly transparent pixels whose straight colour lies within light_levels of the background: a light rim."""
    soft = (alpha > 0.05) & (alpha < 0.9)
    distance = np.abs(color - background).max(axis=-1)
    return int((soft & (distance <= light_levels)).sum())


class _Loop:
    """Everything the cleaner reads of a loop before it cleans a frame."""

    def __init__(
        self,
        color: np.ndarray,
        alpha: np.ndarray,
        *,
        tolerance: int,
        light_levels: int,
        temporal_radius: int,
        island_hold: float,
        loop: bool,
        given: np.ndarray | None,
    ):
        self.color, self.alpha = color, alpha
        self.tolerance, self.light_levels = tolerance, light_levels
        self.temporal_radius, self.loop = temporal_radius, loop
        frames = alpha.shape[0]
        self.backgrounds, self.borders, distance, outside, self.labels, self.counts = [], [], [], [], [], []
        self.big, self.boxes, self.rings = [], [], []
        for t in range(frames):
            background, border = _background(color[t], t, given, tolerance)
            d = np.abs(color[t] - background).max(axis=2)
            near = d <= tolerance
            out = _outside(near)
            held_outside = float(alpha[t][out].mean()) if out.any() else 0.0
            if held_outside > _MAX_OUTSIDE_HELD_SHARE:
                raise ValueError(
                    f"frame {t}: the matte holds {held_outside:.1%} of the background its border reaches (over "
                    f"{_MAX_OUTSIDE_HELD_SHARE:.0%}): the matte and the colour {border['color']} disagree on what "
                    "is subject, so the frame cannot be decided."
                )
            count, lab, stats, _ = cv2.connectedComponentsWithStats((near & ~out).astype(np.uint8), connectivity=4)
            self.big.append(stats[:, cv2.CC_STAT_AREA] >= _MIN_ISLAND_PIXELS)
            self.boxes.append(stats[:, :4])
            self.rings.append(_ring(lab, count, out, d <= light_levels, d))
            self.backgrounds.append(background)
            self.borders.append(border)
            distance.append(d)
            outside.append(out)
            self.labels.append(lab)
            self.counts.append(int(count))
        self.distance = np.stack(distance)
        self.outside = np.stack(outside)
        self.light = self.distance <= light_levels
        self.state, self.tracks, self.track_count = _decide_islands(
            self.labels, self.counts, self.big, self.boxes, self.rings, self.outside, alpha, loop, island_hold
        )
        for t, border in enumerate(self.borders):
            if border["key"]:
                self.state[t][1:] = CLEAR

    def _steady_alpha(
        self, t: int, cleared: np.ndarray, kept: np.ndarray, light_subject: np.ndarray
    ) -> np.ndarray:
        """Frame t's matte with its light pixels steadied over the neighbouring frames, the KEPT islands opaque
        and what was CLEARED clear."""
        a = self.alpha[t].copy()
        stable = _temporal_median(self.alpha, t, self.temporal_radius, self.loop)
        # the median lowers a light pixel only where light pixels join it to what was cleared: a light part inside the
        # subject's own outline (a frill that moves between frames) keeps the matte this frame gives it
        count, joined = cv2.connectedComponents((cleared | light_subject).astype(np.uint8), connectivity=4)
        exposed = np.zeros(count, dtype=bool)
        exposed[np.unique(joined[cleared])] = True
        exposed[0] = False
        steady = light_subject & ((stable >= a) | exposed[joined])
        a[steady] = stable[steady]
        a[kept] = 1.0
        a[cleared] = 0.0
        return a

    def _edge_band(
        self,
        t: int,
        a: np.ndarray,
        subject: np.ndarray,
        cleared: np.ndarray,
        light_subject: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]:
        """The soft edge's band against what was cleared; the key's bleed; all the ground reaches beyond what was
        cleared; and on a key each pixel's keyness, else None."""
        # the background's own light pixels (blended into a narrow gap, or noise) are joined to what was cleared
        # through pixels nearly its colour, never across an outline
        faint = light_subject & (self.distance[t] <= _REACH_FACTOR * self.tolerance)
        keyed = _keyness(self.color[t], self.backgrounds[t]) if self.borders[t]["key"] else None
        bleed = np.zeros_like(subject)
        if keyed is not None:
            # a video's bleed of the key into the subject's edge, or into a gap, is a colour near the key leaning its
            # way; a colour that only leans the key's way (teal beside green) is the subject's own and joins nothing
            bleed = subject & (keyed >= _KEY_SPILL) & (self.distance[t] <= self.light_levels)
            faint |= bleed
        count, joined = cv2.connectedComponents((cleared | faint).astype(np.uint8), connectivity=4)
        touching = np.zeros(count, dtype=bool)
        touching[np.unique(joined[cleared])] = True
        touching[0] = False
        reached = (touching[joined] & faint) | bleed
        ring = cv2.dilate((cleared | reached).astype(np.uint8), _KERNEL3, iterations=_EDGE_RADIUS).astype(bool)
        supported = cv2.dilate((a > _HALF).astype(np.uint8), _KERNEL3).astype(bool)
        band = subject & (reached | ring) & supported
        return band, bleed, reached, keyed

    def _edge_from_color(
        self,
        t: int,
        a: np.ndarray,
        classes: np.ndarray,
        subject: np.ndarray,
        cleared: np.ndarray,
        reached: np.ndarray,
        band: np.ndarray,
        keyed: np.ndarray | None,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Give the BAND's pixels their alpha and class, written into A and CLASSES. Returns the frame's colour
        (despilled on a key), which band pixels are a blend, the band's coordinates and each one's reference
        colour."""
        # a reference stands clear of the background, past light_levels, and outside the band (a colour of the band is
        # a blend too); on a key, untinted by it (its key channel leading the other two by at most
        # _KEY_LEAD: teal, grey and dark are references, the key's bleed is not), its colour read despilled; a band
        # colour that no blend of the background with a reference explains is the subject's own, opaque where the
        # matte holds it, and a reference for the rest
        color, background = self.color[t], self.backgrounds[t]
        untinted = np.ones_like(subject)
        pure = color
        if keyed is not None:
            channel = int(np.argmax(background))
            others = [c for c in range(3) if c != channel]
            untinted = color[..., channel] - color[..., others].max(axis=-1) <= _KEY_LEAD
            pure = self._despill(color.copy(), a, background, cleared | reached)
        # on any ground a reference stands past light_levels: a colour that near the ground (a pale highlight on white)
        # would explain a light fringe beside it as nearly opaque, and its colour would stay as a speck
        clear_of_ground = (self.distance[t] >= _MIN_REFERENCE_CONTRAST) & (self.distance[t] > self.light_levels)
        candidate = ~cleared & ~band & clear_of_ground & untinted
        values, valid, (ys, xs), reference, apart = _reference_alpha(color, pure, background, candidate, band)
        # a band colour with no reference in reach stands on its own where it is no near blend of the background
        alone = ~valid & (self.distance[t][ys, xs] > self.light_levels)
        own = (valid & (apart > _MAX_BLEND_RESIDUAL)) | alone
        valid |= alone
        if own.any():
            candidate[ys[own], xs[own]] = untinted[ys[own], xs[own]]
            rest = np.zeros_like(band)
            rest[ys[~own], xs[~own]] = True
            again, valid_again, _, reference_again, apart_again = _reference_alpha(
                color, pure, background, candidate, rest
            )
            redo = ~own
            values[redo], valid[redo], reference[redo] = again, valid_again, reference_again
            own[redo] = valid_again & (apart_again > _MAX_BLEND_RESIDUAL)
        blend = valid & ~own
        a[ys[blend], xs[blend]] = values[blend]
        a[ys[own], xs[own]] = (a[ys[own], xs[own]] > _HALF).astype(np.float32)
        a[ys[~valid], xs[~valid]] = 0.0
        classes[ys[blend], xs[blend]] = EDGE_FROM_COLOR
        classes[ys[own], xs[own]] = EDGE_OWN_COLOR
        classes[ys[~valid], xs[~valid]] = EDGE_CLEARED
        return pure, blend, ys, xs, reference

    def clean(self, t: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Frame t's alpha (0..1), straight colour (0..255) and class map."""
        labels = self.labels[t]
        state = self.state[t][labels]
        kept = state == KEEP
        dropped = state == CLEAR
        cleared = self.outside[t] | dropped
        subject = ~cleared & ~kept
        classes = np.full(labels.shape, SUBJECT, dtype=np.uint8)
        classes[self.outside[t]] = OUTSIDE
        classes[kept] = ISLAND_KEPT
        classes[dropped] = ISLAND_CLEARED

        light_subject = subject & self.light[t]
        a = self._steady_alpha(t, cleared, kept, light_subject)
        band, bleed, reached, keyed = self._edge_band(t, a, subject, cleared, light_subject)
        pure, blend, ys, xs, reference = self._edge_from_color(
            t, a, classes, subject, cleared, reached, band, keyed
        )
        color, background = self.color[t], self.backgrounds[t]
        ground = bleed & ~band  # bleed with nothing opaque beside it is the ground
        a[ground] = 0.0
        classes[ground] = EDGE_CLEARED
        inside = subject & ~band & ~ground  # past the band the matte's soft values are uncertainty, not transparency
        filled = self._matte_holes(t, inside & (a <= _HALF), ground | (band & (a <= _HALF)), cleared, keyed is not None)
        a[inside] = (a[inside] > _HALF).astype(np.float32)
        a[filled] = 1.0
        classes[filled] = HOLE_FILLED
        if keyed is None:
            rgb = _unblend(color, a, background)
        else:  # on a key the soft edge takes its reference's colour, the rest (a hole filled too) its own despilled
            rgb = np.where(a[..., None] > 0.0, pure, 0.0).astype(np.float32)
            shown = blend & ~filled[ys, xs]
            rgb[ys[shown], xs[shown]] = reference[shown]
        return a, rgb, classes

    def _matte_holes(
        self, t: int, dropped: np.ndarray, soft: np.ndarray, gone: np.ndarray, specks: bool
    ) -> np.ndarray:
        """The pixels of a hole in the matte, not in the subject: each 4-connected region of DROPPED pixels (inside
        the subject, past the band, where the matte holds under one half), with the SOFT pixels among them (what the
        edge band or the key's bleed would leave clear) and the GONE ones (what the outside flood and the island
        tracks cleared), that opens onto fewer than ``_MIN_ISLAND_PIXELS`` gone pixels and whose ground-like pixels
        (soft, gone, or dropped within ``light_levels`` of the background) are under a quarter of it. A hole the
        ground shows through opens onto what was cleared, or shows the ground's colour over much of it; a colour of
        the subject's own that a background remover takes for the ground in some frames (an iris leaning the key's
        way) does neither, and the few specks of its shading that read as the key's bleed, or fall within the key's
        tolerance, are its own too. On a key (SPECKS), so is a speck of SOFT pixels alone, under
        ``_MIN_ISLAND_PIXELS``, that opens onto nothing cleared: shading a little past the key's tolerance that the
        band reads as a blend of the key with the outline beside it, where the matte holds the subject."""
        if not (dropped | soft).any():
            return dropped
        count, pieces = cv2.connectedComponents((dropped | soft | gone).astype(np.uint8), connectivity=4)
        gone_pixels = np.bincount(pieces[gone], minlength=count)
        own_pixels = np.bincount(pieces[dropped & ~self.light[t]], minlength=count)
        near_pixels = np.bincount(pieces[dropped & self.light[t]], minlength=count)
        soft_pixels = np.bincount(pieces[soft], minlength=count)
        ground_like = near_pixels + soft_pixels + gone_pixels
        hole = (own_pixels > 0) & (gone_pixels < _MIN_ISLAND_PIXELS) & (3 * ground_like < own_pixels)
        speck = (own_pixels + near_pixels + gone_pixels == 0) & (soft_pixels > 0) & (soft_pixels < _MIN_ISLAND_PIXELS)
        speck &= specks
        closed = hole | speck
        closed[0] = False
        return closed[pieces]

    @staticmethod
    def _despill(rgb: np.ndarray, a: np.ndarray, background: np.ndarray, gone: np.ndarray) -> np.ndarray:
        """Within _REFERENCE_RADIUS of what is GONE, each shown colour's key channel (the key's strongest) leads its
        other two by no more than the subject's own colour does at the nearest pixel past that reach: the key's bleed
        just inside an outline goes; a colour whose key channel does not lead (teal beside green) is untouched, and a
        garment of the key's own hue keeps its lead."""
        mask = gone.astype(np.uint8)
        near = cv2.dilate(mask, _KERNEL3, iterations=_REFERENCE_RADIUS).astype(bool) & (a > 0.0)
        if not near.any():
            return rgb
        channel = int(np.argmax(background))
        others = [c for c in range(3) if c != channel]
        lead = rgb[..., channel] - rgb[..., others].max(axis=-1)
        inner = (a > _HALF) & ~cv2.dilate(mask, _KERNEL3, iterations=_REFERENCE_RADIUS + 1).astype(bool)
        own_lead = np.zeros_like(lead)
        if inner.any():  # each pixel's nearest inner pixel, by its own label (OpenCV labels each zero pixel apart)
            _, labels = cv2.distanceTransformWithLabels(
                (~inner).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
            )
            table = np.zeros(int(labels.max()) + 1, dtype=np.float32)
            table[labels[inner]] = np.clip(lead[inner], 0.0, None)
            own_lead = table[labels]
        ceiling = rgb[..., others].max(axis=-1) + own_lead
        rgb[..., channel] = np.where(near, np.minimum(rgb[..., channel], ceiling), rgb[..., channel])
        return rgb


def _held_cleared(alpha: np.ndarray, cleaned: np.ndarray, classes: np.ndarray) -> list[dict[str, Any]]:
    """The regions the matte held whole (``_HELD_WHOLE``) that the cleaner cleared, largest first: each 4-connected
    piece of them, past a 3-pixel opening (a rim one or two pixels wide, where a matte runs past an outline, is no
    part), of at least ``_MIN_ISLAND_PIXELS``, with the rule that cleared most of it and its box (x0, y0, x1, y1,
    exclusive)."""
    held = ((alpha >= _HELD_WHOLE) & (cleaned <= _HALF)).astype(np.uint8)
    core = cv2.morphologyEx(held, cv2.MORPH_OPEN, _KERNEL3)
    if not core.any():
        return []
    count, labels, stats, _ = cv2.connectedComponentsWithStats(core, connectivity=4)
    regions = []
    for label in range(1, count):
        pixels = int(stats[label, cv2.CC_STAT_AREA])
        if pixels < _MIN_ISLAND_PIXELS:
            continue
        x, y, w, h = (int(v) for v in stats[label, :4])
        rule = int(np.bincount(classes[labels == label], minlength=len(CLASS_NAMES)).argmax())
        regions.append({"rule": CLASS_NAMES[rule], "pixels": pixels, "box": [x, y, x + w, y + h]})
    regions.sort(key=lambda region: -region["pixels"])
    return regions


def _say_held_cleared(frame_receipts: list[dict[str, Any]], counts: list[int]) -> None:
    """One warning line a run naming what the cleaner cleared that the matte held whole (COUNTS: each frame's regions,
    its receipt listing the largest ``_HELD_REPORT_LIMIT``), its largest regions first."""
    found = [(entry["index"], region) for entry in frame_receipts for region in entry["heldClearedRegions"]]
    if not found:
        return
    frames = sum(1 for count in counts if count)
    named = sorted(found, key=lambda item: (-item[1]["pixels"], item[0]))[:3]
    places = "; ".join(
        f"frame {t}: {region['rule']}, {region['pixels']} pixels at x {region['box'][0]}-{region['box'][2] - 1}, "
        f"y {region['box'][1]}-{region['box'][3] - 1}"
        for t, region in named
    )
    _LOG.warning(
        "Clean loop cutout cleared what the matte held whole: %d regions in %d of %d frames (a part of the "
        "subject in the ground's colour with no outline between, or ground the matte kept); the largest: %s. "
        "Check them in the receipt's heldClearedRegions.",
        sum(counts),
        frames,
        len(frame_receipts),
        places,
    )


# endregion


def _frame_receipt(
    t: int,
    state: _Loop,
    classes: np.ndarray,
    held: list[dict[str, Any]],
    before: np.ndarray,
    after: np.ndarray,
    color: np.ndarray,
    alpha: np.ndarray,
    rgb: np.ndarray,
    a: np.ndarray,
    light_levels: int,
) -> dict[str, Any]:
    """What cleaning did to frame t; its light flicker is known once every frame is cleaned."""
    return {
        "index": t,
        "background": state.borders[t],
        "outsidePixels": int((classes == OUTSIDE).sum()),
        "clearedPixels": int((before & ~after).sum()),
        "clearedOutsidePixels": int((before & (classes == OUTSIDE)).sum()),
        "heldClearedPixels": sum(region["pixels"] for region in held),
        "heldClearedRegions": held[:_HELD_REPORT_LIMIT],
        "restoredPixels": int((~before & after).sum()),
        "islands": int(state.counts[t] - 1),
        "islandPixelsKept": int((classes == ISLAND_KEPT).sum()),
        "islandPixelsCleared": int((classes == ISLAND_CLEARED).sum()),
        "edgePixelsFromColor": int((classes == EDGE_FROM_COLOR).sum()),
        "edgePixelsCleared": int((classes == EDGE_CLEARED).sum()),
        "edgePixelsOwnColor": int((classes == EDGE_OWN_COLOR).sum()),
        "holesFilledPixels": int((classes == HOLE_FILLED).sum()),
        "subjectPixels": int(after.sum()),
        "haloBefore": _halo(color[t], alpha[t], state.backgrounds[t], light_levels),
        "haloAfter": _halo(rgb, a, state.backgrounds[t], light_levels),
    }


def _loop_receipt(
    state: _Loop,
    frame_receipts: list[dict[str, Any]],
    held_counts: list[int],
    *,
    height: int,
    width: int,
    tolerance: int,
    light_levels: int,
    temporal_radius: int,
    island_hold: float,
    loop: bool,
    given: np.ndarray | None,
) -> dict[str, Any]:
    """The receipt of the whole loop: its settings, each frame's means, its island tracks and its frames."""
    frames = len(frame_receipts)

    def mean(key: str) -> float:
        return round(sum(entry[key] for entry in frame_receipts) / frames, 1)

    return {
        "schema": CLEAN_LOOP_CUTOUT_RECEIPT_SCHEMA,
        "frameCount": frames,
        "size": {"width": width, "height": height},
        "settings": {
            "tolerance": tolerance,
            "lightLevels": light_levels,
            "temporalRadius": temporal_radius,
            "islandHold": island_hold,
            "loop": bool(loop),
            "backgroundColor": _hex(given) if given is not None else None,
            "borderWidth": _BORDER_WIDTH,
            "minimumPlainBorderShare": _MIN_PLAIN_BORDER_SHARE,
            "edgeRadius": _EDGE_RADIUS,
            "reachLevels": _REACH_FACTOR * tolerance,
            "referenceRadius": _REFERENCE_RADIUS,
            "minimumReferenceContrast": _MIN_REFERENCE_CONTRAST,
            "maxBlendResidual": _MAX_BLEND_RESIDUAL,
            "openPeak": _OPEN_PEAK,
            "minimumIslandPixels": _MIN_ISLAND_PIXELS,
            "minimumHeldAlpha": _HELD_WHOLE,
        },
        "summary": {
            "lightFlickerBefore": mean("lightFlickerBefore"),
            "lightFlickerAfter": mean("lightFlickerAfter"),
            "haloBefore": mean("haloBefore"),
            "haloAfter": mean("haloAfter"),
            "clearedPixels": mean("clearedPixels"),
            "restoredPixels": mean("restoredPixels"),
            "heldClearedRegions": sum(held_counts),
            "heldClearedFrames": sum(1 for count in held_counts if count),
            "islandTracks": state.track_count,
            "islandTracksKept": sum(1 for track in state.tracks if track["kept"]),
            "islandPixelsKept": mean("islandPixelsKept"),
            "islandPixelsCleared": mean("islandPixelsCleared"),
            "edgePixelsFromColor": mean("edgePixelsFromColor"),
            "edgePixelsCleared": mean("edgePixelsCleared"),
            "edgePixelsOwnColor": mean("edgePixelsOwnColor"),
            "holesFilledPixels": mean("holesFilledPixels"),
        },
        "tracks": state.tracks,
        "frames": frame_receipts,
    }


def clean_loop_cutout(
    image: Any,
    *,
    tolerance: int = 8,
    light_levels: int = 48,
    temporal_radius: int = 2,
    island_hold: float = 0.5,
    loop: bool = True,
    background_color: Any = None,
    class_maps: list | None = None,
) -> tuple[torch.Tensor, dict[str, Any]]:
    """The cleaned RGBA batch [N,H,W,4] and its receipt; see the module's docstring. A CLASS_MAPS list given receives
    each frame's class map, [H,W] uint8, each pixel the rule that decided it (named by CLASS_NAMES): which pixel the
    outside flood, an island track, the edge band or a hole's fill settled, where a receipt counts them only."""
    tolerance = _integer(tolerance, "tolerance", 1, 64)
    light_levels = _integer(light_levels, "light_levels", tolerance, 255)
    temporal_radius = _integer(temporal_radius, "temporal_radius", 0, 12)
    island_hold = _fraction(island_hold, "island_hold")
    given = _parse_color(background_color)
    color, alpha = _frames(image)
    frames, height, width = alpha.shape
    state = _Loop(
        color,
        alpha,
        tolerance=tolerance,
        light_levels=light_levels,
        temporal_radius=temporal_radius,
        island_hold=island_hold,
        loop=bool(loop),
        given=given,
    )

    out = np.zeros((frames, height, width, 4), dtype=np.float32)
    cleaned_alpha = np.zeros_like(alpha)
    frame_receipts = []
    held_counts = []
    for t in range(frames):
        a, rgb, classes = state.clean(t)
        if class_maps is not None:
            class_maps.append(classes)
        before, after = alpha[t] > _HALF, a > _HALF
        if not after.any():
            raise ValueError(f"frame {t}: nothing of the subject is left after cleaning: the frame is empty.")
        cleaned_alpha[t] = a
        held = _held_cleared(alpha[t], a, classes)
        held_counts.append(len(held))
        out[t, ..., :3] = rgb / 255.0
        out[t, ..., 3] = a
        frame_receipts.append(
            _frame_receipt(t, state, classes, held, before, after, color, alpha, rgb, a, light_levels)
        )
    _say_held_cleared(frame_receipts, held_counts)
    flicker_before = _light_flicker(state.light, alpha, bool(loop))
    flicker_after = _light_flicker(state.light, cleaned_alpha, bool(loop))
    for t, entry in enumerate(frame_receipts):
        entry["lightFlickerBefore"] = flicker_before[t]
        entry["lightFlickerAfter"] = flicker_after[t]

    receipt = _loop_receipt(
        state,
        frame_receipts,
        held_counts,
        height=height,
        width=width,
        tolerance=tolerance,
        light_levels=light_levels,
        temporal_radius=temporal_radius,
        island_hold=island_hold,
        loop=loop,
        given=given,
    )
    return torch.from_numpy(out), receipt


class LF_CleanLoopCutout(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CleanLoopCutout", "Clean loop cutout", CATEGORY,
            inputs=[
                io.Image.Input(
                    "image",
                    tooltip=(
                        "The cutout's frames in loop order, as a batch or a list of one size: RGBA with the "
                        "shot's own colour everywhere and the matte's alpha beside it, as a background remover "
                        "leaves them (a plain-background shot, camera locked)."
                    ),
                ),
                io.Int.Input(
                    "tolerance", default=8, min=1, max=64, step=1,
                    tooltip=(
                        "Levels (0-255, per channel) within which a pixel counts as the background colour. "
                        "The flood from the border passes only these, so it stops at the subject's outline."
                    ),
                ),
                io.Int.Input(
                    "light_levels", default=48, min=1, max=255, step=1,
                    tooltip=(
                        "Levels from the background colour within which a subject pixel counts as light: its "
                        "alpha is the matte's median over neighbouring frames, and where it touches cleared "
                        "background its alpha comes from its colour. At least the tolerance."
                    ),
                ),
                io.Int.Input("temporal_radius", default=2, min=0, max=12, step=1,
                             tooltip="Frames on each side whose matte a light pixel takes the median of (0: none)."),
                io.Float.Input(
                    "island_hold", default=0.5, min=0.0, max=1.0, step=0.05,
                    tooltip=(
                        "Mean matte alpha over a whole track at or above which an enclosed island of the "
                        "background colour is kept as the subject's own (a white garment), in every frame."
                    ),
                ),
                io.Boolean.Input("loop", default=True,
                                 tooltip="The frames close into a loop: the last frame's neighbour is the first."),
                io.String.Input(
                    "background_color", default="",
                    tooltip="#rrggbb of the plain background, or empty to read it from each frame's border.",
                ),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(
                    display_name="image",
                    tooltip="Cleaned RGBA frames as one batch, in the input's order: straight colour with the "
                            "background unblended.",
                ),
                JSON.Output(
                    display_name="receipt",
                    tooltip="lf.clean_loop_cutout.receipt.v1: per frame the background colour and spread, the pixels "
                            "cleared, restored and decided, each region the matte held whole that was cleared (a part "
                            "in the ground's own colour), the light flicker and halo before and after.",
                ),
                io.Image.Output(display_name="image_list",
                                tooltip="The same cleaned frames as an authoritative list.", is_output_list=True),
            ],
            description=(
                "Clean a plain-background cutout batch as a loop: clear the background the flood from the border "
                "reaches, keep or clear each enclosed background-coloured island once over the whole loop, steady "
                "light pixels over neighbouring frames, and take the soft edge's alpha from colour with the background "
                "unblended."
            ),
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image, tolerance=8, light_levels=48, temporal_radius=2, island_hold=0.5, loop=True,
                background_color="", **_) -> io.NodeOutput:
        cleaned, receipt = clean_loop_cutout(
            image,
            tolerance=normalize_list_to_value(tolerance),
            light_levels=normalize_list_to_value(light_levels),
            temporal_radius=normalize_list_to_value(temporal_radius),
            island_hold=normalize_list_to_value(island_hold),
            loop=bool(normalize_list_to_value(loop)),
            background_color=normalize_list_to_value(background_color),
        )
        return show_frames(cls, cleaned, receipt, label="Cleaned frame", indices_key="displayedFrameIndices",
                           total_key="totalFrameCount", most=_MAX_PREVIEWS)


NODE_CLASS_MAPPINGS = {
    "LF_CleanLoopCutout": LF_CleanLoopCutout,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CleanLoopCutout": "Clean loop cutout",
}
