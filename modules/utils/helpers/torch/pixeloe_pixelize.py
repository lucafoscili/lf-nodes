"""Pixelize pictures with PixelOE (contrast-aware outline expansion) at a target height, keeping a figure's alpha.

PixelOE is an optional dependency (``requirements-pixeloe.txt``): it is imported when a picture is pixelized, and a
missing install fails loud. The figure's alpha comes from the picture's own alpha, a mask, or a flood from the
picture's corners over a flat background. With a target height, the figure's box (the alpha's bounds) is scaled so it
stands ``target_height * pixel_size`` pixels tall, then PixelOE turns each ``pixel_size`` cell into one pixel. A
``shared`` fit uses one box, the union over every picture, so frames of a loop share one scale and one grid and never
jitter from frame to frame; ``each`` stands every picture at the target height on its own.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import re
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

PIXELOE_RECEIPT_SCHEMA = "lf.pixeloe_pixelize.receipt.v1"
PIXELOE_MODES = ("contrast", "k_centroid", "lanczos", "nearest", "bilinear", "bicubic", "area")
ALPHA_SOURCES = ("image", "mask", "corner_flood", "opaque")
FITS = ("shared", "each")
MAX_PIXEL_SIZE = 32
MAX_TARGET_HEIGHT = 1024
MAX_INTERMEDIATE_EDGE = 8192
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def load_pixeloe():
    """PixelOE's torch ``pixelize`` and its version; a missing install is an error naming how to install it."""
    try:
        module = importlib.import_module("pixeloe.torch.pixelize")
    except ImportError as error:
        raise RuntimeError(
            "PixelOE is required for this node and is not installed; install requirements-pixeloe.txt "
            f"(pip install pixeloe) into ComfyUI's environment ({error})."
        ) from error
    try:
        version = importlib.metadata.version("pixeloe")
    except importlib.metadata.PackageNotFoundError:
        version = "unknown"
    return module.pixelize, version


def parse_matte(value: Any) -> tuple[float, float, float]:
    match = _HEX.match(str(value).strip()) if isinstance(value, str) else None
    if not match:
        raise ValueError(f"matte must be a #rrggbb colour, not {value!r}.")
    digits = match.group(1)
    return tuple(int(digits[index:index + 2], 16) / 255.0 for index in (0, 2, 4))


def _integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
        raise ValueError(f"{name} must be a whole number, not {value!r}.")
    if not minimum <= int(value) <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, not {value}.")
    return int(value)


def _choice(value: Any, name: str, options: tuple[str, ...]) -> str:
    if value not in options:
        raise ValueError(f"{name} must be one of {', '.join(options)}, not {value!r}.")
    return value


def corner_flood_background(rgb: np.ndarray, threshold: int) -> np.ndarray:
    """Where a flat background is: the pixels 4-connected to a corner whose colour stays within ``threshold`` of
    that corner's (the sum of the three channels' differences, 0..765, as Pillow's flood fill measures it)."""
    import cv2

    height, width = rgb.shape[:2]
    pixels = rgb.astype(np.int32)
    background = np.zeros((height, width), dtype=bool)
    for y, x in ((0, 0), (0, width - 1), (height - 1, 0), (height - 1, width - 1)):
        if background[y, x]:
            continue
        near = np.abs(pixels - pixels[y, x]).sum(axis=-1) <= threshold
        _, labels = cv2.connectedComponents(near.astype(np.uint8), connectivity=4)
        background |= labels == labels[y, x]
    return background


def _alpha(image: torch.Tensor, index: int, source: str, mask: torch.Tensor | None, threshold: int) -> torch.Tensor:
    """The picture's alpha as [H,W] in 0..1 from the chosen source."""
    height, width, channels = (int(value) for value in image.shape[1:])
    if source == "image":
        if channels != 4:
            raise ValueError(
                f"image {index} has no alpha channel; choose alpha_source mask (wire a mask), corner_flood (a flat "
                "background) or opaque."
            )
        return image[0, ..., 3].clamp(0.0, 1.0)
    if source == "mask":
        if mask is None:
            raise ValueError("alpha_source mask needs a mask wired to the mask input (white on the figure).")
        if tuple(mask.shape[-2:]) != (height, width):
            raise ValueError(
                f"the mask for image {index} is {mask.shape[-1]}x{mask.shape[-2]}, not the image's {width}x{height}."
            )
        return mask.reshape(height, width).to(image.dtype).clamp(0.0, 1.0)
    if source == "corner_flood":
        rgb = image[0, ..., :3].clamp(0.0, 1.0).mul(255.0).round().to(torch.uint8).cpu().numpy()
        background = corner_flood_background(rgb, threshold)
        return torch.from_numpy(~background).to(dtype=image.dtype, device=image.device)
    return torch.ones((height, width), dtype=image.dtype, device=image.device)


