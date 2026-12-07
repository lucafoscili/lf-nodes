from __future__ import annotations

from types import SimpleNamespace

from PIL import Image
import pytest
import torch

from modules.nodes.image import image_grid as image_grid_module


def _solid(
    height: int,
    width: int,
    color: tuple[float, ...],
    *,
    batch: int = 1,
) -> torch.Tensor:
    image = torch.zeros(batch, height, width, len(color), dtype=torch.float32)
    for channel, value in enumerate(color):
        image[..., channel] = value
    return image


def _matrix_2x2() -> dict:
    return {
        "columns": [
            {"id": "low", "title": "Low"},
            {"id": "high", "title": "High"},
        ],
        "nodes": [
            {"id": "sample_a", "value": "Sample A"},
            {"id": "sample_b", "value": "Sample B"},
        ],
    }


def test_matrix_dataset_places_images_row_major_with_exact_geometry() -> None:
    images = torch.cat(
        (
            _solid(32, 32, (1.0, 0.0, 0.0)),
            _solid(32, 32, (0.0, 1.0, 0.0)),
            _solid(32, 32, (0.0, 0.0, 1.0)),
            _solid(32, 32, (1.0, 1.0, 0.0)),
        ),
        dim=0,
    )

    grid, matrix, receipt = image_grid_module.compose_image_grid(
        images,
        dataset=_matrix_2x2(),
        cell_width=32,
        cell_height=32,
        gap_px=2,
        show_headers=False,
    )

    assert grid.shape == (1, 66, 66, 3)
    torch.testing.assert_close(grid[0, 16, 16], torch.tensor([1.0, 0.0, 0.0]))
    torch.testing.assert_close(grid[0, 16, 50], torch.tensor([0.0, 1.0, 0.0]))
    torch.testing.assert_close(grid[0, 50, 16], torch.tensor([0.0, 0.0, 1.0]))
    torch.testing.assert_close(grid[0, 50, 50], torch.tensor([1.0, 1.0, 0.0]))
    assert torch.count_nonzero(grid[:, :, 32:34]) == 0
    assert torch.count_nonzero(grid[:, 32:34, :]) == 0
    assert [item["nodeId"] for item in receipt["items"]] == [
        "sample_a",
        "sample_a",
        "sample_b",
        "sample_b",
    ]
    assert [item["columnId"] for item in receipt["items"]] == [
        "low",
        "high",
        "low",
        "high",
    ]
    assert matrix == _matrix_2x2()


def test_mixed_aspect_ratios_are_contained_and_centered() -> None:
    matrix = {
        "columns": [
            {"id": "landscape", "title": "Landscape"},
            {"id": "portrait", "title": "Portrait"},
        ],
        "nodes": [{"id": "row", "value": "Sample"}],
    }
    images = [
        _solid(8, 16, (1.0, 0.0, 0.0)),
        _solid(16, 8, (0.0, 1.0, 0.0)),
    ]

    grid, _, _ = image_grid_module.compose_image_grid(
        images,
        dataset=matrix,
        cell_width=32,
        cell_height=32,
        gap_px=0,
        show_headers=False,
    )

    assert grid.shape == (1, 32, 64, 3)
    assert torch.count_nonzero(grid[:, :8, :32]) == 0
    torch.testing.assert_close(
        grid[:, 8:24, :32], _solid(16, 32, (1.0, 0.0, 0.0))
    )
    assert torch.count_nonzero(grid[:, 24:, :32]) == 0
    assert torch.count_nonzero(grid[:, :, 32:40]) == 0
    torch.testing.assert_close(
        grid[:, :, 40:56], _solid(32, 16, (0.0, 1.0, 0.0))
    )
    assert torch.count_nonzero(grid[:, :, 56:]) == 0


