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
  a pixel leaning the key's way by its chroma next to what was cleared, or near the key's colour anywhere (a video's
  bleed of the key, at an edge or in a gap), is soft edge beside an opaque pixel, its alpha read against a reference
  that does not lean the key's way and its colour that reference's, and cleared elsewhere; within a few pixels of
  what was cleared, a colour's lean the key's way is taken out of it (a despill).
* Light pixels of the subject (within ``light_levels`` of the background colour) take the matte's median over the
  neighbouring loop frames, so a light garment edge the matte drops for a frame or two comes back and a speck it
  holds for a frame or two goes.
* The soft edge against what was cleared takes its alpha from colour, against the subject colour beside it that
  best explains it as a blend with the background (a dark outline, not the brighter fill behind it), wherever such a
  colour stands clear of the background; its colour is then unblended from the background, F = (C - (1 - a) B) / a,
  clamped, so no background colour stays in it.

A receipt reports per frame the background colour, its spread and whether it is a key, the pixels cleared, restored
and decided, and the light flicker and halo before and after.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np
import torch

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import safe_send_sync
from ...utils.helpers.logic import (
    normalize_input_image,
    normalize_list_to_value,
    normalize_output_image,
)
from ...utils.helpers.ui import cache_generated_preview, create_masonry_node


CLEAN_LOOP_CUTOUT_RECEIPT_SCHEMA = "lf.clean_loop_cutout.receipt.v1"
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
_KEY_REFERENCE = 0.25
_MIN_ISLAND_PIXELS = 24
_TRACK_REPORT_LIMIT = 24
_HALF = 0.5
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


def _decide_islands(
    labels: list[np.ndarray],
    counts: list[int],
    big: list[np.ndarray],
    outside: np.ndarray,
    alpha: np.ndarray,
    loop: bool,
    hold: float,
) -> tuple[list[np.ndarray], list[dict[str, Any]], int]:
    """Per frame a lookup (label -> FOLD, KEEP or CLEAR) for its islands, the largest tracks' summaries and the
    count of tracks. Islands of at least _MIN_ISLAND_PIXELS are joined into tracks by overlap with the next frame's,
    and a track is decided once: kept when the matte held it over the loop and none of its islands opens to the
    outside by a quarter of its area in a neighbouring frame. A smaller island (a speck, a highlight) is read with the light
    pixels around it."""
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

    total = int(tracks.offsets[-1])
    size = np.zeros(total)
    held = np.zeros(total)
    opened = np.zeros(total)
    is_big = np.zeros(total, dtype=bool)
    for t in range(frames):
        if counts[t] <= 1:
            continue
        lab = labels[t].ravel()
        inside = lab > 0
        index = lab[inside] - 1
        node_size = np.bincount(index, minlength=counts[t] - 1).astype(np.float64)
        base, stop = int(tracks.offsets[t]), int(tracks.offsets[t + 1])
        is_big[base:stop] = big[t][1:]
        size[base:stop] = node_size
        held[base:stop] = np.bincount(index, weights=alpha[t].ravel()[inside], minlength=counts[t] - 1)
        neighbours = [(t - 1) % frames, (t + 1) % frames] if loop else [s for s in (t - 1, t + 1) if 0 <= s < frames]
        for s in neighbours:
            if s == t:
                continue
            share = np.bincount(index, weights=outside[s].ravel()[inside], minlength=counts[t] - 1)
            opened[base:stop] = np.maximum(opened[base:stop], share / np.maximum(node_size, 1.0))

    roots = np.array([tracks.find(i) for i in range(total)], dtype=np.int64)
    track_size = np.bincount(roots, weights=np.where(is_big, size, 0.0), minlength=total)
    track_held = np.bincount(roots, weights=np.where(is_big, held, 0.0), minlength=total)
    open_peak = np.zeros(total)
    np.maximum.at(open_peak, roots, np.where(is_big, opened, 0.0))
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
            }
        )
    return lookups, summaries, len(frames_of)


# endregion