def _box(alpha: torch.Tensor, cut: float) -> tuple[int, int, int, int] | None:
    support = alpha > cut
    rows = torch.nonzero(support.any(dim=1)).flatten()
    if rows.numel() == 0:
        return None
    columns = torch.nonzero(support.any(dim=0)).flatten()
    return int(columns[0]), int(rows[0]), int(columns[-1]), int(rows[-1])


def _box_receipt(box: tuple[int, int, int, int]) -> dict[str, int]:
    left, top, right, bottom = box
    return {"left": left, "top": top, "right": right, "bottom": bottom,
            "width": right - left + 1, "height": bottom - top + 1}


def _resize(plane: torch.Tensor, height: int, width: int) -> torch.Tensor:
    """[C,H,W] resized with antialiased bicubic, clamped to 0..1."""
    if tuple(plane.shape[1:]) == (height, width):
        return plane
    return F.interpolate(plane[None], size=(height, width), mode="bicubic", align_corners=False,
                         antialias=True)[0].clamp(0.0, 1.0)


def _pad(plane: torch.Tensor, top: int, bottom: int, left: int, right: int, value: torch.Tensor) -> torch.Tensor:
    """[C,H,W] padded with a constant per channel."""
    channels, height, width = plane.shape
    out = value.reshape(channels, 1, 1).expand(channels, height + top + bottom, width + left + right).clone()
    out[:, top:top + height, left:left + width] = plane
    return out


