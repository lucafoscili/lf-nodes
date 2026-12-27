"""Play several frame batches side by side, each a captioned cell, in step, and save the board as WebP, GIF or MP4.

Each item of ``image`` is one cell: a batch of frames, or one atlas that its ``atlases`` line splits into frames
row-major. Cells of unequal length each loop on their own or hold their last frame over the board's length (the longest
cell's, their least common multiple, or a count). A cell's frames fit the cell (by whole steps of nearest when they grow
by a whole factor, so pixel art stays sharp), or stand: each cell scaled by the one factor that stands its first frame's
opaque height at ``stand_height`` pixels, on the cell's floor, so a figure keeps its bob and its height beside another.
"""

from __future__ import annotations

from fractions import Fraction
import math
import os
from pathlib import Path
import re
from typing import Any

import numpy as np
from PIL import Image
import torch

from comfy_api.latest import io

from . import CATEGORY
from .image_grid import parse_captions
from ...utils.constants import Input
from ...utils.helpers.api import get_resource_url
from ...utils.helpers.comfy import get_comfy_dir, resolve_filepath
from ...utils.helpers.logic import normalize_input_image_batches, normalize_list_to_value
from ...utils.helpers.torch.image_composite import (
    promote_to_rgba,
    render_label_chip,
    resize_composite_image,
    validate_composite_image,
)
from ...utils.helpers.ui import create_cached_masonry_node, create_masonry_node
from ...utils.node import JSON, lf_schema, show, ui_widget


ANIMATED_GRID_RECEIPT_SCHEMA = "lf.animated_grid.receipt.v1"
PADS = ["loop", "hold"]
LENGTHS = ["longest", "lcm", "frames"]
PLACEMENTS = ["fit", "stand"]
MAX_FRAMES = 1000
MAX_BOARD_PIXELS = 400_000_000  # board frames x their pixels held at once (about 1.2 GB as 8-bit RGB)
MAX_ANIMATION_FPS = 50  # the most a WebP or GIF frame's whole milliseconds play
MAX_MP4_FPS = 120
MIN_CELL = 16
AUTO_LONGEST = 512
OPAQUE_LEVEL = 8  # a pixel is opaque past this alpha level of 255
_CAPTION_MARGIN = 4
_MAX_TITLE_LENGTH = 128
_ATLAS = re.compile(r"^(\d+)x(\d+)(?::(\d+))?$")
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def parse_background(text: Any) -> tuple[int, int, int]:
    """An (r, g, b) from ``#rrggbb`` or ``r,g,b``; anything else fails naming the field."""
    value = str(text).strip()
    match = _HEX.match(value)
    if match:
        digits = match.group(1)
        return tuple(int(digits[index:index + 2], 16) for index in (0, 2, 4))
    parts = [part.strip() for part in value.split(",")]
    if len(parts) == 3 and all(part.isdigit() and int(part) <= 255 for part in parts):
        return tuple(int(part) for part in parts)
    raise ValueError(f"background reads #rrggbb or r,g,b, not {text!r}.")


def _lines(text: Any, count: int, field: str) -> list[str]:
    """One line per cell; trailing blank lines past the cells are dropped; empty text gives every cell a blank."""
    if not isinstance(text, str):
        raise ValueError(f"{field} must be a string.")
    if not text.strip():
        return [""] * count
    lines = [line.strip() for line in text.replace("\r\n", "\n").split("\n")]
    while len(lines) > count and not lines[-1]:
        lines.pop()
    if len(lines) != count:
        raise ValueError(f"{field} holds {len(lines)} lines for {count} cells: give one line per cell.")
    return lines