def test_headers_and_title_are_deterministic_and_occupy_separate_bands() -> None:
    images = _solid(32, 32, (0.0, 0.0, 0.0), batch=4)
    options = {
        "dataset": _matrix_2x2(),
        "title": "Parameter comparison",
        "cell_width": 64,
        "cell_height": 64,
        "gap_px": 4,
        "show_headers": True,
    }

    first, _, receipt = image_grid_module.compose_image_grid(images, **options)
    second, _, _ = image_grid_module.compose_image_grid(images, **options)

    torch.testing.assert_close(first, second)
    layout = receipt["layout"]
    assert layout["columnHeaderHeight"] > 0
    assert layout["rowHeaderWidth"] > 0
    assert layout["titleHeight"] > 0
    assert float(first[:, : layout["titleHeight"], :, :3].max()) > 0.5
    header_y = layout["titleHeight"] + layout["gapPx"]
    assert (
        float(
            first[
                :,
                header_y : header_y + layout["columnHeaderHeight"],
                :,
                :3,
            ].max()
        )
        > 0.5
    )


def test_omitted_dataset_builds_one_lf_dataset_row() -> None:
    grid, matrix, receipt = image_grid_module.compose_image_grid(
        _solid(32, 32, (0.25, 0.5, 0.75), batch=3),
        cell_width=32,
        cell_height=32,
        gap_px=1,
        show_headers=False,
    )

    assert grid.shape == (1, 32, 98, 3)
    assert [column["id"] for column in matrix["columns"]] == [
        "image_1",
        "image_2",
        "image_3",
    ]
    assert matrix["nodes"] == [{"id": "row_1", "value": ""}]
    assert receipt["layout"]["columns"] == 3
    assert receipt["layout"]["rows"] == 1


def test_raster_label_normalization_does_not_mutate_dataset_metadata() -> None:
    long_title = "Column\n" + "x" * 80
    matrix = {
        "columns": [{"id": "amount", "title": long_title}],
        "nodes": [{"id": "row", "value": 0.75, "description": "Preserve me"}],
    }

    _, returned, _ = image_grid_module.compose_image_grid(
        _solid(32, 32, (0.25, 0.5, 0.75)),
        dataset=matrix,
        cell_width=32,
        cell_height=32,
        show_headers=True,
    )

    assert returned == matrix
    assert returned["columns"][0]["title"] == long_title
    assert returned["nodes"][0]["value"] == 0.75


def test_transparent_background_promotes_rgb_and_preserves_rgba() -> None:
    matrix = {
        "columns": [
            {"id": "a", "title": "A"},
            {"id": "b", "title": "B"},
        ],
        "nodes": [{"id": "row", "value": "Row"}],
    }
    images = [
        _solid(32, 32, (1.0, 0.0, 0.0)),
        _solid(32, 32, (0.0, 1.0, 0.0, 0.25)),
    ]

    grid, _, receipt = image_grid_module.compose_image_grid(
        images,
        dataset=matrix,
        cell_width=32,
        cell_height=32,
        gap_px=2,
        background="transparent",
        show_headers=False,
    )

    assert grid.shape == (1, 32, 66, 4)
    torch.testing.assert_close(grid[..., :32, 3], torch.ones(1, 32, 32))
    torch.testing.assert_close(grid[..., 32:34, 3], torch.zeros(1, 32, 2))
    torch.testing.assert_close(grid[..., 34:, 3], torch.full((1, 32, 32), 0.25))
    assert receipt["output"]["channels"] == 4


def test_dataset_shape_and_image_count_fail_closed() -> None:
    with pytest.raises(ValueError, match="requires exactly 4 images; received 3"):
        image_grid_module.compose_image_grid(
            _solid(32, 32, (0.0, 0.0, 0.0), batch=3),
            dataset=_matrix_2x2(),
            cell_width=32,
            cell_height=32,
        )

    duplicate_columns = _matrix_2x2()
    duplicate_columns["columns"][1]["id"] = "low"
    with pytest.raises(ValueError, match="column id 'low' is duplicated"):
        image_grid_module.compose_image_grid(
            _solid(32, 32, (0.0, 0.0, 0.0), batch=4),
            dataset=duplicate_columns,
            cell_width=32,
            cell_height=32,
        )

    unknown_cell = _matrix_2x2()
    unknown_cell["nodes"][0]["cells"] = {"missing": {}}
    with pytest.raises(ValueError, match="contains unknown column"):
        image_grid_module.compose_image_grid(
            _solid(32, 32, (0.0, 0.0, 0.0), batch=4),
            dataset=unknown_cell,
            cell_width=32,
            cell_height=32,
        )


