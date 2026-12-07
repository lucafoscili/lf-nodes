from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

import torch

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import safe_send_sync
from ...utils.helpers.logic import (
    normalize_input_image,
    normalize_list_to_value,
    normalize_output_image,
)
from ...utils.helpers.torch.image_composite import (
    MAX_COMPOSITE_PIXELS,
    RESIZE_FILTERS,
    promote_to_rgba,
    render_label_chip,
    resize_composite_image,
    validate_composite_image,
    validate_composite_integer,
)
from ...utils.helpers.ui import cache_generated_preview


GRID_RECEIPT_SCHEMA = "lf.image_grid.receipt.v1"
GRID_BACKGROUNDS = ["black", "white", "transparent"]
# Where a caption goes: burnt over its picture's upper-left corner, or in a strip under its cell, the picture whole.
CAPTION_POSITIONS = ["overlay", "below"]
# Where a row's label goes: beside its row in a column of its own, or in a band over it as wide as the matrix, wrapped
# (a review sheet's row label is a sentence a side column clipped).
ROW_HEADER_POSITIONS = ["side", "above"]
RESIZE_FILTER_NAMES = list(RESIZE_FILTERS)
_RESIZE_RECEIPTS = {"bicubic": "bicubic_antialiased", "nearest": "nearest"}
_CAPTION_STRIP_MARGIN = 4
_ROW_BAND_MARGIN = 4
_MAX_TITLE_LENGTH = 128
_MAX_HEADER_LENGTH = 64
_MAX_CAPTION_LENGTH = 256
_MAX_FOOTER_LENGTH = 1024
# Retain the module-local guard seam used by focused allocation-safety tests.
_MAX_OUTPUT_PIXELS = MAX_COMPOSITE_PIXELS


def _normalize_text(value: Any, *, maximum: int) -> str:
    return str(value).replace("\r", " ").replace("\n", " ").strip()[:maximum]


def _json_copy(value: Any, field: str) -> Any:
    try:
        return json.loads(
            json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        )
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must contain valid JSON values.") from error


def _unwrap_dataset(value: Any) -> Any:
    if isinstance(value, list) and len(value) == 1:
        return value[0]
    return value


def _automatic_dataset(image_count: int) -> dict:
    return {
        "columns": [
            {"id": f"image_{index + 1}", "title": str(index + 1)}
            for index in range(image_count)
        ],
        "nodes": [{"id": "row_1", "value": ""}],
    }


