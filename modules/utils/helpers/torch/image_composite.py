"""Shared tensor primitives for deterministic image composites."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import torch
import torch.nn.functional as F


MAX_COMPOSITE_PIXELS = 64_000_000

_ALPHA_EPSILON = 1e-6
_ALPHA_SNAP = 1e-4
_MAX_LABEL_LENGTH = 64


def validate_composite_image(image: torch.Tensor, name: str) -> torch.Tensor:
    """Validate and normalize a Comfy IMAGE tensor for compositing."""

    if not isinstance(image, torch.Tensor):
        raise TypeError(f"{name} must be an IMAGE tensor.")

    if image.ndim == 3:
        image = image.unsqueeze(0)
    if image.ndim != 4:
        raise ValueError(
            f"{name} must use BHWC or HWC layout; got shape {tuple(image.shape)}."
        )

    batch, height, width, channels = image.shape
    if batch < 1 or height < 1 or width < 1:
        raise ValueError(f"{name} must contain at least one non-empty image.")
    if channels not in (3, 4):
        raise ValueError(
            f"{name} must have 3 (RGB) or 4 (RGBA) channels; got {channels}."
        )
    if not torch.is_floating_point(image):
        raise TypeError(f"{name} must be a floating-point IMAGE tensor in [0, 1].")
    if not bool(torch.isfinite(image).all()):
        raise ValueError(f"{name} contains NaN or infinite values.")

    return image.to(dtype=torch.float32).clamp(0.0, 1.0)


def validate_composite_integer(value: int, name: str, *, minimum: int) -> int:
    """Validate an integer option used to size an image composite."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"{name} must be an integer greater than or equal to {minimum}."
        )
    if value < minimum:
        raise ValueError(f"{name} must be greater than or equal to {minimum}.")
    return value


RESIZE_FILTERS = ("bicubic", "nearest")


def resize_composite_image(
    image: torch.Tensor,
    target_height: int,
    target_width: int,
    *,
    resize_filter: str = "bicubic",
) -> torch.Tensor:
    """Resize a BHWC image batch, preserving RGBA through premultiplication.

    ``resize_filter`` "nearest" copies each source texel whole, alpha included, so a map scaled up for inspection
    shows its texels rather than a blend between them.
    """

    if resize_filter not in RESIZE_FILTERS:
        raise ValueError("resize_filter must be one of: " + ", ".join(RESIZE_FILTERS) + ".")
    if image.shape[1:3] == (target_height, target_width):
        return image

    channels_first = image.permute(0, 3, 1, 2)
    if resize_filter == "nearest":
        resized = F.interpolate(channels_first, size=(target_height, target_width), mode="nearest-exact")
        return resized.permute(0, 2, 3, 1)
    resize_options = {
        "size": (target_height, target_width),
        "mode": "bicubic",
        "align_corners": False,
        "antialias": True,
    }

    if image.shape[-1] == 4:
        rgb = channels_first[:, :3]
        alpha = channels_first[:, 3:4]
        resized_alpha = F.interpolate(alpha, **resize_options).clamp(0.0, 1.0)
        # the filter's rounding leaves an opaque or clear area a hair off 1 or 0, which a truncating save writes a
        # level short (an opaque figure saved at 254): snap it back
        resized_alpha = torch.where(resized_alpha > 1.0 - _ALPHA_SNAP, torch.ones_like(resized_alpha), resized_alpha)
        resized_alpha = torch.where(resized_alpha < _ALPHA_SNAP, torch.zeros_like(resized_alpha), resized_alpha)
        resized_premultiplied = F.interpolate(rgb * alpha, **resize_options).clamp(
            0.0, 1.0
        )
        resized_rgb = torch.where(
            resized_alpha > _ALPHA_EPSILON,
            resized_premultiplied / resized_alpha.clamp_min(_ALPHA_EPSILON),
            torch.zeros_like(resized_premultiplied),
        ).clamp(0.0, 1.0)
        resized = torch.cat((resized_rgb, resized_alpha), dim=1)
    else:
        resized = F.interpolate(channels_first, **resize_options).clamp(0.0, 1.0)

    return resized.permute(0, 2, 3, 1)


