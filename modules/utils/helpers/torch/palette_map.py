"""Map pictures onto a fixed palette: each colour becomes the palette's nearest in OKLab, lightness optionally weighted.

The palette is read from palette pictures: each distinct opaque colour once, in the order it first appears (row by
row). Distances are squared OKLab differences with the lightness term multiplied by ``lightness_weight``; alpha is
kept as it came. The receipt counts the colours each picture uses and how far they moved, and for a batch of frames
of one size how much changes from one frame to the next, the last to the first included (a loop).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import torch

PALETTE_MAP_RECEIPT_SCHEMA = "lf.palette_map.receipt.v1"
MAX_PALETTE_COLOURS = 4096
_CHUNK = 16384

_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])


def oklab(rgb: np.ndarray) -> np.ndarray:
    """OKLab of sRGB colours in 0..255 (any leading shape, last axis RGB)."""
    value = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)
    return np.cbrt(linear @ _M1.T) @ _M2.T


def _bytes(image: torch.Tensor) -> np.ndarray:
    return image[0].clamp(0.0, 1.0).mul(255.0).round().to(torch.uint8).cpu().numpy()


def palette_colours(palettes: list[torch.Tensor]) -> np.ndarray:
    """The distinct opaque colours of the palette pictures as [N,3] uint8, in first-appearance order."""
    found: list[np.ndarray] = []
    for index, palette in enumerate(palettes):
        if palette.ndim != 4 or palette.shape[0] != 1 or palette.shape[-1] not in (3, 4):
            raise ValueError(f"palette {index} must be a [1,H,W,3|4] IMAGE, not {tuple(palette.shape)}.")
        pixels = _bytes(palette)
        keep = pixels[..., 3] > 127 if pixels.shape[-1] == 4 else np.ones(pixels.shape[:2], dtype=bool)
        found.append(pixels[..., :3][keep].reshape(-1, 3))
    every = np.concatenate(found) if found else np.zeros((0, 3), np.uint8)
    if len(every) == 0:
        raise ValueError("the palette has no opaque colour.")
    _, first = np.unique(every, axis=0, return_index=True)
    colours = every[np.sort(first)]
    if len(colours) > MAX_PALETTE_COLOURS:
        raise ValueError(f"the palette has {len(colours)} colours, past the {MAX_PALETTE_COLOURS} it can hold.")
    return colours


def _nearest(colours: np.ndarray, palette_lab: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For [M,3] uint8 colours: the nearest palette index and its distance (the weighted OKLab norm)."""
    lab = oklab(colours.astype(np.float64))
    indices = np.empty(len(colours), dtype=np.int64)
    distances = np.empty(len(colours), dtype=np.float64)
    for start in range(0, len(colours), _CHUNK):
        part = lab[start:start + _CHUNK]
        squared = (((part[:, None, :] - palette_lab[None]) ** 2) * weight).sum(axis=-1)
        best = squared.argmin(axis=-1)
        indices[start:start + _CHUNK] = best
        distances[start:start + _CHUNK] = np.sqrt(squared[np.arange(len(part)), best])
    return indices, distances


def _frame_change(mapped: list[np.ndarray]) -> dict[str, Any] | None:
    if len(mapped) < 2:
        return None
    if len({frame.shape for frame in mapped}) > 1:
        return {"policy": "cyclic", "comparable": False, "reason": "the pictures differ in size or channels"}
    pairs = []
    for current, following in zip(mapped, mapped[1:] + mapped[:1]):
        if current.shape[-1] == 4:
            shown = (current[..., 3] > 0) | (following[..., 3] > 0)
        else:
            shown = np.ones(current.shape[:2], dtype=bool)
        changed = np.any(current != following, axis=-1) & shown
        pairs.append(float(changed.sum() / max(1, shown.sum())))
    return {"policy": "cyclic", "comparable": True,
            "measure": "share of pixels shown in either frame whose RGBA bytes differ",
            "pairs": pairs, "mean": float(np.mean(pairs))}


def map_to_palette(images: list[torch.Tensor], palette: np.ndarray, *,
                   lightness_weight: float) -> tuple[list[torch.Tensor], dict[str, Any]]:
    """Each [1,H,W,C] picture with its colours replaced by the palette's nearest; alpha kept; and the receipt."""
    if not images:
        raise ValueError("image must hold at least one picture.")
    if (isinstance(lightness_weight, bool) or not isinstance(lightness_weight, (int, float))
            or not 0.0 < lightness_weight <= 16.0):
        raise ValueError(f"lightness_weight must be a number above 0 and at most 16, not {lightness_weight!r}.")
    palette = np.asarray(palette, dtype=np.uint8).reshape(-1, 3)
    palette_lab = oklab(palette.astype(np.float64))
    weight = np.array([float(lightness_weight), 1.0, 1.0])

    outputs: list[torch.Tensor] = []
    mapped_bytes: list[np.ndarray] = []
    items: list[dict[str, Any]] = []
    for index, image in enumerate(images):
        if image.ndim != 4 or image.shape[0] != 1 or image.shape[-1] not in (3, 4):
            raise ValueError(f"image {index} must be a [1,H,W,3|4] IMAGE, not {tuple(image.shape)}.")
        pixels = _bytes(image)
        height, width = pixels.shape[:2]
        flat = pixels[..., :3].reshape(-1, 3)
        unique, inverse = np.unique(flat, axis=0, return_inverse=True)
        nearest, distance = _nearest(unique, palette_lab, weight)
        index_map = nearest[inverse.reshape(-1)].reshape(height, width)
        distance_map = distance[inverse.reshape(-1)].reshape(height, width)
        rgb = palette[index_map]
        has_alpha = pixels.shape[-1] == 4
        opaque = pixels[..., 3] > 127 if has_alpha else np.ones((height, width), dtype=bool)

        out = torch.from_numpy(rgb.astype(np.float32) / 255.0).to(device=image.device)
        if has_alpha:
            out = torch.cat([out, image[0, ..., 3:4].float().clamp(0.0, 1.0).to(out.device)], dim=-1)
            mapped_bytes.append(np.dstack([rgb, pixels[..., 3]]))
        else:
            mapped_bytes.append(rgb)
        outputs.append(out[None].to(dtype=image.dtype if image.is_floating_point() else torch.float32))
        used = np.unique(index_map[opaque])
        moved = distance_map[opaque]
        items.append({
            "index": index,
            "width": int(width),
            "height": int(height),
            "opaque": int(opaque.sum()),
            "coloursUsed": int(len(used)),
            "indices": [int(value) for value in used],
            "meanDistance": float(moved.mean()) if moved.size else 0.0,
            "maxDistance": float(moved.max()) if moved.size else 0.0,
        })

    receipt = {
        "schema": PALETTE_MAP_RECEIPT_SCHEMA,
        "space": "oklab",
        "lightnessWeight": float(lightness_weight),
        "paletteColours": int(len(palette)),
        "opaquePolicy": "alpha above 127 of 255 counts as opaque in the colour counts",
        "images": items,
        "frameChange": _frame_change(mapped_bytes),
    }
    return outputs, receipt