# region alpha and colour
SUBJECT, OUTSIDE, ISLAND_KEPT, ISLAND_CLEARED, EDGE_FROM_COLOR, EDGE_CLEARED = range(6)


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
    background: np.ndarray,
    distance: np.ndarray,
    cleared: np.ndarray,
    band: np.ndarray,
    keyed: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """For each band pixel (row-major order): alpha from colour against the subject colour within reach that best
    explains it as a blend with the background (the least residual, the stronger colour on a tie), whether a subject
    colour standing clear of the background enough to say was within reach, and the pixels' coordinates. A colour of
    the band itself is never a reference: it is a blend too, and on a key (KEYED, each pixel's keyness) neither is a
    colour leaning the key's way. Also returns each pixel's reference colour."""
    ys, xs = np.nonzero(band)
    height, width = distance.shape
    pixel = color[ys, xs] - background
    best = np.full(ys.shape, np.inf, dtype=np.float32)
    values = np.zeros(ys.shape, dtype=np.float32)
    valid = np.zeros(ys.shape, dtype=bool)
    reference = np.zeros((ys.size, 3), dtype=np.float32)
    candidate = ~cleared & ~band & (distance >= _MIN_REFERENCE_CONTRAST)
    if keyed is not None:
        candidate &= keyed < _KEY_REFERENCE
    for dy in range(-_REFERENCE_RADIUS, _REFERENCE_RADIUS + 1):
        for dx in range(-_REFERENCE_RADIUS, _REFERENCE_RADIUS + 1):
            if dy * dy + dx * dx > _REFERENCE_RADIUS * _REFERENCE_RADIUS:
                continue
            y = np.clip(ys + dy, 0, height - 1)
            x = np.clip(xs + dx, 0, width - 1)
            usable = candidate[y, x]
            direction = color[y, x] - background
            norm = np.maximum((direction * direction).sum(axis=1), 1e-6)
            a = np.clip((pixel * direction).sum(axis=1) / norm, 0.0, 1.0)
            residual = ((pixel - a[:, None] * direction) ** 2).sum(axis=1) - 1e-3 * distance[y, x]
            better = usable & (residual < best)
            best[better] = residual[better]
            values[better] = a[better]
            reference[better] = color[y[better], x[better]]
            valid |= usable
    return values.astype(np.float32), valid, (ys, xs), reference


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
        self.big = []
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
            self.labels, self.counts, self.big, self.outside, alpha, loop, island_hold
        )
        for t, border in enumerate(self.borders):
            if border["key"]:
                self.state[t][1:] = CLEAR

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

        a = self.alpha[t].copy()
        light_subject = subject & self.light[t]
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

        # the background's own light pixels (blended into a narrow gap, or noise) are joined to what was cleared
        # through pixels nearly its colour, never across an outline
        faint = light_subject & (self.distance[t] <= _REACH_FACTOR * self.tolerance)
        keyed = _keyness(self.color[t], self.backgrounds[t]) if self.borders[t]["key"] else None
        bleed = np.zeros_like(subject)
        if keyed is not None:  # a video's bleed of the key into the subject's edge, or into a gap, is the key too
            leaning = subject & (keyed >= _KEY_SPILL)
            faint |= leaning
            bleed = leaning & (self.distance[t] <= self.light_levels)
        count, joined = cv2.connectedComponents((cleared | faint).astype(np.uint8), connectivity=4)
        touching = np.zeros(count, dtype=bool)
        touching[np.unique(joined[cleared])] = True
        touching[0] = False
        reached = (touching[joined] & faint) | bleed
        ring = cv2.dilate((cleared | reached).astype(np.uint8), _KERNEL3, iterations=_EDGE_RADIUS).astype(bool)
        supported = cv2.dilate((a > _HALF).astype(np.uint8), _KERNEL3).astype(bool)
        band = subject & (reached | ring) & supported
        values, valid, (ys, xs), reference = _reference_alpha(
            self.color[t], self.backgrounds[t], self.distance[t], cleared, band, keyed
        )
        a[ys, xs] = np.where(valid, values, 0.0)
        classes[ys[valid], xs[valid]] = EDGE_FROM_COLOR
        classes[ys[~valid], xs[~valid]] = EDGE_CLEARED
        ground = bleed & ~band  # bleed with nothing opaque beside it is the ground
        a[ground] = 0.0
        classes[ground] = EDGE_CLEARED
        rgb = _unblend(self.color[t], a, self.backgrounds[t])
        if keyed is not None:  # on a key the soft edge takes its reference's colour: no key in it, no overshoot
            rgb[ys[valid], xs[valid]] = reference[valid]
            # and the key's bleed a few pixels inside the edge loses its lean the key's way (a despill)
            near = cv2.dilate((cleared | reached).astype(np.uint8), _KERNEL3, iterations=_REFERENCE_RADIUS)
            tinted = near.astype(bool) & (a > 0.0)
            lean = np.clip(_keyness(rgb[tinted], self.backgrounds[t]), 0.0, None)
            key = self.backgrounds[t] - self.backgrounds[t].mean()
            rgb[tinted] = np.clip(rgb[tinted] - lean[:, None] * key, 0.0, 255.0)
        return a, rgb, classes