def _parse_matrix_dataset(value: Any, image_count: int) -> dict:
    """Validate a flat LfDataDataset whose columns/nodes define the image matrix."""
    value = _unwrap_dataset(value)
    if value is None or value == "" or value == {}:
        return _automatic_dataset(image_count)
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as error:
            raise ValueError("dataset must be valid JSON.") from error
    if not isinstance(value, dict):
        raise ValueError("dataset must be an LfDataDataset object.")

    matrix = _json_copy(value, "dataset")
    columns = matrix.get("columns")
    nodes = matrix.get("nodes")
    if not isinstance(columns, list) or not columns:
        raise ValueError("dataset.columns must be a non-empty array.")
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("dataset.nodes must be a non-empty array.")

    column_ids: list[str] = []
    for index, column in enumerate(columns):
        if not isinstance(column, dict):
            raise ValueError(f"dataset.columns[{index}] must be an object.")
        column_id = column.get("id")
        title = column.get("title")
        if not isinstance(column_id, str) or not column_id.strip():
            raise ValueError(f"dataset.columns[{index}].id must be a non-empty string.")
        if column_id in column_ids:
            raise ValueError(f"dataset column id '{column_id}' is duplicated.")
        if not isinstance(title, str):
            raise ValueError(f"dataset.columns[{index}].title must be a string.")
        column_ids.append(column_id)

    node_ids: set[str] = set()
    for row, node in enumerate(nodes):
        if not isinstance(node, dict):
            raise ValueError(f"dataset.nodes[{row}] must be an object.")
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            raise ValueError(f"dataset.nodes[{row}].id must be a non-empty string.")
        if node_id in node_ids:
            raise ValueError(f"dataset node id '{node_id}' is duplicated.")
        node_ids.add(node_id)
        if node.get("children"):
            raise ValueError("dataset.nodes must be flat; child nodes cannot form a matrix row.")
        value_field = node.get("value", node_id)
        if not isinstance(value_field, (str, int, float)):
            raise ValueError(
                f"dataset.nodes[{row}].value must be a string or number."
            )
        cells = node.get("cells", {})
        if not isinstance(cells, dict):
            raise ValueError(f"dataset.nodes[{row}].cells must be an object.")
        unknown_cells = sorted(set(cells) - set(column_ids))
        if unknown_cells:
            raise ValueError(
                f"dataset.nodes[{row}].cells contains unknown column(s): "
                + ", ".join(unknown_cells)
            )
        for column_id, cell in cells.items():
            if not isinstance(cell, dict):
                raise ValueError(
                    f"dataset.nodes[{row}].cells.{column_id} must be an object."
                )
            html_props = cell.get("htmlProps")
            if html_props is not None and not isinstance(html_props, dict):
                raise ValueError(
                    f"dataset.nodes[{row}].cells.{column_id}.htmlProps must be an object."
                )
        if "cells" in node:
            node["cells"] = cells

    expected_images = len(columns) * len(nodes)
    if image_count != expected_images:
        raise ValueError(
            f"dataset defines a {len(nodes)}x{len(columns)} matrix and therefore "
            f"requires exactly {expected_images} images; received {image_count}."
        )
    return matrix


