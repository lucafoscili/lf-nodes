from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

import torch

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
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
from ...utils.node import JSON, lf_schema, show, ui_widget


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


def _checked_settings(
    *,
    cell_width: Any,
    cell_height: Any,
    gap_px: Any,
    background: str,
    caption_position: str,
    row_header_position: str,
    resize_filter: str,
    show_headers: bool,
    title: str,
    footer: str,
) -> tuple[int, int, int, str, str]:
    """Refuse a setting the grid cannot honour; give the sizes as checked and the two texts on one line each."""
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
    return cell_width, cell_height, gap_px, title, footer


def _validated_images(images: list[torch.Tensor]) -> tuple[list[torch.Tensor], torch.device]:
    """Each picture checked and moved to the first one's device, and that device."""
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
    return validated, device


def _header_chips(
    columns: list[dict],
    nodes: list[dict],
    *,
    show_headers: bool,
    banded: bool,
    matrix_width: int,
    cell_width: int,
    cell_height: int,
    output_channels: int,
) -> tuple[list[torch.Tensor | None], list[torch.Tensor | None], int, int, int]:
    """The column titles and row labels as chips, and the room they take: the column header's height, the
    row header's width beside the rows or the row band's height over each."""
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
    return column_chips, row_chips, column_header_height, row_header_width, row_band_height


def _caption_chips(
    captions: list[str] | None,
    *,
    cell_width: int,
    cell_height: int,
    output_channels: int,
) -> tuple[list[torch.Tensor | None], int]:
    """The chips of the captions that stand under their cells, and the height of their strip."""
    caption_chips: list[torch.Tensor | None] = []
    caption_height = 0
    if captions is not None:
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
    return caption_chips, caption_height


def _banner_chip(
    text: str,
    *,
    body_width: int,
    cell_height: int,
    channels: int,
    max_length: int,
    padding: int,
) -> tuple[torch.Tensor | None, int]:
    """A title's or footer's chip, wrapped to the body, and the height of its strip: the chip's and
    ``padding``."""
    chip = None
    height = 0
    if text:
        chip = render_label_chip(
            text,
            max_width=max(1, body_width - 32),
            max_height=max(64, cell_height),
            channels=channels,
            max_length=max_length,
            wrap=True,
        )
        if chip is not None:
            height = int(chip.shape[0]) + padding
    return chip, height


def _paste_chip(grid: torch.Tensor, chip: torch.Tensor | None, x: int, y: int) -> None:
    if chip is not None:
        grid[:, y : y + chip.shape[0], x : x + chip.shape[1], :] = chip.to(
            device=grid.device, dtype=grid.dtype
        ).unsqueeze(0)


def _paint_column_headers(
    grid: torch.Tensor,
    column_chips: list[torch.Tensor | None],
    *,
    matrix_x: int,
    header_y: int,
    cell_width: int,
    gap_px: int,
    column_header_height: int,
) -> None:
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
                _paste_chip(
                    grid,
                    chip,
                    x + (cell_width - int(chip.shape[1])) // 2,
                    header_y + (column_header_height - int(chip.shape[0])) // 2,
                )