# endregion


def clean_loop_cutout(
    image: Any,
    *,
    tolerance: int = 8,
    light_levels: int = 48,
    temporal_radius: int = 2,
    island_hold: float = 0.5,
    loop: bool = True,
    background_color: Any = None,
) -> tuple[torch.Tensor, dict[str, Any]]:
    """The cleaned RGBA batch [N,H,W,4] and its receipt; see the module's docstring."""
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
    for t in range(frames):
        a, rgb, classes = state.clean(t)
        before, after = alpha[t] > _HALF, a > _HALF
        if not after.any():
            raise ValueError(f"frame {t}: nothing of the subject is left after cleaning: the frame is empty.")
        cleaned_alpha[t] = a
        out[t, ..., :3] = rgb / 255.0
        out[t, ..., 3] = a
        frame_receipts.append(
            {
                "index": t,
                "background": state.borders[t],
                "outsidePixels": int((classes == OUTSIDE).sum()),
                "clearedPixels": int((before & ~after).sum()),
                "clearedOutsidePixels": int((before & (classes == OUTSIDE)).sum()),
                "restoredPixels": int((~before & after).sum()),
                "islands": int(state.counts[t] - 1),
                "islandPixelsKept": int((classes == ISLAND_KEPT).sum()),
                "islandPixelsCleared": int((classes == ISLAND_CLEARED).sum()),
                "edgePixelsFromColor": int((classes == EDGE_FROM_COLOR).sum()),
                "edgePixelsCleared": int((classes == EDGE_CLEARED).sum()),
                "subjectPixels": int(after.sum()),
                "haloBefore": _halo(color[t], alpha[t], state.backgrounds[t], light_levels),
                "haloAfter": _halo(rgb, a, state.backgrounds[t], light_levels),
            }
        )
    flicker_before = _light_flicker(state.light, alpha, bool(loop))
    flicker_after = _light_flicker(state.light, cleaned_alpha, bool(loop))
    for t, entry in enumerate(frame_receipts):
        entry["lightFlickerBefore"] = flicker_before[t]
        entry["lightFlickerAfter"] = flicker_after[t]

    def mean(key: str) -> float:
        return round(sum(entry[key] for entry in frame_receipts) / frames, 1)

    receipt = {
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
            "openPeak": _OPEN_PEAK,
            "minimumIslandPixels": _MIN_ISLAND_PIXELS,
        },
        "summary": {
            "lightFlickerBefore": mean("lightFlickerBefore"),
            "lightFlickerAfter": mean("lightFlickerAfter"),
            "haloBefore": mean("haloBefore"),
            "haloAfter": mean("haloAfter"),
            "clearedPixels": mean("clearedPixels"),
            "restoredPixels": mean("restoredPixels"),
            "islandTracks": state.track_count,
            "islandTracksKept": sum(1 for track in state.tracks if track["kept"]),
            "islandPixelsKept": mean("islandPixelsKept"),
            "islandPixelsCleared": mean("islandPixelsCleared"),
            "edgePixelsFromColor": mean("edgePixelsFromColor"),
            "edgePixelsCleared": mean("edgePixelsCleared"),
        },
        "tracks": state.tracks,
        "frames": frame_receipts,
    }
    return torch.from_numpy(out), receipt


def _preview_indices(frame_count: int) -> list[int]:
    if frame_count <= _MAX_PREVIEWS:
        return list(range(frame_count))
    return [round(index * (frame_count - 1) / (_MAX_PREVIEWS - 1)) for index in range(_MAX_PREVIEWS)]