def _fit_dimensions(
    source_width: int,
    source_height: int,
    cell_width: int,
    cell_height: int,
) -> tuple[int, int]:
    if source_width * cell_height >= source_height * cell_width:
        target_width = cell_width
        target_height = max(
            1,
            (source_height * cell_width + source_width // 2) // source_width,
        )
    else:
        target_height = cell_height
        target_width = max(
            1,
            (source_width * cell_height + source_height // 2) // source_height,
        )
    return target_width, target_height


def _background_canvas(
    *,
    height: int,
    width: int,
    channels: int,
    background: str,
    device: torch.device,
) -> torch.Tensor:
    canvas = torch.zeros((1, height, width, channels), device=device)
    if background == "white":
        canvas[..., :3] = 1.0
    if channels == 4 and background != "transparent":
        canvas[..., 3] = 1.0
    return canvas


def _paint_opaque_black(
    canvas: torch.Tensor,
    *,
    x: int,
    y: int,
    width: int,
    height: int,
) -> None:
    canvas[:, y : y + height, x : x + width, :3] = 0.0
    if canvas.shape[-1] == 4:
        canvas[:, y : y + height, x : x + width, 3] = 1.0


def parse_captions(text: Any, image_count: int) -> list[str] | None:
    """One caption per line, in image order; blank lines leave a cell bare. Empty text gives no captions."""
    if not isinstance(text, str):
        raise ValueError("captions must be a string.")
    if not text.strip():
        return None
    lines = [_normalize_text(line, maximum=_MAX_CAPTION_LENGTH) for line in text.replace("\r\n", "\n").split("\n")]
    while len(lines) > image_count and not lines[-1]:
        lines.pop()
    return lines


def compose_image_grid(
    image: Any,
    *,
    dataset: Any = None,
    title: str = "",
    cell_width: int = 512,
    cell_height: int = 512,
    gap_px: int = 8,
    background: str = "black",
    show_headers: bool = True,
    captions: list[str] | None = None,
    caption_position: str = "overlay",
    footer: str = "",
    row_header_position: str = "side",
    resize_filter: str = "bicubic",
) -> tuple[torch.Tensor, dict, dict]:
    """Render an ordered image list using an LfDataDataset as its matrix schema.

    ``captions`` holds one line per image (blank for none): ``caption_position`` "overlay" burns each into its
    picture's upper-left corner; "below" sets it in a strip under its cell, wrapped to the cell's width, every row as
    tall as its strip, so no caption covers a picture. Column headers wrap to their cell's width.
    ``row_header_position`` "above" sets each row's label in a band over its row, wrapped to the matrix's width,
    every band as tall as the tallest. ``footer`` is wrapped under the grid. ``resize_filter`` "nearest" keeps each
    source texel whole (a texel map scaled up for inspection).
    """
    images = normalize_input_image(image)
    if not images:
        raise ValueError("image must contain at least one image.")
    if captions is not None and len(captions) != len(images):
        raise ValueError(
            f"captions hold {len(captions)} lines for {len(images)} images: give one line per image."
        )

    cell_width = validate_composite_integer(cell_width, "cell_width", minimum=32)
    cell_height = validate_composite_integer(cell_height, "cell_height", minimum=32)
    gap_px = validate_composite_integer(gap_px, "gap_px", minimum=0)
    if cell_width > 4096 or cell_height > 4096:
        raise ValueError("cell_width and cell_height must be less than or equal to 4096.")
    if gap_px > 1024:
        raise ValueError("gap_px must be less than or equal to 1024.")
    if background not in GRID_BACKGROUNDS:
        raise ValueError(
            "background must be one of: " + ", ".join(GRID_BACKGROUNDS) + "."
        )
    if caption_position not in CAPTION_POSITIONS:
        raise ValueError(
            "caption_position must be one of: " + ", ".join(CAPTION_POSITIONS) + "."
        )
    if row_header_position not in ROW_HEADER_POSITIONS:
        raise ValueError(
            "row_header_position must be one of: " + ", ".join(ROW_HEADER_POSITIONS) + "."
        )
    if resize_filter not in RESIZE_FILTER_NAMES:
        raise ValueError(
            "resize_filter must be one of: " + ", ".join(RESIZE_FILTER_NAMES) + "."
        )
    if not isinstance(show_headers, bool):
        raise ValueError("show_headers must be a boolean.")
    if not isinstance(title, str):
        raise ValueError("title must be a string.")
    if not isinstance(footer, str):
        raise ValueError("footer must be a string.")
    title = _normalize_text(title, maximum=_MAX_TITLE_LENGTH)
    footer = _normalize_text(footer, maximum=_MAX_FOOTER_LENGTH)

    validated: list[torch.Tensor] = []
    device: torch.device | None = None
    for index, candidate in enumerate(images):
        normalized = validate_composite_image(candidate, f"image[{index}]")
        if normalized.shape[0] != 1:
            raise ValueError(f"image[{index}] must contain exactly one image.")
        if device is None:
            device = normalized.device
        validated.append(normalized.to(device=device))
    assert device is not None

    matrix = _parse_matrix_dataset(dataset, len(validated))
    columns = matrix["columns"]
    nodes = matrix["nodes"]
    column_count = len(columns)
    row_count = len(nodes)
    output_channels = (
        4
        if background == "transparent"
        or any(candidate.shape[-1] == 4 for candidate in validated)
        else 3
    )

    matrix_width = column_count * cell_width + (column_count - 1) * gap_px
    banded = row_header_position == "above"
    row_label_length = _MAX_CAPTION_LENGTH if banded else _MAX_HEADER_LENGTH
    column_chips: list[torch.Tensor | None] = []
    row_chips: list[torch.Tensor | None] = []
    column_header_height = 0
    row_header_width = 0
    row_band_height = 0
    if show_headers:
        column_chips = [
            render_label_chip(
                _normalize_text(
                    column["title"] or column["id"],
                    maximum=_MAX_HEADER_LENGTH,
                ),
                max_width=max(1, cell_width - 16),
                max_height=cell_height,
                channels=output_channels,
                wrap=True,
            )
            for column in columns
        ]
        row_chips = [
            render_label_chip(
                _normalize_text(
                    node.get("value") or node["id"],
                    maximum=row_label_length,
                ),
                max_width=max(1, matrix_width - _ROW_BAND_MARGIN * 2) if banded else cell_width,
                max_height=cell_height,
                channels=output_channels,
                max_length=row_label_length,
                wrap=banded,
            )
            for node in nodes
        ]
        column_header_height = max(
            (int(chip.shape[0]) for chip in column_chips if chip is not None),
            default=16,
        ) + 16
        if banded:
            row_band_height = max(
                (int(chip.shape[0]) for chip in row_chips if chip is not None),
                default=0,
            )
            row_band_height = row_band_height + _ROW_BAND_MARGIN * 2 if row_band_height else 0
        else:
            row_header_width = max(
                (int(chip.shape[1]) for chip in row_chips if chip is not None),
                default=16,
            ) + 16

    caption_chips: list[torch.Tensor | None] = []
    caption_height = 0
    if caption_position == "below" and captions is not None:
        caption_chips = [
            render_label_chip(
                caption,
                max_width=max(1, cell_width - _CAPTION_STRIP_MARGIN * 2),
                max_height=cell_height,
                channels=output_channels,
                max_length=_MAX_CAPTION_LENGTH,
                wrap=True,
            )
            if caption
            else None
            for caption in captions
        ]
        tallest = max(
            (int(chip.shape[0]) for chip in caption_chips if chip is not None),
            default=0,
        )
        caption_height = tallest + _CAPTION_STRIP_MARGIN * 2 if tallest else 0
    row_pitch = row_band_height + cell_height + caption_height

    matrix_height = row_count * row_pitch + (row_count - 1) * gap_px
    row_header_gap = gap_px if row_header_width else 0
    column_header_gap = gap_px if column_header_height else 0
    body_width = row_header_width + row_header_gap + matrix_width
    body_height = column_header_height + column_header_gap + matrix_height

    title_chip = None
    title_height = 0
    if title:
        title_chip = render_label_chip(
            title,
            max_width=max(1, body_width - 32),
            max_height=max(64, cell_height),
            channels=output_channels,
            max_length=_MAX_TITLE_LENGTH,
            wrap=True,
        )
        if title_chip is not None:
            title_height = int(title_chip.shape[0]) + 24
    title_gap = gap_px if title_height else 0
    footer_chip = None
    footer_height = 0
    if footer:
        footer_chip = render_label_chip(
            footer,
            max_width=max(1, body_width - 32),
            max_height=max(64, cell_height),
            channels=output_channels,
            max_length=_MAX_FOOTER_LENGTH,
            wrap=True,
        )
        if footer_chip is not None:
            footer_height = int(footer_chip.shape[0]) + 16
    footer_gap = gap_px if footer_height else 0
    grid_height = title_height + title_gap + body_height + footer_gap + footer_height
    grid_width = body_width
    if grid_width * grid_height > _MAX_OUTPUT_PIXELS:
        raise ValueError(
            "LF_ImageGrid output exceeds the 64-megapixel safety limit; reduce "
            "the matrix or cell dimensions."
        )

    grid = _background_canvas(
        height=grid_height,
        width=grid_width,
        channels=output_channels,
        background=background,
        device=device,
    )
    def paste(chip: torch.Tensor | None, x: int, y: int) -> None:
        if chip is not None:
            grid[:, y : y + chip.shape[0], x : x + chip.shape[1], :] = chip.to(
                device=device, dtype=grid.dtype
            ).unsqueeze(0)

    if title_height:
        _paint_opaque_black(
            grid,
            x=0,
            y=0,
            width=grid_width,
            height=title_height,
        )
        assert title_chip is not None
        paste(
            title_chip,
            (grid_width - int(title_chip.shape[1])) // 2,
            (title_height - int(title_chip.shape[0])) // 2,
        )

    header_y = title_height + title_gap
    matrix_x = row_header_width + row_header_gap
    matrix_y = header_y + column_header_height + column_header_gap
    if column_header_height:
        for column, chip in enumerate(column_chips):
            x = matrix_x + column * (cell_width + gap_px)
            _paint_opaque_black(
                grid,
                x=x,
                y=header_y,
                width=cell_width,
                height=column_header_height,
            )
            if chip is not None:
                paste(
                    chip,
                    x + (cell_width - int(chip.shape[1])) // 2,
                    header_y + (column_header_height - int(chip.shape[0])) // 2,
                )

    if row_header_width or row_band_height:
        for row, chip in enumerate(row_chips):
            y = matrix_y + row * (row_pitch + gap_px)
            if row_band_height:
                _paint_opaque_black(
                    grid,
                    x=matrix_x,
                    y=y,
                    width=matrix_width,
                    height=row_band_height,
                )
                if chip is not None:
                    paste(
                        chip,
                        matrix_x + _ROW_BAND_MARGIN,
                        y + (row_band_height - int(chip.shape[0])) // 2,
                    )
                continue
            _paint_opaque_black(
                grid,
                x=0,
                y=y,
                width=row_header_width,
                height=row_pitch,
            )
            if chip is not None:
                paste(
                    chip,
                    (row_header_width - int(chip.shape[1])) // 2,
                    y + (row_pitch - int(chip.shape[0])) // 2,
                )

    receipt_items: list[dict] = []
    for index, source in enumerate(validated):
        row = index // column_count
        column = index % column_count
        cell_x = matrix_x + column * (cell_width + gap_px)
        cell_y = matrix_y + row * (row_pitch + gap_px) + row_band_height
        source_height = int(source.shape[1])
        source_width = int(source.shape[2])
        source_channels = int(source.shape[3])
        target_width, target_height = _fit_dimensions(
            source_width,
            source_height,
            cell_width,
            cell_height,
        )
        if output_channels == 4:
            source = promote_to_rgba(source)
        resized = resize_composite_image(
            source, target_height, target_width, resize_filter=resize_filter
        )
        image_x = cell_x + (cell_width - target_width) // 2
        image_y = cell_y + (cell_height - target_height) // 2
        grid[
            :,
            image_y : image_y + target_height,
            image_x : image_x + target_width,
            :,
        ] = resized
        caption = captions[index] if captions is not None else ""
        if caption_chips:
            chip = caption_chips[index]
            if chip is not None:
                paste(
                    chip,
                    cell_x + (cell_width - int(chip.shape[1])) // 2,
                    cell_y + cell_height + (caption_height - int(chip.shape[0])) // 2,
                )
        elif caption:
            margin = max(1, min(8, target_height // 40))
            chip = render_label_chip(
                caption,
                max_width=max(1, target_width - margin * 2),
                max_height=max(1, target_height - margin * 2),
                channels=output_channels,
            )
            paste(chip, image_x + margin, image_y + margin)

        receipt_items.append(
            {
                "index": index,
                "row": row,
                "column": column,
                "nodeId": nodes[row]["id"],
                "columnId": columns[column]["id"],
                "caption": caption,
                "source": {
                    "width": source_width,
                    "height": source_height,
                    "channels": source_channels,
                },
                "placement": {
                    "x": image_x,
                    "y": image_y,
                    "width": target_width,
                    "height": target_height,
                },
            }
        )

    if footer_height:
        footer_y = grid_height - footer_height
        _paint_opaque_black(
            grid,
            x=0,
            y=footer_y,
            width=grid_width,
            height=footer_height,
        )
        assert footer_chip is not None
        paste(footer_chip, 16, footer_y + (footer_height - int(footer_chip.shape[0])) // 2)

    receipt = {
        "schema": GRID_RECEIPT_SCHEMA,
        "title": title,
        "footer": footer,
        "imageCount": len(validated),
        "layout": {
            "columns": column_count,
            "rows": row_count,
            "cellWidth": cell_width,
            "cellHeight": cell_height,
            "columnHeaderHeight": column_header_height,
            "rowHeaderPosition": row_header_position,
            "rowHeaderWidth": row_header_width,
            "rowBandHeight": row_band_height,
            "titleHeight": title_height,
            "footerHeight": footer_height,
            "captionPosition": caption_position,
            "captionHeight": caption_height,
            "gapPx": gap_px,
            "background": background,
            "showHeaders": show_headers,
            "fit": "contain",
            "resizeFilter": _RESIZE_RECEIPTS[resize_filter],
            "alphaResize": "premultiplied" if resize_filter == "bicubic" else "nearest",
        },
        "output": {
            "width": grid_width,
            "height": grid_height,
            "channels": output_channels,
        },
        "items": receipt_items,
    }
    return grid, matrix, receipt


def _populate_image_cells(
    matrix: dict,
    images: list[torch.Tensor],
    *,
    resolve_image,
) -> dict:
    populated = deepcopy(matrix)
    columns = populated["columns"]
    for index, image in enumerate(images):
        row = index // len(columns)
        column = index % len(columns)
        node = populated["nodes"][row]
        column_id = columns[column]["id"]
        url, filename = resolve_image(image, row, column)
        existing = node.setdefault("cells", {}).get(column_id, {})
        html_props = dict(existing.get("htmlProps") or {})
        html_props.setdefault("id", f"{node['id']}:{column_id}")
        html_props.setdefault(
            "title",
            f"{node.get('value') or node['id']} · {columns[column]['title'] or column_id}",
        )
        node["cells"][column_id] = {
            **existing,
            "shape": "image",
            "value": url,
            "lfValue": url,
            "htmlProps": html_props,
        }
    for node in populated["nodes"]:
        populated_cells = node["cells"]
        node["cells"] = {
            column["id"]: populated_cells[column["id"]] for column in columns
        }
    return populated


# region LF_ImageGrid
class LF_ImageGrid:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (
                    Input.IMAGE,
                    {
                        "tooltip": "Images in row-major order. The LfDataDataset columns define matrix columns and nodes define rows."
                    },
                ),
                "cell_width": (
                    Input.INTEGER,
                    {
                        "default": 512,
                        "min": 32,
                        "max": 4096,
                        "step": 8,
                        "tooltip": "Width of every comparison cell. Images are fitted without cropping or stretching.",
                    },
                ),
                "cell_height": (
                    Input.INTEGER,
                    {
                        "default": 512,
                        "min": 32,
                        "max": 4096,
                        "step": 8,
                        "tooltip": "Height of every comparison cell. Images are centered and letterboxed when needed.",
                    },
                ),
                "gap_px": (
                    Input.INTEGER,
                    {
                        "default": 8,
                        "min": 0,
                        "max": 1024,
                        "step": 1,
                        "tooltip": "Spacing between matrix cells and headers, in pixels.",
                    },
                ),
                "background": (
                    GRID_BACKGROUNDS,
                    {
                        "default": "black",
                        "tooltip": "Letterbox and gap background. Transparent produces RGBA output.",
                    },
                ),
                "show_headers": (
                    Input.BOOLEAN,
                    {
                        "default": True,
                        "tooltip": "Render column titles above the matrix and node values beside each row.",
                    },
                ),
                "title": (
                    Input.STRING,
                    {
                        "default": "",
                        "tooltip": "Optional title rendered above the complete comparison matrix.",
                    },
                ),
            },
            "optional": {
                "dataset": (
                    Input.JSON,
                    {
                        "tooltip": "LfDataDataset from LF_WriteJSON. Columns are the horizontal axis, nodes are rows, and the node fills their cells with the ordered images. Omit for one automatic row."
                    },
                ),
                "ui_widget": (Input.LF_MASONRY, {"default": {}}),
                "captions": (
                    Input.STRING,
                    {
                        "default": "",
                        "multiline": True,
                        "tooltip": "Optional captions, one line per image in order (blank lines leave a cell bare), placed as caption_position says.",
                    },
                ),
                "caption_position": (
                    CAPTION_POSITIONS,
                    {
                        "default": "overlay",
                        "tooltip": "overlay burns each caption into its picture's upper-left corner; below sets it in a strip under its cell, wrapped, so no caption covers a picture.",
                    },
                ),
                "footer": (
                    Input.STRING,
                    {
                        "default": "",
                        "multiline": True,
                        "tooltip": "Optional note under the complete matrix, wrapped to its width (what the pictures are and are not).",
                    },
                ),
                "row_header_position": (
                    ROW_HEADER_POSITIONS,
                    {
                        "default": "side",
                        "tooltip": "side sets each row's label in a column beside it; above sets it in a band over its row, wrapped to the matrix's width, for labels that are sentences.",
                    },
                ),
                "resize_filter": (
                    RESIZE_FILTER_NAMES,
                    {
                        "default": "bicubic",
                        "tooltip": "bicubic (antialiased) smooths pictures into their cells; nearest keeps each source pixel whole, for texel maps scaled up for inspection.",
                    },
                ),
            },
            "hidden": {"node_id": "UNIQUE_ID"},
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    INPUT_IS_LIST = True
    OUTPUT_NODE = True
    OUTPUT_TOOLTIPS = (
        "Rendered comparison matrix.",
        "LfDataDataset whose cells are the images that compose the matrix.",
        "lf.image_grid.receipt.v1 layout receipt.",
        "Rendered comparison matrix as a one-item image list.",
    )
    OUTPUT_IS_LIST = (False, False, False, True)
    RETURN_NAMES = ("image", "dataset", "receipt", "image_list")
    RETURN_TYPES = (Input.IMAGE, Input.JSON, Input.JSON, Input.IMAGE)

    def on_exec(self, **kwargs: dict) -> dict:
        raw_images = kwargs.get("image")
        grid, matrix, receipt = compose_image_grid(
            raw_images,
            dataset=kwargs.get("dataset"),
            title=normalize_list_to_value(kwargs.get("title", "")),
            cell_width=normalize_list_to_value(kwargs.get("cell_width", 512)),
            cell_height=normalize_list_to_value(kwargs.get("cell_height", 512)),
            gap_px=normalize_list_to_value(kwargs.get("gap_px", 8)),
            background=normalize_list_to_value(kwargs.get("background", "black")),
            show_headers=normalize_list_to_value(kwargs.get("show_headers", True)),
            caption_position=normalize_list_to_value(
                kwargs.get("caption_position", "overlay")
            ),
            captions=parse_captions(
                normalize_list_to_value(kwargs.get("captions", "")) or "",
                len(normalize_input_image(raw_images)),
            ),
            footer=normalize_list_to_value(kwargs.get("footer", "")) or "",
            row_header_position=normalize_list_to_value(
                kwargs.get("row_header_position", "side")
            ),
            resize_filter=normalize_list_to_value(kwargs.get("resize_filter", "bicubic")),
        )
        images = [
            validate_composite_image(candidate, f"image[{index}]")
            for index, candidate in enumerate(normalize_input_image(raw_images))
        ]

        def resolve_image(image: torch.Tensor, row: int, column: int):
            preview = cache_generated_preview(image)
            return preview.url, f"Image {row + 1}.{column + 1}"

        populated = _populate_image_cells(
            matrix,
            images,
            resolve_image=resolve_image,
        )
        column_count = len(populated["columns"])
        payload = {
            "columns": column_count,
            "dataset": populated,
            "receipt": receipt,
        }
        node_id = normalize_list_to_value(kwargs.get("node_id"))
        safe_send_sync("imagegrid", payload, node_id)
        _, image_list = normalize_output_image(grid)
        return {
            "ui": {"lf_output": [payload]},
            "result": (grid, populated, receipt, image_list),
        }


# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImageGrid": LF_ImageGrid,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImageGrid": "Image grid",
}
# endregion