def pixelize_sprites(
    images: list[torch.Tensor],
    *,
    target_height: int,
    pixel_size: int,
    thickness: int,
    mode: str,
    color_match: bool,
    alpha_source: str,
    flood_threshold: int,
    alpha_cut: float,
    fit: str,
    matte: str,
    masks: Any = None,
) -> tuple[list[torch.Tensor], list[torch.Tensor], dict[str, Any]]:
    """Each [1,H,W,C] picture as an RGBA sprite [1,h,w,4]: PixelOE's colours, its alpha binary (a cell is opaque when
    more than ``alpha_cut`` of it is covered) and black under transparent pixels; each picture's figure as cut, RGBA
    at the source's resolution, cropped to its box (the whole canvas without a target height); and the receipt."""
    if not images:
        raise ValueError("image must hold at least one picture.")
    target_height = _integer(target_height, "target_height", 0, MAX_TARGET_HEIGHT)
    pixel_size = _integer(pixel_size, "pixel_size", 2, MAX_PIXEL_SIZE)
    thickness = _integer(thickness, "thickness", 0, 16)
    mode = _choice(mode, "mode", PIXELOE_MODES)
    alpha_source = _choice(alpha_source, "alpha_source", ALPHA_SOURCES)
    fit = _choice(fit, "fit", FITS)
    flood_threshold = _integer(flood_threshold, "flood_threshold", 0, 765)
    if isinstance(alpha_cut, bool) or not isinstance(alpha_cut, (int, float)) or not 0.0 <= alpha_cut < 1.0:
        raise ValueError(f"alpha_cut must be a number from 0 up to (not including) 1, not {alpha_cut!r}.")
    matte_rgb = parse_matte(matte)
    color_match = bool(color_match)

    mask_list: list[torch.Tensor | None] = [None] * len(images)
    if alpha_source == "mask":
        if masks is None:
            raise ValueError("alpha_source mask needs a mask wired to the mask input (white on the figure).")
        from ..logic.normalize_masks_for_images import normalize_masks_for_images

        found = normalize_masks_for_images(masks, len(images))
        mask_list = found * len(images) if len(found) == 1 else list(found)

    for index, image in enumerate(images):
        if image.ndim != 4 or image.shape[0] != 1 or image.shape[-1] not in (3, 4):
            raise ValueError(f"image {index} must be a [1,H,W,3|4] IMAGE, not {tuple(image.shape)}.")
    if fit == "shared" and len({tuple(image.shape[1:3]) for image in images}) > 1:
        sizes = ", ".join(f"{int(image.shape[2])}x{int(image.shape[1])}" for image in images)
        raise ValueError(f"a shared fit needs every picture on one canvas, not {sizes}; use fit each for stills.")

    alphas = [_alpha(image.float(), index, alpha_source, mask_list[index], flood_threshold)
              for index, image in enumerate(images)]
    boxes: list[tuple[int, int, int, int] | None] = [None] * len(images)
    if target_height:
        found_boxes = []
        for index, alpha in enumerate(alphas):
            box = _box(alpha, alpha_cut)
            if box is None:
                raise ValueError(f"image {index} has no figure: no pixel's alpha is above alpha_cut {alpha_cut}.")
            found_boxes.append(box)
        if fit == "shared":
            union = (min(box[0] for box in found_boxes), min(box[1] for box in found_boxes),
                     max(box[2] for box in found_boxes), max(box[3] for box in found_boxes))
            boxes = [union] * len(images)
        else:
            boxes = found_boxes

    pixelize, version = load_pixeloe()
    margin_cells = max(1, -(-thickness // pixel_size))
    margin = margin_cells * pixel_size
    outputs: list[torch.Tensor] = []
    figures: list[torch.Tensor] = []
    items: list[dict[str, Any]] = []
    for index, (image, alpha, box) in enumerate(zip(images, alphas, boxes)):
        picture = image[0].float().clamp(0.0, 1.0)
        source_height, source_width = int(picture.shape[0]), int(picture.shape[1])
        matte_t = torch.tensor(matte_rgb, dtype=picture.dtype, device=picture.device)
        flat = picture[..., :3] * alpha[..., None] + matte_t * (1.0 - alpha[..., None])
        rgb = flat.permute(2, 0, 1)
        cover = alpha[None]
        figure = torch.cat([picture[..., :3], alpha[..., None]], dim=-1)
        scale = 1.0
        if box is not None:
            left, top, right, bottom = box
            figure = figure[top:bottom + 1, left:right + 1]
            rgb = rgb[:, top:bottom + 1, left:right + 1]
            cover = cover[:, top:bottom + 1, left:right + 1]
            scale = target_height * pixel_size / (bottom - top + 1)
            height = target_height * pixel_size
            width = max(1, round((right - left + 1) * scale))
            if max(height, width) > MAX_INTERMEDIATE_EDGE:
                raise ValueError(
                    f"image {index} would be pixelized from {width}x{height} pixels, past {MAX_INTERMEDIATE_EDGE}: "
                    "lower target_height or pixel_size."
                )
            rgb = _resize(rgb, height, width)
            cover = _resize(cover, height, width)
        height, width = int(rgb.shape[1]), int(rgb.shape[2])
        pad_h, pad_w = (-height) % pixel_size, (-width) % pixel_size
        top_pad, left_pad = pad_h // 2, pad_w // 2
        cover = _pad(cover, top_pad, pad_h - top_pad, left_pad, pad_w - left_pad, torch.zeros(1))
        rgb = _pad(rgb, top_pad + margin, pad_h - top_pad + margin, left_pad + margin, pad_w - left_pad + margin,
                   matte_t)
        cells_h, cells_w = int(cover.shape[1]) // pixel_size, int(cover.shape[2]) // pixel_size

        down = pixelize(rgb[None], pixel_size=pixel_size, thickness=thickness, mode=mode,
                        do_color_match=color_match, do_quant=False, no_post_upscale=True, backend="torch")
        expected = (1, 3, cells_h + 2 * margin_cells, cells_w + 2 * margin_cells)
        if tuple(down.shape) != expected:
            raise RuntimeError(f"PixelOE returned {tuple(down.shape)} for image {index}, not {expected}.")
        colours = down[0, :, margin_cells:margin_cells + cells_h, margin_cells:margin_cells + cells_w]
        coverage = cover.reshape(cells_h, pixel_size, cells_w, pixel_size).mean(dim=(1, 3))
        opaque = (coverage > alpha_cut).to(colours.dtype)
        sprite = torch.cat([colours.clamp(0.0, 1.0) * opaque, opaque[None]], dim=0).permute(1, 2, 0)[None]
        dtype = image.dtype if image.is_floating_point() else torch.float32
        outputs.append(sprite.to(dtype=dtype))
        figures.append(figure[None].contiguous().to(dtype=dtype))
        items.append({
            "index": index,
            "source": {"width": source_width, "height": source_height},
            "box": _box_receipt(box) if box is not None else None,
            "scale": scale,
            "intermediate": {"width": int(rgb.shape[2]) - 2 * margin, "height": int(rgb.shape[1]) - 2 * margin},
            "output": {"width": cells_w, "height": cells_h},
            "opaque": int(opaque.sum().item()),
        })

    receipt = {
        "schema": PIXELOE_RECEIPT_SCHEMA,
        "pixeloe": version,
        "settings": {"pixelSize": pixel_size, "thickness": thickness, "mode": mode, "colorMatch": color_match,
                     "quantize": False, "backend": "torch"},
        "targetHeight": target_height,
        "fit": fit,
        "alphaSource": alpha_source,
        "floodThreshold": flood_threshold if alpha_source == "corner_flood" else None,
        "alphaCut": float(alpha_cut),
        "matte": "#" + "".join(f"{round(channel * 255):02x}" for channel in matte_rgb),
        "marginCells": margin_cells,
        "boxPolicy": ("one union box over every picture" if fit == "shared" else "each picture's own box")
        if target_height else "whole canvas, no scaling",
        "images": items,
    }
    return outputs, figures, receipt