def split_atlas(atlas: torch.Tensor, spec: str, index: int) -> torch.Tensor:
    """The frames of a ``COLUMNSxROWS[:COUNT]`` atlas, row-major, as one batch."""
    match = _ATLAS.match(spec)
    if not match:
        raise ValueError(f"atlases line {index + 1} reads COLUMNSxROWS, with :COUNT for its first frames (6x4:22), "
                         f"not {spec!r}.")
    columns, rows = int(match.group(1)), int(match.group(2))
    count = int(match.group(3)) if match.group(3) else columns * rows
    if not columns or not rows or not 1 <= count <= columns * rows:
        raise ValueError(f"atlases line {index + 1}: a {columns} x {rows} grid holds {columns * rows} frames, "
                         f"not {count}.")
    if atlas.shape[0] != 1:
        raise ValueError(f"cell {index + 1} is an atlas of one image, not a batch of {atlas.shape[0]}.")
    height, width = int(atlas.shape[1]), int(atlas.shape[2])
    if width % columns or height % rows:
        raise ValueError(f"cell {index + 1}'s atlas is {width} x {height} px: {columns} x {rows} cells do not "
                         "divide it.")
    w, h = width // columns, height // rows
    return torch.cat([atlas[:, (frame // columns) * h:(frame // columns + 1) * h,
                            (frame % columns) * w:(frame % columns + 1) * w, :] for frame in range(count)], dim=0)


def _opaque_box(frame: torch.Tensor) -> tuple[int, int, int, int] | None:
    """The box (x0, y0, x1, y1, end exclusive) of an HWC frame's opaque pixels; a frame without alpha is opaque."""
    if frame.shape[-1] != 4:
        return 0, 0, int(frame.shape[1]), int(frame.shape[0])
    opaque = (frame[..., 3] * 255).round() > OPAQUE_LEVEL
    rows, columns = torch.nonzero(opaque.any(dim=1)), torch.nonzero(opaque.any(dim=0))
    if not len(rows):
        return None
    return int(columns[0]), int(rows[0]), int(columns[-1]) + 1, int(rows[-1]) + 1


def _resized(frames: torch.Tensor, width: int, height: int) -> torch.Tensor:
    """FRAMES at WIDTH x HEIGHT: by nearest when each side grows by one whole factor, filtered otherwise."""
    source_height, source_width = int(frames.shape[1]), int(frames.shape[2])
    if (width, height) == (source_width, source_height):
        return frames
    if width % source_width == 0 and height % source_height == 0 and width // source_width == height // source_height:
        factor = width // source_width
        return frames.repeat_interleave(factor, dim=1).repeat_interleave(factor, dim=2)
    return resize_composite_image(frames, height, width)


def _fit_size(width: int, height: int, cell: tuple[int, int]) -> tuple[int, int]:
    scale = min(cell[0] / width, cell[1] / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _pictures(frames: torch.Tensor) -> list[Image.Image]:
    rgba = promote_to_rgba(frames)
    pixels = (rgba.clamp(0.0, 1.0) * 255.0).round().to(torch.uint8).cpu().numpy()
    return [Image.fromarray(np.ascontiguousarray(pixel), "RGBA") for pixel in pixels]


def _chip_picture(chip: torch.Tensor) -> Image.Image:
    return Image.fromarray((chip[..., :3].clamp(0.0, 1.0) * 255.0).round().to(torch.uint8).cpu().numpy(), "RGB")


def _check_settings(
    *,
    fps: Any,
    pad: str,
    length: str,
    placement: str,
    mp4: bool,
    columns: Any,
    cell_width: Any,
    cell_height: Any,
    gap_px: Any,
    stand_height: Any,
    frame_count: Any,
) -> None:
    """Refuse a setting the board cannot honour, by name."""
    if pad not in PADS:
        raise ValueError(f"pad must be one of {', '.join(PADS)}, not {pad!r}.")
    if length not in LENGTHS:
        raise ValueError(f"length must be one of {', '.join(LENGTHS)}, not {length!r}.")
    if placement not in PLACEMENTS:
        raise ValueError(f"placement must be one of {', '.join(PLACEMENTS)}, not {placement!r}.")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)):
        raise ValueError(f"fps must be a number, not {fps!r}.")
    fastest = MAX_MP4_FPS if mp4 else MAX_ANIMATION_FPS
    if not 1 <= fps <= fastest:
        raise ValueError(f"fps is 1 to {MAX_MP4_FPS} with an MP4, not {fps:g}." if mp4 else
                         f"fps is 1 to {MAX_ANIMATION_FPS} (no WebP or GIF frame plays faster; an MP4 plays up to "
                         f"{MAX_MP4_FPS}), not {fps:g}.")
    for name, value, low in (("columns", columns, 0), ("cell_width", cell_width, 0), ("cell_height", cell_height, 0),
                             ("gap_px", gap_px, 0), ("stand_height", stand_height, 8), ("frame_count", frame_count, 0)):
        if isinstance(value, bool) or not isinstance(value, int) or value < low:
            raise ValueError(f"{name} must be a whole number from {low}, not {value!r}.")
    if (cell_width == 0) != (cell_height == 0):
        raise ValueError("cell_width and cell_height are both 0 (the cell from the frames) or both set, not "
                         f"{cell_width} x {cell_height}.")
    if cell_width and not (MIN_CELL <= cell_width <= 4096 and MIN_CELL <= cell_height <= 4096):
        raise ValueError(f"cell_width and cell_height are {MIN_CELL} to 4096 px, not {cell_width} x {cell_height}.")