def test_output_safety_limit_is_checked_before_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(image_grid_module, "_MAX_OUTPUT_PIXELS", 100)
    with pytest.raises(ValueError, match="64-megapixel safety limit"):
        image_grid_module.compose_image_grid(
            _solid(32, 32, (0.0, 0.0, 0.0)),
            cell_width=32,
            cell_height=32,
            show_headers=False,
        )


def test_node_populates_lf_dataset_cells_and_publishes_masonry_history(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    node = image_grid_module.LF_ImageGrid()
    saved_paths = []

    def cache_generated_preview(image):
        path = tmp_path / f"preview_{len(saved_paths)}.png"
        saved_paths.append(path)
        pixels = image[0].clamp(0, 1).mul(255).round().to(torch.uint8).numpy()
        Image.fromarray(pixels).save(path, format="PNG")
        return SimpleNamespace(
            url=f"/view?filename={path.name}&type=input&subfolder=preview",
        )

    sent = []
    monkeypatch.setattr(
        image_grid_module,
        "cache_generated_preview",
        cache_generated_preview,
    )
    monkeypatch.setattr(
        image_grid_module,
        "safe_send_sync",
        lambda event, payload, node_id: sent.append((event, payload, node_id)),
    )
    matrix = _matrix_2x2()
    matrix["nodes"][0]["cells"] = {
        "high": {"description": "Pre-existing high cell"},
        "low": {"htmlProps": {"title": "Pinned cell title"}},
    }

    response = node.on_exec(
        image=[_solid(32, 32, (0.2, 0.4, 0.6), batch=4)],
        dataset=[matrix],
        cell_width=[32],
        cell_height=[32],
        gap_px=[1],
        background=["black"],
        show_headers=[False],
        title=[""],
        node_id=["grid-node"],
    )

    grid, populated, receipt, image_list = response["result"]
    payload = response["ui"]["lf_output"][0]
    assert grid.shape == (1, 65, 65, 3)
    assert len(image_list) == 1
    assert torch.equal(image_list[0], grid)
    assert payload["columns"] == 2
    assert payload["dataset"] is populated
    assert payload["receipt"] is receipt
    assert receipt["schema"] == "lf.image_grid.receipt.v1"
    cells = [
        populated["nodes"][row]["cells"][column]
        for row in range(2)
        for column in ("low", "high")
    ]
    assert all(cell["shape"] == "image" for cell in cells)
    assert all("type=input" in cell["value"] for cell in cells)
    assert cells[0]["htmlProps"]["title"] == "Pinned cell title"
    assert cells[1]["description"] == "Pre-existing high cell"
    assert all(list(node["cells"]) == ["low", "high"] for node in populated["nodes"])
    assert sent == [("imagegrid", payload, "grid-node")]
    assert len(saved_paths) == 4
    for path in saved_paths:
        with Image.open(path) as preview:
            assert preview.mode == "RGB"
            assert preview.size == (32, 32)


def test_public_schema_and_mapping_use_lf_dataset_vocabulary() -> None:
    schema = image_grid_module.LF_ImageGrid.INPUT_TYPES()

    assert set(schema["required"]) == {
        "image",
        "cell_width",
        "cell_height",
        "gap_px",
        "background",
        "show_headers",
        "title",
    }
    assert schema["optional"]["dataset"][0] == "JSON"
    assert schema["optional"]["ui_widget"][0] == "LF_MASONRY"
    assert image_grid_module.LF_ImageGrid.INPUT_IS_LIST is True
    assert image_grid_module.LF_ImageGrid.RETURN_TYPES == (
        "IMAGE",
        "JSON",
        "JSON",
        "IMAGE",
    )
    assert image_grid_module.LF_ImageGrid.RETURN_NAMES == (
        "image",
        "dataset",
        "receipt",
        "image_list",
    )
    assert image_grid_module.LF_ImageGrid.OUTPUT_IS_LIST == (
        False,
        False,
        False,
        True,
    )
    assert image_grid_module.NODE_CLASS_MAPPINGS == {
        "LF_ImageGrid": image_grid_module.LF_ImageGrid,
    }
    public_contract = repr(schema).lower()
    assert "lora" not in public_contract


def test_captions_mark_each_cell_in_image_order() -> None:
    images = torch.cat((_solid(64, 64, (0.5, 0.5, 0.5)), _solid(64, 64, (0.5, 0.5, 0.5))), dim=0)
    plain, _, _ = image_grid_module.compose_image_grid(images, cell_width=64, cell_height=64, gap_px=0,
                                                       show_headers=False)
    marked, _, receipt = image_grid_module.compose_image_grid(images, cell_width=64, cell_height=64, gap_px=0,
                                                              show_headers=False, captions=["first", ""])
    assert not torch.equal(marked[:, :, :64], plain[:, :, :64])
    torch.testing.assert_close(marked[:, :, 64:], plain[:, :, 64:])
    assert [item["caption"] for item in receipt["items"]] == ["first", ""]


def test_captions_must_match_the_images() -> None:
    images = torch.cat((_solid(32, 32, (0.5, 0.5, 0.5)), _solid(32, 32, (0.5, 0.5, 0.5))), dim=0)
    with pytest.raises(ValueError, match="captions hold 1 lines for 2 images"):
        image_grid_module.compose_image_grid(images, cell_width=32, cell_height=32, captions=["only"])


def test_caption_text_splits_by_line() -> None:
    assert image_grid_module.parse_captions("a\n\nc", 3) == ["a", "", "c"]
    assert image_grid_module.parse_captions("", 3) is None


def test_a_trailing_blank_caption_keeps_its_cell() -> None:
    assert image_grid_module.parse_captions("a\nb\n", 3) == ["a", "b", ""]


def test_a_title_within_its_limit_is_drawn_whole() -> None:
    # The grid admits titles of up to 128 characters, but the label chip cut every label at 64, so a longer title
    # lost its end without a word.
    title = "A sheet title that runs past sixty-four characters and keeps its end"
    assert 64 < len(title) <= image_grid_module._MAX_TITLE_LENGTH
    options = {"cell_width": 400, "cell_height": 64, "gap_px": 4, "show_headers": False}
    images = _solid(32, 32, (0.0, 0.0, 0.0), batch=2)

    whole, _, receipt = image_grid_module.compose_image_grid(images, title=title, **options)
    cut, _, _ = image_grid_module.compose_image_grid(images, title=title[:64], **options)

    band = receipt["layout"]["titleHeight"]
    assert band > 0
    assert not torch.equal(whole[:, :band], cut[:, :band])


def test_a_title_wider_than_its_grid_wraps_whole() -> None:
    # The chip clipped a title to the grid's width, so on a narrow sheet a long title lost its end without a word:
    # it wraps at its spaces instead, the band growing a line at a time.
    title = "A sheet title far wider than this narrow two-cell grid keeps every word"
    options = {"cell_width": 64, "cell_height": 64, "gap_px": 4, "show_headers": False}
    images = _solid(32, 32, (0.0, 0.0, 0.0), batch=2)

    whole, _, receipt = image_grid_module.compose_image_grid(images, title=title, **options)
    cut, _, _ = image_grid_module.compose_image_grid(images, title=title.rsplit(" ", 1)[0], **options)
    _, _, one_line = image_grid_module.compose_image_grid(images, title="A sheet", **options)

    band = receipt["layout"]["titleHeight"]
    assert band > one_line["layout"]["titleHeight"]
    assert whole.shape[1] != cut.shape[1] or not torch.equal(whole[:, :band], cut[:, :band])


def test_a_title_word_wider_than_its_grid_breaks_whole() -> None:
    # A single word wider than the grid breaks at its characters rather than lose its end.
    word = "x" * 60
    options = {"cell_width": 64, "cell_height": 64, "gap_px": 4, "show_headers": False}
    images = _solid(32, 32, (0.0, 0.0, 0.0), batch=2)

    whole, _, receipt = image_grid_module.compose_image_grid(images, title=word, **options)
    cut, _, _ = image_grid_module.compose_image_grid(images, title=word[:-1], **options)

    band = receipt["layout"]["titleHeight"]
    assert whole.shape[1] != cut.shape[1] or not torch.equal(whole[:, :band], cut[:, :band])


def test_captions_below_leave_each_picture_whole() -> None:
    # Captions burnt over a cell's upper-left corner hid what was there (a visitor's helmet on a contact sheet), so a
    # caption can sit in a strip under its cell instead, the picture untouched.
    images = torch.cat((_solid(64, 64, (0.5, 0.5, 0.5)), _solid(64, 64, (0.25, 0.25, 0.25))), dim=0)
    options = {"cell_width": 64, "cell_height": 64, "gap_px": 4, "show_headers": False}
    plain, _, _ = image_grid_module.compose_image_grid(images, **options)
    below, _, receipt = image_grid_module.compose_image_grid(images, captions=["first", ""], caption_position="below",
                                                             **options)

    strip = receipt["layout"]["captionHeight"]
    assert strip > 0
    assert receipt["layout"]["captionPosition"] == "below"
    assert below.shape[1] == plain.shape[1] + strip
    torch.testing.assert_close(below[:, :64], plain[:, :64])
    assert below[:, 64:64 + strip, :64].max() > 0.5, "the first caption's white text is in its strip"
    assert below[:, 64:64 + strip, 68:].max() < 0.1, "a blank caption leaves its strip bare"


def test_captions_below_grow_every_row() -> None:
    images = _solid(32, 32, (0.5, 0.5, 0.5), batch=4)
    matrix = {"columns": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}],
              "nodes": [{"id": "r1", "value": "1"}, {"id": "r2", "value": "2"}]}
    options = {"dataset": matrix, "cell_width": 64, "cell_height": 64, "gap_px": 4, "show_headers": False}
    plain, _, _ = image_grid_module.compose_image_grid(images, **options)
    below, _, receipt = image_grid_module.compose_image_grid(images, captions=["a", "b", "c", "d"],
                                                             caption_position="below", **options)
    strip = receipt["layout"]["captionHeight"]
    assert below.shape[1] == plain.shape[1] + 2 * strip
    assert receipt["items"][2]["placement"]["y"] == 64 + strip + 4