def promote_to_rgba(image: torch.Tensor) -> torch.Tensor:
    """Return an RGBA image batch, adding an opaque alpha channel to RGB."""

    if image.shape[-1] == 4:
        return image
    alpha = torch.ones(
        (*image.shape[:-1], 1), device=image.device, dtype=image.dtype
    )
    return torch.cat((image, alpha), dim=-1)


def _normalized_label(value: str, max_length: int = _MAX_LABEL_LENGTH) -> str:
    label = str(value).replace("\r", " ").replace("\n", " ").strip()
    return label[:max_length]


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> int:
    if hasattr(draw, "textlength"):
        return int(round(draw.textlength(text, font=font)))
    return draw.textsize(text, font=font)[0]  # pragma: no cover - compatibility with older Pillow releases


def _wrapped_lines(
    label: str, draw: ImageDraw.ImageDraw, font: ImageFont.ImageFont, width: int
) -> list[str]:
    """Break a label into lines no wider than ``width``: at its spaces, and inside a word wider than the width."""

    lines: list[str] = []
    line = ""
    for word in label.split():
        candidate = f"{line} {word}" if line else word
        if _text_width(draw, candidate, font) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
            line = ""
        for character in word:
            if line and _text_width(draw, line + character, font) > width:
                lines.append(line)
                line = ""
            line += character
    if line:
        lines.append(line)
    return lines


def render_label_chip(
    label: str,
    *,
    max_width: int,
    max_height: int,
    channels: int,
    max_length: int = _MAX_LABEL_LENGTH,
    wrap: bool = False,
) -> torch.Tensor | None:
    """Render a deterministic black-and-white label chip as an HWC tensor.

    The label keeps its first ``max_length`` characters: a caller whose own limit is longer (a grid's title) passes it.
    A chip is clipped to ``max_width``; with ``wrap`` the label instead breaks into lines that fit it, at its spaces
    and inside a word wider than the width, and the chip grows past ``max_height`` (which still sets its font size)
    so every character is drawn.
    """

    label = _normalized_label(label, max_length)
    if not label or max_width < 1 or max_height < 1:
        return None

    font_size = max(8, min(32, max_height // 8))
    try:
        font = ImageFont.load_default(size=font_size)
    except TypeError:  # pragma: no cover - compatibility with older Pillow releases
        font = ImageFont.load_default()

    probe = Image.new("L", (1, 1))
    probe_draw = ImageDraw.Draw(probe)
    padding = max(2, font_size // 4)
    spacing = max(2, font_size // 4)
    if wrap:
        lines = _wrapped_lines(label, probe_draw, font, max(1, max_width - padding * 2))
        label = chr(10).join(lines)
    # one line measures and draws as before; a wrapped label's newlines hand both to Pillow's multiline path
    if hasattr(probe_draw, "textbbox"):
        left, top, right, bottom = probe_draw.textbbox(
            (0, 0), label, font=font, spacing=spacing, align="center"
        )
        # a multiline box is measured in fractional pixels on Pillow 10+; the chip is whole ones
        left, top = math.floor(left), math.floor(top)
        text_width = max(1, math.ceil(right) - left)
        text_height = max(1, math.ceil(bottom) - top)
    else:  # pragma: no cover - compatibility with older Pillow releases
        text_width, text_height = probe_draw.multiline_textsize(label, font=font, spacing=spacing)
        left = top = 0

    chip_width = min(max_width, text_width + padding * 2)
    chip_height = text_height + padding * 2
    if not wrap:
        chip_height = min(max_height, chip_height)
    if chip_width < 1 or chip_height < 1:
        return None

    mode = "RGBA" if channels == 4 else "RGB"
    background = (0, 0, 0, 255) if channels == 4 else (0, 0, 0)
    foreground = (255, 255, 255, 255) if channels == 4 else (255, 255, 255)
    chip = Image.new(mode, (chip_width, chip_height), background)
    draw = ImageDraw.Draw(chip)
    draw.text(
        (padding - left, padding - top),
        label,
        fill=foreground,
        font=font,
        spacing=spacing,
        align="center",
    )
    pixels = np.array(chip, dtype=np.float32, copy=True) / 255.0
    return torch.from_numpy(pixels)


__all__ = [
    "MAX_COMPOSITE_PIXELS",
    "RESIZE_FILTERS",
    "promote_to_rgba",
    "render_label_chip",
    "resize_composite_image",
    "validate_composite_image",
    "validate_composite_integer",
]