def _cells(batches: list[torch.Tensor], specs: list[str]) -> list[torch.Tensor]:
    """Each cell's frames as one batch, an atlas split into them."""
    cells: list[torch.Tensor] = []
    for index, (batch, spec) in enumerate(zip(batches, specs)):
        batch = validate_composite_image(batch, f"image[{index}]")
        cells.append(split_atlas(batch, spec, index) if spec else batch)
    return cells


def _board_length(lengths: list[int], length: str, frame_count: int) -> int:
    """The board's number of frames, from its cells' and the length asked."""
    board_frames = (max(lengths) if length == "longest" else math.lcm(*lengths) if length == "lcm" else frame_count)
    if length == "frames" and not 1 <= frame_count <= MAX_FRAMES:
        raise ValueError(f"frame_count is 1 to {MAX_FRAMES} when length is frames, not {frame_count}.")
    if board_frames > MAX_FRAMES:
        raise ValueError(f"length {length} is {board_frames} frames ({', '.join(map(str, lengths))} a cell), past "
                         f"{MAX_FRAMES}: give fewer frames.")
    return board_frames


def _stand(
    cells: list[torch.Tensor],
    scales: list[float | None],
    *,
    cell_width: int,
    cell_height: int,
    stand_height: int,
) -> tuple[list[torch.Tensor], tuple[int, int]]:
    """Each cell scaled so that its first frame's figure stands at stand_height, its factor written into
    ``scales``, and the cell that holds them all."""
    stood = []
    for index, frames in enumerate(cells):
        box = _opaque_box(frames[0])
        if box is None:
            raise ValueError(f"cell {index + 1}'s first frame has no opaque pixel to stand at stand_height.")
        factor = stand_height / (box[3] - box[1])
        size = (max(1, round(frames.shape[2] * factor)), max(1, round(frames.shape[1] * factor)))
        stood.append(_resized(frames, *size))
        scales[index] = factor
    widest = max(int(frames.shape[2]) for frames in stood)
    tallest = max(int(frames.shape[1]) for frames in stood)
    cell = (cell_width, cell_height) if cell_width else (max(MIN_CELL, widest), max(MIN_CELL, tallest))
    if widest > cell[0] or tallest > cell[1]:
        raise ValueError(f"stand_height {stand_height} stands a figure {widest} x {tallest} px, past the "
                         f"{cell[0]} x {cell[1]} cell: give a larger cell or none.")
    return stood, cell


def _fit(
    cells: list[torch.Tensor], *, cell_width: int, cell_height: int
) -> tuple[list[torch.Tensor], tuple[int, int]]:
    """Each cell's frames fitted into the cell, and the cell."""
    first = (int(cells[0].shape[2]), int(cells[0].shape[1]))
    cell = (cell_width, cell_height) if cell_width else tuple(
        max(MIN_CELL, round(side * AUTO_LONGEST / max(first))) for side in first)
    placed = [_resized(frames, *_fit_size(int(frames.shape[2]), int(frames.shape[1]), cell)) for frames in cells]
    return placed, cell