def test_overlay_stays_the_default_caption_position() -> None:
    images = _solid(64, 64, (0.5, 0.5, 0.5), batch=1)
    options = {"cell_width": 64, "cell_height": 64, "gap_px": 0, "show_headers": False, "captions": ["first"]}
    default, _, receipt = image_grid_module.compose_image_grid(images, **options)
    overlay, _, _ = image_grid_module.compose_image_grid(images, caption_position="overlay", **options)
    torch.testing.assert_close(default, overlay)
    assert receipt["layout"]["captionHeight"] == 0


def test_an_unknown_caption_position_is_refused() -> None:
    with pytest.raises(ValueError, match="caption_position must be one of: overlay, below"):
        image_grid_module.compose_image_grid(_solid(32, 32, (0.5, 0.5, 0.5)), cell_width=32, cell_height=32,
                                             caption_position="above")


def test_a_footer_sits_under_the_grid_and_keeps_every_word() -> None:
    # A review sheet's footer says what its pictures are not (geometry only, no verdict); it wraps to the grid's
    # width under the last row, the pictures untouched.
    images = _solid(64, 64, (0.5, 0.5, 0.5), batch=2)
    options = {"cell_width": 64, "cell_height": 64, "gap_px": 4, "show_headers": False}
    plain, _, _ = image_grid_module.compose_image_grid(images, **options)
    footer = "Diagnostics only: a footer far wider than this narrow two-cell grid keeps every word, no verdict."
    noted, _, receipt = image_grid_module.compose_image_grid(images, footer=footer, **options)
    _, _, one_line = image_grid_module.compose_image_grid(images, footer="Diagnostics only.", **options)

    band = receipt["layout"]["footerHeight"]
    assert band > one_line["layout"]["footerHeight"] > 0
    assert noted.shape[1] == plain.shape[1] + 4 + band
    torch.testing.assert_close(noted[:, : plain.shape[1]], plain)
    assert noted[:, -band:].max() > 0.5, "the footer's white text is in its band"
    assert plain.shape[1] == image_grid_module.compose_image_grid(images, footer="  ", **options)[0].shape[1]