class LF_CleanLoopCutout:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (
                    Input.IMAGE,
                    {
                        "tooltip": (
                            "The cutout's frames in loop order, as a batch or a list of one size: RGBA with the "
                            "shot's own colour everywhere and the matte's alpha beside it, as a background remover "
                            "leaves them (a plain-background shot, camera locked)."
                        )
                    },
                ),
                "tolerance": (
                    Input.INTEGER,
                    {
                        "default": 8,
                        "min": 1,
                        "max": 64,
                        "step": 1,
                        "tooltip": (
                            "Levels (0-255, per channel) within which a pixel counts as the background colour. "
                            "The flood from the border passes only these, so it stops at the subject's outline."
                        ),
                    },
                ),
                "light_levels": (
                    Input.INTEGER,
                    {
                        "default": 48,
                        "min": 1,
                        "max": 255,
                        "step": 1,
                        "tooltip": (
                            "Levels from the background colour within which a subject pixel counts as light: its "
                            "alpha is the matte's median over neighbouring frames, and where it touches cleared "
                            "background its alpha comes from its colour. At least the tolerance."
                        ),
                    },
                ),
                "temporal_radius": (
                    Input.INTEGER,
                    {
                        "default": 2,
                        "min": 0,
                        "max": 12,
                        "step": 1,
                        "tooltip": "Frames on each side whose matte a light pixel takes the median of (0: none).",
                    },
                ),
                "island_hold": (
                    Input.FLOAT,
                    {
                        "default": 0.5,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.05,
                        "tooltip": (
                            "Mean matte alpha over a whole track at or above which an enclosed island of the "
                            "background colour is kept as the subject's own (a white garment), in every frame."
                        ),
                    },
                ),
                "loop": (
                    Input.BOOLEAN,
                    {
                        "default": True,
                        "tooltip": "The frames close into a loop: the last frame's neighbour is the first.",
                    },
                ),
                "background_color": (
                    Input.STRING,
                    {
                        "default": "",
                        "tooltip": "#rrggbb of the plain background, or empty to read it from each frame's border.",
                    },
                ),
            },
            "optional": {
                "ui_widget": (Input.LF_MASONRY, {"default": {}}),
            },
            "hidden": {"node_id": "UNIQUE_ID"},
        }

    CATEGORY = CATEGORY
    DESCRIPTION = (
        "Clean a plain-background cutout batch as a loop: clear the background the flood from the border reaches, "
        "keep or clear each enclosed background-coloured island once over the whole loop, steady light pixels over "
        "neighbouring frames, and take the soft edge's alpha from colour with the background unblended."
    )
    FUNCTION = FUNCTION
    INPUT_IS_LIST = True
    OUTPUT_NODE = True
    OUTPUT_TOOLTIPS = (
        "Cleaned RGBA frames as one batch, in the input's order: straight colour with the background unblended.",
        "lf.clean_loop_cutout.receipt.v1: per frame the background colour and spread, the pixels cleared, restored "
        "and decided, the light flicker and halo before and after.",
        "The same cleaned frames as an authoritative list.",
    )
    OUTPUT_IS_LIST = (False, False, True)
    RETURN_NAMES = ("image", "receipt", "image_list")
    RETURN_TYPES = (Input.IMAGE, Input.JSON, Input.IMAGE)

    def on_exec(
        self,
        image: Any,
        tolerance: Any = 8,
        light_levels: Any = 48,
        temporal_radius: Any = 2,
        island_hold: Any = 0.5,
        loop: Any = True,
        background_color: Any = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        cleaned, receipt = clean_loop_cutout(
            image,
            tolerance=normalize_list_to_value(tolerance),
            light_levels=normalize_list_to_value(light_levels),
            temporal_radius=normalize_list_to_value(temporal_radius),
            island_hold=normalize_list_to_value(island_hold),
            loop=bool(normalize_list_to_value(loop)),
            background_color=normalize_list_to_value(background_color),
        )

        displayed = _preview_indices(int(cleaned.shape[0]))
        nodes: list[dict[str, Any]] = []
        for masonry_index, frame_index in enumerate(displayed):
            preview = cache_generated_preview(cleaned[frame_index].unsqueeze(0))
            node = create_masonry_node(f"Cleaned frame {frame_index}", preview.url, masonry_index)
            node["cells"]["lfImage"]["htmlProps"]["title"] = f"Cleaned frame {frame_index}"
            nodes.append(node)
        payload = {
            "dataset": {"nodes": nodes},
            "receipt": receipt,
            "preview": {
                "displayedFrameIndices": displayed,
                "displayedFrameCount": len(displayed),
                "totalFrameCount": int(cleaned.shape[0]),
                "truncated": len(displayed) < int(cleaned.shape[0]),
            },
        }
        safe_send_sync("cleanloopcutout", payload, normalize_list_to_value(kwargs.get("node_id")))
        _, image_list = normalize_output_image(cleaned)
        return {"ui": {"lf_output": [payload]}, "result": (cleaned, receipt, image_list)}


NODE_CLASS_MAPPINGS = {
    "LF_CleanLoopCutout": LF_CleanLoopCutout,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CleanLoopCutout": "Clean loop cutout",
}