def _still_board(
    placed: list[torch.Tensor],
    chips: list[torch.Tensor | None],
    title_chip: torch.Tensor | None,
    *,
    colour: tuple[int, int, int],
    size: tuple[int, int],
    cell: tuple[int, int],
    column_count: int,
    gap_px: int,
    title_height: int,
    caption_height: int,
) -> tuple[Image.Image, list[list[int]], list[list[Image.Image]]]:
    """What stays through the whole board (ground, title, captions), each cell's box and each cell's frames
    as pictures."""
    width, height = size
    still = Image.new("RGB", (width, height), colour)
    if title_chip is not None:
        still.paste((0, 0, 0), (0, 0, width, title_height))
        chip = _chip_picture(title_chip)
        still.paste(chip, ((width - chip.width) // 2, (title_height - chip.height) // 2))
    boxes, pictures = [], []
    for index, frames in enumerate(placed):
        x = gap_px + (index % column_count) * (cell[0] + gap_px)
        y = title_height + gap_px + (index // column_count) * (cell[1] + caption_height + gap_px)
        boxes.append([x, y, x + cell[0], y + cell[1]])
        if chips[index] is not None:
            chip = _chip_picture(chips[index])
            still.paste(chip, (x + (cell[0] - chip.width) // 2, y + cell[1] + (caption_height - chip.height) // 2))
        pictures.append(_pictures(frames))
    return still, boxes, pictures


def _play(
    still: Image.Image,
    boxes: list[list[int]],
    pictures: list[list[Image.Image]],
    *,
    board_frames: int,
    cell: tuple[int, int],
    pad: str,
    placement: str,
) -> list[Image.Image]:
    """The board's frames: each cell's picture of that step laid on the still board."""
    board = []
    for step in range(board_frames):
        frame = still.copy()
        for box, frames in zip(boxes, pictures):
            picture = frames[step % len(frames) if pad == "loop" else min(step, len(frames) - 1)]
            down = cell[1] - picture.height if placement == "stand" else (cell[1] - picture.height) // 2
            frame.paste(picture, (box[0] + (cell[0] - picture.width) // 2, box[1] + down), picture)
        board.append(frame)
    return board


def _cell_items(
    cells: list[torch.Tensor],
    boxes: list[list[int]],
    scales: list[float | None],
    *,
    names: list[str],
    specs: list[str],
    board_frames: int,
    pad: str,
) -> list[dict]:
    """The receipt's word on each cell."""
    items = []
    for index, (frames, box, scale) in enumerate(zip(cells, boxes, scales)):
        frame_total = int(frames.shape[0])
        item = {"index": index, "caption": names[index], "frames": frame_total,
                "size": [int(frames.shape[2]), int(frames.shape[1])], "box": box,
                "plays": "loops" if pad == "loop" else "holds", "loops": round(board_frames / frame_total, 4),
                "wholeLoops": board_frames % frame_total == 0}
        if specs[index]:
            item["atlas"] = specs[index]
        if scale is not None:
            item["scale"] = round(scale, 5)
        items.append(item)
    return items


def compose_animated_grid(
    image: Any,
    *,
    atlases: str = "",
    captions: str = "",
    title: str = "",
    fps: float = 12.0,
    pad: str = "loop",
    length: str = "longest",
    frame_count: int = 0,
    columns: int = 0,
    cell_width: int = 0,
    cell_height: int = 0,
    gap_px: int = 4,
    background: str = "#000000",
    placement: str = "fit",
    stand_height: int = 256,
    mp4: bool = False,
) -> tuple[list[Image.Image], dict]:
    """The board's frames (8-bit RGB) and its receipt: its layout, each cell's box, frames and how it plays."""
    batches = normalize_input_image_batches(image)
    if not batches:
        raise ValueError("image must hold at least one cell.")
    count = len(batches)
    _check_settings(
        fps=fps, pad=pad, length=length, placement=placement, mp4=mp4, columns=columns, cell_width=cell_width,
        cell_height=cell_height, gap_px=gap_px, stand_height=stand_height, frame_count=frame_count,
    )
    colour = parse_background(background)
    names = parse_captions(captions, count) or [""] * count
    if len(names) != count:
        raise ValueError(f"captions hold {len(names)} lines for {count} cells: give one line per cell.")
    specs = _lines(atlases, count, "atlases")
    title = str(title).replace("\r", " ").replace("\n", " ").strip()[:_MAX_TITLE_LENGTH]

    cells = _cells(batches, specs)
    lengths = [int(frames.shape[0]) for frames in cells]
    board_frames = _board_length(lengths, length, frame_count)

    scales: list[float | None] = [None] * count
    if placement == "stand":
        placed, cell = _stand(cells, scales, cell_width=cell_width, cell_height=cell_height,
                              stand_height=stand_height)
    else:
        placed, cell = _fit(cells, cell_width=cell_width, cell_height=cell_height)

    column_count = min(columns or min(count, 4), count)
    row_count = math.ceil(count / column_count)
    chips = [render_label_chip(name, max_width=max(1, cell[0] - _CAPTION_MARGIN * 2), max_height=cell[1], channels=3)
             if name else None for name in names]
    tallest_chip = max((int(chip.shape[0]) for chip in chips if chip is not None), default=0)
    caption_height = tallest_chip + _CAPTION_MARGIN * 2 if tallest_chip else 0
    width = column_count * cell[0] + (column_count + 1) * gap_px
    title_chip = (render_label_chip(title, max_width=max(1, width - 32), max_height=max(64, cell[1]), channels=3,
                                    max_length=_MAX_TITLE_LENGTH, wrap=True) if title else None)
    title_height = int(title_chip.shape[0]) + 24 if title_chip is not None else 0
    height = title_height + row_count * (cell[1] + caption_height) + (row_count + 1) * gap_px
    if board_frames * width * height > MAX_BOARD_PIXELS:
        raise ValueError(f"the board is {board_frames} frames of {width} x {height} px, past "
                         f"{MAX_BOARD_PIXELS // 1_000_000} million pixels held at once: give fewer frames or a "
                         "smaller cell.")

    still, boxes, pictures = _still_board(
        placed, chips, title_chip, colour=colour, size=(width, height), cell=cell, column_count=column_count,
        gap_px=gap_px, title_height=title_height, caption_height=caption_height,
    )

    board = _play(still, boxes, pictures, board_frames=board_frames, cell=cell, pad=pad, placement=placement)

    frame_ms = round(1000 / fps)
    items = _cell_items(cells, boxes, scales, names=names, specs=specs, board_frames=board_frames, pad=pad)
    receipt = {"schema": ANIMATED_GRID_RECEIPT_SCHEMA, "title": title, "frames": board_frames, "fps": fps,
               "frameMs": frame_ms, "durationMs": frame_ms * board_frames, "pad": pad,
               "length": frame_count if length == "frames" else length, "placement": placement,
               "columns": column_count, "rows": row_count, "cell": list(cell), "size": [width, height],
               "gapPx": gap_px, "background": "#%02x%02x%02x" % colour, "cells": items}
    if placement == "stand":
        receipt["standHeight"] = stand_height
    return board, receipt


def encode_webp(board: list[Image.Image], path: Path, frame_ms: int, quality: int) -> None:
    board[0].save(path, format="WEBP", save_all=True, append_images=board[1:], duration=frame_ms, loop=0,
                  quality=quality)


def encode_gif(board: list[Image.Image], path: Path, frame_ms: int) -> None:
    board[0].save(path, format="GIF", save_all=True, append_images=board[1:], duration=frame_ms, loop=0)


def encode_mp4(board: list[Image.Image], path: Path, fps: float) -> None:
    """The board as H.264 (yuv420p, crf 18) at FPS, each side cut to an even count as yuv420p wants."""
    import av  # noqa: PLC0415 - only an MP4 needs PyAV

    width, height = (side // 2 * 2 for side in board[0].size)
    if not width or not height:
        raise ValueError(f"an MP4 needs a board of 2 x 2 px or more, not {board[0].width} x {board[0].height}.")
    with av.open(str(path), "w") as clip:
        stream = clip.add_stream("libx264", rate=Fraction(fps).limit_denominator(1000))
        stream.width, stream.height, stream.pix_fmt = width, height, "yuv420p"
        stream.options = {"crf": "18"}
        for frame in board:
            for packet in stream.encode(av.VideoFrame.from_image(frame.crop((0, 0, width, height)))):
                clip.mux(packet)
        for packet in stream.encode():
            clip.mux(packet)


def _scalar(kwargs: dict, name: str, default: Any) -> Any:
    value = kwargs.get(name, default)
    if isinstance(value, list) and len(value) > 1:
        raise ValueError(f"{name} takes one value for the whole board; got {len(value)}.")
    value = normalize_list_to_value(value)
    return default if value is None else value


def _save(board: list[Image.Image], receipt: dict, *, prefix: str, formats: dict[str, bool],
          quality: int) -> tuple[list[str], dict]:
    output_root = get_comfy_dir("output")
    names, files = [], {}
    for extension, wanted in formats.items():
        if not wanted:
            continue
        output_file, subfolder, filename = resolve_filepath(filename_prefix=prefix, base_output_path=output_root,
                                                            add_timestamp=False, extension=extension,
                                                            add_counter=True)
        path = Path(output_file)
        temporary = path.with_name(f".{path.stem}.tmp.{extension}")
        try:
            if extension == "webp":
                encode_webp(board, temporary, receipt["frameMs"], quality)
            elif extension == "gif":
                encode_gif(board, temporary, receipt["frameMs"])
            else:
                encode_mp4(board, temporary, receipt["fps"])
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()
        name = (f"{subfolder}/{filename}" if subfolder else filename).replace("\\", "/")
        names.append(name)
        files[extension] = {"file": name, "subfolder": subfolder.replace("\\", "/"), "filename": filename,
                            "bytes": path.stat().st_size}
    return names, files


# region LF_AnimatedGrid
class LF_AnimatedGrid(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_AnimatedGrid", "Animated grid", CATEGORY,
            inputs=[
                io.Image.Input(
                    "image",
                    tooltip="The cells, one list item each: a batch of frames, or one atlas its atlases line "
                            "splits into frames.",
                ),
                io.Float.Input(
                    "fps", default=12.0, min=1.0, max=float(MAX_MP4_FPS), step=1.0,
                    tooltip=f"The board's frames a second: up to {MAX_ANIMATION_FPS} for WebP and GIF, "
                            f"{MAX_MP4_FPS} with an MP4.",
                ),
                io.Combo.Input("pad", options=PADS, default="loop",
                               tooltip="A cell shorter than the board loops on its own, or holds its last frame."),
                io.Combo.Input(
                    "length", options=LENGTHS, default="longest",
                    tooltip="The board's frames: the longest cell's, the cells' least common multiple (every "
                            "loop whole), or frame_count.",
                ),
                io.Int.Input("frame_count", default=0, min=0, max=MAX_FRAMES,
                             tooltip="The board's frames when length is frames."),
                io.Int.Input("columns", default=0, min=0, max=64, tooltip="Cells a row; 0 for up to four."),
                io.Int.Input(
                    "cell_width", default=0, min=0, max=4096,
                    tooltip="Each cell's width; 0 (with cell_height 0) takes the first frame's shape, 512 px on "
                            "its longer side, or with stand the widest stood figure.",
                ),
                io.Int.Input("cell_height", default=0, min=0, max=4096,
                             tooltip="Each cell's height; 0 (with cell_width 0) from the frames."),
                io.Int.Input("gap_px", default=4, min=0, max=256,
                             tooltip="Spacing between and around the cells, in pixels."),
                io.String.Input(
                    "background", default="#000000",
                    tooltip="The board's ground under transparent pixels and between cells: #rrggbb or r,g,b.",
                ),
                io.Combo.Input(
                    "placement", options=PLACEMENTS, default="fit",
                    tooltip="fit scales each frame into its cell, centred; stand scales each cell by the one "
                            "factor that stands its first frame's opaque height at stand_height, on the cell's "
                            "floor.",
                ),
                io.Int.Input("stand_height", default=256, min=8, max=4096,
                             tooltip="The height in pixels each cell's first-frame figure stands at, with stand."),
                io.Boolean.Input("save_webp", default=True,
                                 tooltip="Save the board as an animated WebP, every shade of its cells kept."),
                io.Int.Input("webp_quality", default=90, min=1, max=100, tooltip="The WebP's quality."),
                io.Boolean.Input("save_gif", default=False,
                                 tooltip="Save a GIF too: 256 colours a frame, for a viewer that plays no WebP."),
                io.Boolean.Input("save_mp4", default=False,
                                 tooltip=f"Save an H.264 MP4 too, at the board's rate up to {MAX_MP4_FPS} a second."),
                io.String.Input(
                    "filename_prefix", default="LF_Nodes/AnimatedGrid",
                    tooltip="Output-relative path and filename prefix; a counter and each format's extension "
                            "are added.",
                ),
                io.String.Input(
                    "atlases", optional=True, default="", multiline=True,
                    tooltip="One line per cell: COLUMNSxROWS (or 6x4:22 for its first 22 frames) splits that "
                            "cell's image row-major; a blank line keeps the cell's frames as given.",
                ),
                io.String.Input("captions", optional=True, default="", multiline=True,
                                tooltip="One caption per cell, in a strip under it; blank lines leave a cell bare."),
                io.String.Input("title", optional=True, default="", tooltip="Optional title above the board."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="The board's first frame."),
                JSON.Output(
                    display_name="receipt",
                    tooltip="lf.animated_grid.receipt.v1: the layout, each cell's box and frames, how it plays, and "
                            "the saved files.",
                ),
                io.String.Output(display_name="file_names", tooltip="Ordered output-relative names of the saved files.",
                                 is_output_list=True),
            ],
            description=("Play several frame batches or atlases side by side, each a captioned cell, in step, and save "
                         "the board as an animated WebP, a GIF or an MP4."),
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image, **settings: Any) -> io.NodeOutput:
        formats = {"webp": bool(_scalar(settings, "save_webp", True)),
                   "gif": bool(_scalar(settings, "save_gif", False)),
                   "mp4": bool(_scalar(settings, "save_mp4", False))}
        if not any(formats.values()):
            raise ValueError("save_webp, save_gif and save_mp4 are all off: the board would be saved nowhere.")
        quality = _scalar(settings, "webp_quality", 90)
        if isinstance(quality, bool) or not isinstance(quality, int) or not 1 <= quality <= 100:
            raise ValueError(f"webp_quality is 1 to 100, not {quality!r}.")
        prefix = str(_scalar(settings, "filename_prefix", "LF_Nodes/AnimatedGrid")).strip()
        if not prefix:
            raise ValueError("filename_prefix is required.")
        board, receipt = compose_animated_grid(
            image,
            atlases=_scalar(settings, "atlases", ""),
            captions=_scalar(settings, "captions", ""),
            title=_scalar(settings, "title", ""),
            fps=_scalar(settings, "fps", 12.0),
            pad=_scalar(settings, "pad", "loop"),
            length=_scalar(settings, "length", "longest"),
            frame_count=_scalar(settings, "frame_count", 0),
            columns=_scalar(settings, "columns", 0),
            cell_width=_scalar(settings, "cell_width", 0),
            cell_height=_scalar(settings, "cell_height", 0),
            gap_px=_scalar(settings, "gap_px", 4),
            background=_scalar(settings, "background", "#000000"),
            placement=_scalar(settings, "placement", "fit"),
            stand_height=_scalar(settings, "stand_height", 256),
            mp4=formats["mp4"],
        )
        file_names, files = _save(board, receipt, prefix=prefix, formats=formats, quality=quality)
        receipt["files"] = files
        first = torch.from_numpy(np.asarray(board[0], dtype=np.float32) / 255.0).unsqueeze(0)
        shown = files.get("webp") or files.get("gif")
        cell = (create_masonry_node(shown["filename"], get_resource_url(shown["subfolder"], shown["filename"],
                                                                        "output", cache_bust=False), 0)
                if shown else create_cached_masonry_node(first, index=0, label="Animated grid, first frame"))
        payload = {"dataset": {"nodes": [cell]}, "file_names": file_names, "receipt": receipt}
        return io.NodeOutput(first, receipt, file_names, ui=show(cls, payload))


# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_AnimatedGrid": LF_AnimatedGrid,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_AnimatedGrid": "Animated grid",
}
# endregion