def test_nearest_resizing_keeps_each_texel() -> None:
    # A texel map scaled up for inspection must show its texels, not a bicubic blur between them.
    checker = _solid(2, 2, (1.0, 0.0, 0.0))
    checker[0, 0, 1] = torch.tensor([0.0, 0.0, 1.0])
    checker[0, 1, 0] = torch.tensor([0.0, 0.0, 1.0])
    options = {"cell_width": 64, "cell_height": 64, "gap_px": 0, "show_headers": False}
    nearest, _, receipt = image_grid_module.compose_image_grid(checker, resize_filter="nearest", **options)
    bicubic, _, default = image_grid_module.compose_image_grid(checker, **options)

    assert receipt["layout"]["resizeFilter"] == "nearest"
    assert default["layout"]["resizeFilter"] == "bicubic_antialiased"
    assert len(torch.unique(nearest[0].reshape(-1, 3), dim=0)) == 2
    assert len(torch.unique(bicubic[0].reshape(-1, 3), dim=0)) > 2
    torch.testing.assert_close(nearest[0, :32, :32], _solid(32, 32, (1.0, 0.0, 0.0))[0])
    with pytest.raises(ValueError, match="resize_filter must be one of: bicubic, nearest"):
        image_grid_module.compose_image_grid(checker, resize_filter="lanczos", **options)