def _paint_row_headers(
    grid: torch.Tensor,
    row_chips: list[torch.Tensor | None],
    *,
    matrix_x: int,
    matrix_y: int,
    matrix_width: int,
    row_pitch: int,
    gap_px: int,
    row_header_width: int,
    row_band_height: int,
) -> None:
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
                    _paste_chip(
                        grid,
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
                _paste_chip(
                    grid,
                    chip,
                    (row_header_width - int(chip.shape[1])) // 2,
                    y + (row_pitch - int(chip.shape[0])) // 2,
                )


def _place_pictures(
    grid: torch.Tensor,
    validated: list[torch.Tensor],
    *,
    nodes: list[dict],
    columns: list[dict],
    captions: list[str] | None,
    caption_chips: list[torch.Tensor | None],
    matrix_x: int,
    matrix_y: int,
    row_pitch: int,
    gap_px: int,
    cell_width: int,
    cell_height: int,
    row_band_height: int,
    caption_height: int,
    output_channels: int,
    resize_filter: str,
) -> list[dict]:
    """Fit each picture into its cell, its caption with it; one receipt item a picture."""
    column_count = len(columns)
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
                _paste_chip(
                    grid,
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
            _paste_chip(grid, chip, image_x + margin, image_y + margin)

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
    return receipt_items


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

    cell_width, cell_height, gap_px, title, footer = _checked_settings(
        cell_width=cell_width,
        cell_height=cell_height,
        gap_px=gap_px,
        background=background,
        caption_position=caption_position,
        row_header_position=row_header_position,
        resize_filter=resize_filter,
        show_headers=show_headers,
        title=title,
        footer=footer,
    )

    validated, device = _validated_images(images)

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
    column_chips, row_chips, column_header_height, row_header_width, row_band_height = _header_chips(
        columns,
        nodes,
        show_headers=show_headers,
        banded=banded,
        matrix_width=matrix_width,
        cell_width=cell_width,
        cell_height=cell_height,
        output_channels=output_channels,
    )

    caption_chips, caption_height = _caption_chips(
        captions if caption_position == "below" else None,
        cell_width=cell_width,
        cell_height=cell_height,
        output_channels=output_channels,
    )
    row_pitch = row_band_height + cell_height + caption_height

    matrix_height = row_count * row_pitch + (row_count - 1) * gap_px
    row_header_gap = gap_px if row_header_width else 0
    column_header_gap = gap_px if column_header_height else 0
    body_width = row_header_width + row_header_gap + matrix_width
    body_height = column_header_height + column_header_gap + matrix_height

    title_chip, title_height = _banner_chip(
        title, body_width=body_width, cell_height=cell_height, channels=output_channels,
        max_length=_MAX_TITLE_LENGTH, padding=24,
    )
    title_gap = gap_px if title_height else 0
    footer_chip, footer_height = _banner_chip(
        footer, body_width=body_width, cell_height=cell_height, channels=output_channels,
        max_length=_MAX_FOOTER_LENGTH, padding=16,
    )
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
    if title_height:
        _paint_opaque_black(
            grid,
            x=0,
            y=0,
            width=grid_width,
            height=title_height,
        )
        assert title_chip is not None
        _paste_chip(
            grid,
            title_chip,
            (grid_width - int(title_chip.shape[1])) // 2,
            (title_height - int(title_chip.shape[0])) // 2,
        )

    header_y = title_height + title_gap
    matrix_x = row_header_width + row_header_gap
    matrix_y = header_y + column_header_height + column_header_gap
    _paint_column_headers(
        grid,
        column_chips,
        matrix_x=matrix_x,
        header_y=header_y,
        cell_width=cell_width,
        gap_px=gap_px,
        column_header_height=column_header_height,
    )

    _paint_row_headers(
        grid,
        row_chips,
        matrix_x=matrix_x,
        matrix_y=matrix_y,
        matrix_width=matrix_width,
        row_pitch=row_pitch,
        gap_px=gap_px,
        row_header_width=row_header_width,
        row_band_height=row_band_height,
    )

    receipt_items = _place_pictures(
        grid,
        validated,
        nodes=nodes,
        columns=columns,
        captions=captions,
        caption_chips=caption_chips,
        matrix_x=matrix_x,
        matrix_y=matrix_y,
        row_pitch=row_pitch,
        gap_px=gap_px,
        cell_width=cell_width,
        cell_height=cell_height,
        row_band_height=row_band_height,
        caption_height=caption_height,
        output_channels=output_channels,
        resize_filter=resize_filter,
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
        _paste_chip(grid, footer_chip, 16, footer_y + (footer_height - int(footer_chip.shape[0])) // 2)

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
class LF_ImageGrid(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ImageGrid", "Image grid", CATEGORY,
            inputs=[
                io.Image.Input(
                    "image",
                    tooltip="Images in row-major order. The LfDataDataset columns define matrix columns and nodes "
                            "define rows.",
                ),
                io.Int.Input("cell_width", default=512, min=32, max=4096, step=8,
                             tooltip="Width of every comparison cell. "
                                     "Images are fitted without cropping or stretching."),
                io.Int.Input("cell_height", default=512, min=32, max=4096, step=8,
                             tooltip="Height of every comparison cell. "
                                     "Images are centered and letterboxed when needed."),
                io.Int.Input("gap_px", default=8, min=0, max=1024, step=1,
                             tooltip="Spacing between matrix cells and headers, in pixels."),
                io.Combo.Input("background", options=GRID_BACKGROUNDS, default="black",
                               tooltip="Letterbox and gap background. Transparent produces RGBA output."),
                io.Boolean.Input("show_headers", default=True,
                                 tooltip="Render column titles above the matrix and node values beside each row."),
                io.String.Input("title", default="",
                                tooltip="Optional title rendered above the complete comparison matrix."),
                JSON.Input(
                    "dataset", optional=True,
                    tooltip="LfDataDataset from LF_WriteJSON. Columns are the horizontal axis, nodes are rows, and the "
                            "node fills their cells with the ordered images. Omit for one automatic row.",
                ),
                ui_widget(Input.LF_MASONRY),
                io.String.Input(
                    "captions", optional=True, default="", multiline=True,
                    tooltip="Optional captions, one line per image in order (blank lines leave a cell bare), placed as "
                            "caption_position says.",
                ),
                io.Combo.Input(
                    "caption_position", optional=True, options=CAPTION_POSITIONS, default="overlay",
                    tooltip="overlay burns each caption into its picture's upper-left corner; below sets it in a strip "
                            "under its cell, wrapped, so no caption covers a picture.",
                ),
                io.String.Input(
                    "footer", optional=True, default="", multiline=True,
                    tooltip="Optional note under the complete matrix, wrapped to its width (what the pictures are and "
                            "are not).",
                ),
                io.Combo.Input(
                    "row_header_position", optional=True, options=ROW_HEADER_POSITIONS, default="side",
                    tooltip="side sets each row's label in a column beside it; above sets it in a band over its row, "
                            "wrapped to the matrix's width, for labels that are sentences.",
                ),
                io.Combo.Input(
                    "resize_filter", optional=True, options=RESIZE_FILTER_NAMES, default="bicubic",
                    tooltip="bicubic (antialiased) smooths pictures into their cells; nearest keeps each source pixel "
                            "whole, for texel maps scaled up for inspection.",
                ),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Rendered comparison matrix."),
                JSON.Output(display_name="dataset",
                            tooltip="LfDataDataset whose cells are the images that compose the matrix."),
                JSON.Output(display_name="receipt", tooltip="lf.image_grid.receipt.v1 layout receipt."),
                io.Image.Output(display_name="image_list",
                                tooltip="Rendered comparison matrix as a one-item image list.", is_output_list=True),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image, cell_width=512, cell_height=512, gap_px=8, background="black", show_headers=True, title="",
                dataset=None, captions="", caption_position="overlay", footer="", row_header_position="side",
                resize_filter="bicubic", **_) -> io.NodeOutput:
        grid, matrix, receipt = compose_image_grid(
            image,
            dataset=dataset,
            title=normalize_list_to_value(title),
            cell_width=normalize_list_to_value(cell_width),
            cell_height=normalize_list_to_value(cell_height),
            gap_px=normalize_list_to_value(gap_px),
            background=normalize_list_to_value(background),
            show_headers=normalize_list_to_value(show_headers),
            caption_position=normalize_list_to_value(caption_position),
            captions=parse_captions(
                normalize_list_to_value(captions) or "",
                len(normalize_input_image(image)),
            ),
            footer=normalize_list_to_value(footer) or "",
            row_header_position=normalize_list_to_value(row_header_position),
            resize_filter=normalize_list_to_value(resize_filter),
        )
        images = [
            validate_composite_image(candidate, f"image[{index}]")
            for index, candidate in enumerate(normalize_input_image(image))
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
        ui = show(cls, payload)
        _, image_list = normalize_output_image(grid)
        return io.NodeOutput(grid, populated, receipt, image_list, ui=ui)


# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImageGrid": LF_ImageGrid,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImageGrid": "Image grid",
}
# endregion