def test_nearest_resizing_keeps_rgba_texels() -> None:
    texels = _solid(2, 2, (1.0, 0.0, 0.0, 1.0))
    texels[0, 0, 1] = torch.tensor([0.0, 0.0, 1.0, 0.5])
    grid, _, _ = image_grid_module.compose_image_grid(texels, resize_filter="nearest", cell_width=32, cell_height=32,
                                                      gap_px=0, show_headers=False, background="transparent")
    assert len(torch.unique(grid[0].reshape(-1, 4), dim=0)) == 2


def test_row_headers_above_band_each_row_and_wrap_whole() -> None:
    # A row's label on a review sheet is a sentence (her name, the garment, its state); beside a narrow row it was
    # clipped, so above puts it in a band over its row, wrapped to the matrix's width, and the rows keep their cells.
    images = _solid(64, 64, (0.5, 0.5, 0.5), batch=4)
    matrix = {"columns": [{"id": "a", "title": ""}, {"id": "b", "title": ""}],
              "nodes": [{"id": "r1", "value": "Human female (cloth robe): rendered, unreviewed by anyone yet"},
                        {"id": "r2", "value": "Night Elf female"}]}
    options = {"dataset": matrix, "cell_width": 64, "cell_height": 64, "gap_px": 4}
    above, _, receipt = image_grid_module.compose_image_grid(images, row_header_position="above", **options)
    side, _, beside = image_grid_module.compose_image_grid(images, **options)

    layout = receipt["layout"]
    assert layout["rowHeaderPosition"] == "above" and beside["layout"]["rowHeaderPosition"] == "side"
    assert layout["rowHeaderWidth"] == 0 and beside["layout"]["rowHeaderWidth"] > 0
    band = layout["rowBandHeight"]
    assert band > 24, "the long label wraps to more than one line"
    assert above.shape[2] == 2 * 64 + 4
    first, third = receipt["items"][0]["placement"], receipt["items"][2]["placement"]
    assert third["y"] - first["y"] == band + 64 + 4
    assert above[:, first["y"] - band : first["y"]].max() > 0.5, "the first row's label is in its band"
    sentence = "Human female (cloth robe of the long winter): rendered and fitted, unreviewed by anyone yet"
    assert len(sentence) > 64
    whole_rows = {**matrix, "nodes": [{"id": "r1", "value": sentence}, matrix["nodes"][1]]}
    cut_rows = {**matrix, "nodes": [{"id": "r1", "value": sentence[:64]}, matrix["nodes"][1]]}
    whole, _, kept = image_grid_module.compose_image_grid(images, row_header_position="above",
                                                         **{**options, "dataset": whole_rows})
    cut, _, _ = image_grid_module.compose_image_grid(images, row_header_position="above",
                                                     **{**options, "dataset": cut_rows})
    assert whole.shape != cut.shape or not torch.equal(whole, cut), "a band keeps its label past 64 characters"
    with pytest.raises(ValueError, match="row_header_position must be one of: side, above"):
        image_grid_module.compose_image_grid(images, row_header_position="below", **options)


def test_long_captions_below_wrap_whole() -> None:
    # A cell's caption below names why it failed, a sentence past 64 characters: it wraps in its strip, every word.
    images = _solid(64, 64, (0.5, 0.5, 0.5), batch=1)
    caption = "render failed: the receiver's skin has no weights for the helm bone, see summary.json for it"
    assert len(caption) > 64
    options = {"cell_width": 64, "cell_height": 64, "gap_px": 0, "show_headers": False, "caption_position": "below"}
    whole, _, receipt = image_grid_module.compose_image_grid(images, captions=[caption], **options)
    _, _, short = image_grid_module.compose_image_grid(images, captions=["render failed"], **options)

    assert receipt["items"][0]["caption"] == caption
    assert receipt["layout"]["captionHeight"] > short["layout"]["captionHeight"]
    assert image_grid_module.parse_captions(caption, 1) == [caption]


def test_long_column_headers_wrap_whole() -> None:
    images = _solid(64, 64, (0.5, 0.5, 0.5), batch=2)
    # A column's header beside its narrow cell was clipped to the cell's width; it wraps instead, every word.
    matrix = {"columns": [{"id": "a", "title": "claws " * 5}, {"id": "b", "title": "claws"}],
              "nodes": [{"id": "r", "value": ""}]}
    _, _, wrapped = image_grid_module.compose_image_grid(images, dataset=matrix, cell_width=64, cell_height=64)
    short = {**matrix, "columns": [{"id": "a", "title": "claws"}, {"id": "b", "title": "claws"}]}
    _, _, one = image_grid_module.compose_image_grid(images, dataset=short, cell_width=64, cell_height=64)
    assert wrapped["layout"]["columnHeaderHeight"] > one["layout"]["columnHeaderHeight"]


def test_the_node_passes_footer_bands_and_filter_through(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}
    real = image_grid_module.compose_image_grid

    def spy(image, **kwargs):
        seen.update(kwargs)
        return real(image, **kwargs)

    monkeypatch.setattr(image_grid_module, "compose_image_grid", spy)
    monkeypatch.setattr(image_grid_module, "safe_send_sync", lambda *args, **kwargs: None)
    monkeypatch.setattr(image_grid_module, "cache_generated_preview",
                        lambda image: SimpleNamespace(url="/view?filename=x.png"))
    schema = image_grid_module.LF_ImageGrid.INPUT_TYPES()["optional"]
    assert schema["row_header_position"][0] == ["side", "above"]
    assert schema["resize_filter"][0] == ["bicubic", "nearest"]
    result = image_grid_module.LF_ImageGrid().on_exec(
        image=[_solid(32, 32, (0.5, 0.5, 0.5))], cell_width=[32], cell_height=[32], gap_px=[0],
        background=["black"], show_headers=[True], title=[""], footer=["A note."],
        row_header_position=["above"], resize_filter=["nearest"], node_id=["1"])
    assert (seen["footer"], seen["row_header_position"], seen["resize_filter"]) == ("A note.", "above", "nearest")
    assert result["result"][2]["layout"]["footerHeight"] > 0
