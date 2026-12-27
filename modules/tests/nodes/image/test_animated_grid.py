"""LF_AnimatedGrid: cells of frames or atlases played in step on one board, unequal lengths looped or held as the
receipt says, fitted or stood on the cell's floor, and saved as WebP, GIF or MP4; synthetic frames only."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
import pytest
import torch

from modules.nodes.image import animated_grid as grid_module
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node

COLOURS = [(220, 30, 30), (30, 200, 30), (30, 30, 220), (220, 220, 30), (30, 220, 220), (220, 30, 220)]


def _frames(count: int, size=(16, 12), colours=COLOURS, alpha: bool = False) -> torch.Tensor:
    """COUNT flat frames, frame i in colours[i]."""
    channels = 4 if alpha else 3
    frames = torch.ones(count, size[1], size[0], channels)
    for index in range(count):
        frames[index, ..., :3] = torch.tensor(colours[index]) / 255.0
    return frames


def _atlas(columns: int, rows: int, cell=(16, 12), colours=COLOURS) -> torch.Tensor:
    """An RGBA atlas of flat frames, frame i (row-major) in colours[i]; transparent past the colours given."""
    atlas = torch.zeros(1, rows * cell[1], columns * cell[0], 4)
    for index, colour in enumerate(colours[:columns * rows]):
        x, y = (index % columns) * cell[0], (index // columns) * cell[1]
        atlas[0, y:y + cell[1], x:x + cell[0], :3] = torch.tensor(colour) / 255.0
        atlas[0, y:y + cell[1], x:x + cell[0], 3] = 1.0
    return atlas


def _centre(frame: Image.Image, receipt: dict, index: int) -> tuple[int, ...]:
    x0, y0, x1, y1 = receipt["cells"][index]["box"]
    return frame.getpixel(((x0 + x1) // 2, (y0 + y1) // 2))


def _close(rgb, colour, tolerance=12) -> bool:
    return all(abs(int(a) - b) <= tolerance for a, b in zip(rgb, colour))


def test_an_atlas_plays_its_frames_row_major_up_to_its_count():
    board, receipt = grid_module.compose_animated_grid([_atlas(3, 2)], atlases="3x2:5", fps=10,
                                                       background="#0e142c")
    assert receipt["frames"] == len(board) == 5 and receipt["cells"][0]["frames"] == 5
    for index, frame in enumerate(board):
        assert _close(_centre(frame, receipt, 0), COLOURS[index])
    assert board[0].getpixel((0, 0)) == (14, 20, 44), "the board's corner is its background"
    assert receipt["frameMs"] == 100 and receipt["durationMs"] == 500
    assert receipt["schema"] == "lf.animated_grid.receipt.v1" and receipt["cells"][0]["atlas"] == "3x2:5"


def test_a_transparent_atlas_frame_shows_the_background_under_it():
    board, receipt = grid_module.compose_animated_grid([_atlas(2, 1, colours=COLOURS[:1])], atlases="2x1",
                                                       background="40,50,60")
    assert _close(_centre(board[1], receipt, 0), (40, 50, 60))


def test_unequal_cells_loop_each_on_its_own_or_hold_their_last_frame():
    cells = [_atlas(3, 2), _frames(4)]
    board, receipt = grid_module.compose_animated_grid(cells, atlases="3x2\n", columns=2)
    assert receipt["frames"] == 6 and receipt["pad"] == "loop"
    four = receipt["cells"][1]
    assert four["frames"] == 4 and four["loops"] == 1.5 and four["wholeLoops"] is False
    assert receipt["cells"][0]["wholeLoops"] is True
    assert _close(_centre(board[5], receipt, 1), COLOURS[1]), "frame 5 of a four-frame loop is its frame 1"
    board, receipt = grid_module.compose_animated_grid(cells, atlases="3x2\n", pad="hold")
    assert receipt["cells"][1]["plays"] == "holds" and _close(_centre(board[5], receipt, 1), COLOURS[3])
    _, receipt = grid_module.compose_animated_grid(cells, atlases="3x2\n", length="lcm")
    assert receipt["frames"] == 12 and all(cell["wholeLoops"] for cell in receipt["cells"])
    _, receipt = grid_module.compose_animated_grid(cells, atlases="3x2\n", length="frames", frame_count=9)
    assert receipt["frames"] == 9 and receipt["length"] == 9


def test_the_cell_fits_each_frame_and_columns_lay_the_board_out():
    cells = [_atlas(2, 1) for _ in range(3)]
    _, receipt = grid_module.compose_animated_grid(cells, atlases="2x1\n2x1\n2x1", columns=2, cell_width=64,
                                                   cell_height=32)
    assert receipt["columns"] == 2 and receipt["rows"] == 2 and receipt["cell"] == [64, 32]
    assert receipt["cells"][2]["box"][0] == receipt["cells"][0]["box"][0], "the third cell starts the second row"
    _, receipt = grid_module.compose_animated_grid(cells, atlases="2x1\n2x1\n2x1")
    assert receipt["columns"] == 3 and receipt["cell"][0] == 512, "default: the first frame's shape, 512 long"


def test_a_whole_factor_grows_by_nearest_so_pixel_art_stays_sharp():
    checker = torch.zeros(1, 4, 4, 3)
    checker[0, ::2, ::2] = 1.0
    checker[0, 1::2, 1::2] = 1.0
    board, receipt = grid_module.compose_animated_grid([checker], cell_width=32, cell_height=32, gap_px=0)
    pixels = np.asarray(board[0])
    assert set(np.unique(pixels)) == {0, 255}, "no shade between a whole-factor zoom's pixels"
    assert receipt["cells"][0]["box"] == [0, 0, 32, 32]


def test_stand_puts_each_figure_at_its_height_on_the_cell_floor():
    """A figure bobbing two pixels beside a smaller still: each cell's first-frame figure stands at stand_height, one
    scale a cell, feet down."""
    loop = torch.zeros(3, 122, 20, 4)
    for index, top in enumerate((2, 0, 2)):
        loop[index, top:, :, :3] = torch.tensor(COLOURS[index]) / 255.0
        loop[index, top:, :, 3] = 1.0
    still = torch.ones(1, 50, 10, 4)
    board, receipt = grid_module.compose_animated_grid([loop, still], placement="stand", stand_height=60)
    assert receipt["cells"][0]["scale"] == 0.5 and receipt["cells"][1]["scale"] == 1.2
    assert receipt["cell"] == [16, 61], "the widest and tallest stood figure, 16 at least"
    first = np.asarray(board[0]).astype(int)
    for index, colour in ((0, COLOURS[0]), (1, (255, 255, 255))):
        x0, y0, x1, y1 = receipt["cells"][index]["box"]
        rows = [y for y in range(y0, y1) if _close(first[y, (x0 + x1) // 2], colour, 40)]
        assert rows and rows[-1] == y1 - 1, f"cell {index} stands on its floor"
        assert abs(len(rows) - 60) <= 1, f"cell {index} is {len(rows)} px tall, not 60"


def test_the_board_keeps_every_colour_of_its_cells_through_its_webp(tmp_path):
    # The tired loops' board as a GIF, 256 colours a frame and a palette of its own per frame, banded the dresses and
    # shifted their colours from frame to frame; the WebP at quality 90 keeps them.
    y, x = np.mgrid[0:64, 0:64]
    sources = [np.stack([x * 4, y * 4, x + y + index * 40], axis=-1) for index in range(2)]
    frames = torch.from_numpy(np.stack(sources).astype(np.float32) / 255.0)
    board, receipt = grid_module.compose_animated_grid([frames], cell_width=64, cell_height=64)
    path = tmp_path / "board.webp"
    grid_module.encode_webp(board, path, receipt["frameMs"], 90)
    x0, y0, x1, y1 = receipt["cells"][0]["box"]
    with Image.open(path) as saved:
        assert saved.n_frames == 2
        for index in range(2):
            saved.seek(index)
            cell = np.asarray(saved.convert("RGB")).astype(int)[y0:y1, x0:x1]
            shades = len(np.unique(cell.reshape(-1, 3), axis=0))
            assert shades > 1024, f"frame {index} keeps {shades} shades of the cell's 4096"
            assert np.abs(cell - sources[index]).mean() < 4, f"frame {index}'s colours moved on the board"


def test_an_mp4_plays_the_board_at_the_screens_rate_which_no_webp_does(tmp_path):
    av = pytest.importorskip("av")
    with pytest.raises(ValueError, match="fps is 1 to 50"):
        grid_module.compose_animated_grid([_frames(6, (32, 32))], fps=60)
    board, receipt = grid_module.compose_animated_grid([_frames(6, (32, 32))], fps=60, mp4=True, cell_width=32,
                                                       cell_height=32)
    grid_module.encode_mp4(board, tmp_path / "board.mp4", receipt["fps"])
    with av.open(str(tmp_path / "board.mp4")) as clip:
        stream = clip.streams.video[0]
        assert float(stream.average_rate) == 60 and len(list(clip.decode(video=0))) == 6
    with pytest.raises(ValueError, match="1 to 120"):
        grid_module.compose_animated_grid([_frames(6)], fps=144, mp4=True)


@pytest.mark.parametrize("cells, options, refusal", [
    ([_atlas(2, 1)], {"atlases": "3x1"}, "32 x 12 px: 3 x 1 cells do not divide it"),
    ([_atlas(2, 1)], {"atlases": "2x1:3"}, "a 2 x 1 grid holds 2 frames, not 3"),
    ([_atlas(2, 1)], {"atlases": "two"}, "reads COLUMNSxROWS"),
    ([_atlas(2, 1)], {"atlases": "2x1\n2x1"}, "atlases holds 2 lines for 1 cells"),
    ([_atlas(2, 1)], {"captions": "a\nb"}, "captions hold 2 lines for 1 cells"),
    ([_atlas(2, 1)], {"background": "night"}, "background reads #rrggbb or r,g,b"),
    ([_atlas(2, 1)], {"fps": 0}, "fps is 1 to 50"),
    ([_atlas(2, 1)], {"pad": "bounce"}, "pad must be one of"),
    ([_atlas(2, 1)], {"length": "frames"}, "frame_count is 1 to 1000"),
    ([_atlas(2, 1)], {"cell_width": 64}, "both 0"),
    ([torch.zeros(1, 8, 8, 4)], {"placement": "stand"}, "no opaque pixel"),
    ([_frames(1, (8, 40))], {"placement": "stand", "stand_height": 40, "cell_width": 16, "cell_height": 16},
     "past the 16 x 16 cell"),
])
def test_a_cell_or_option_it_cannot_honour_is_refused_by_name(cells, options, refusal):
    with pytest.raises(ValueError, match=refusal):
        grid_module.compose_animated_grid(cells, **options)


def test_a_board_too_large_to_hold_is_refused_before_it_is_drawn(monkeypatch):
    monkeypatch.setattr(grid_module, "MAX_BOARD_PIXELS", 1000)
    with pytest.raises(ValueError, match="frames of"):
        grid_module.compose_animated_grid([_atlas(3, 2)], atlases="3x2", cell_width=64, cell_height=64)


def test_the_node_saves_each_format_asked_and_shows_the_webp(tmp_path, monkeypatch, heard):
    monkeypatch.setattr(grid_module, "get_comfy_dir", lambda kind: str(tmp_path))

    def resolve(*, filename_prefix, base_output_path, extension, **_):
        folder = Path(base_output_path) / Path(filename_prefix).parent
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{Path(filename_prefix).name}_00001_.{extension}"
        return str(folder / name), Path(filename_prefix).parent.as_posix(), name

    monkeypatch.setattr(grid_module, "resolve_filepath", resolve)
    result = run_node(grid_module.LF_AnimatedGrid, image=[_atlas(3, 2), _frames(4)], atlases=["3x2\n"],
                      captions=["walk\nidle"],
                      title=["two loops"], fps=[12.0], pad=["loop"], length=["longest"], frame_count=[0],
                      columns=[0], cell_width=[0], cell_height=[0], gap_px=[4], background=["#000000"],
                      placement=["fit"], stand_height=[256], save_webp=[True], webp_quality=[90],
                      save_gif=[True], save_mp4=[False], filename_prefix=["boards/walk"], node_id="7")
    first, receipt, file_names = result["result"]
    assert file_names == ["boards/walk_00001_.webp", "boards/walk_00001_.gif"]
    assert set(receipt["files"]) == {"webp", "gif"} and receipt["files"]["webp"]["bytes"] > 0
    with Image.open(tmp_path / "boards" / "walk_00001_.webp") as saved:
        assert saved.n_frames == 6 and saved.size == tuple(receipt["size"])
    assert first.shape == (1, receipt["size"][1], receipt["size"][0], 3)
    assert [cell["caption"] for cell in receipt["cells"]] == ["walk", "idle"] and receipt["title"] == "two loops"
    payload = result["ui"]["lf_output"][0]
    assert heard == [("lf-animatedgrid", {**payload, "node": "7"})] and payload["file_names"] == file_names
    shown = payload["dataset"]["nodes"][0]["cells"]["lfImage"]["lfValue"]
    assert "walk_00001_.webp" in shown and "type=output" in shown and "subfolder=boards" in shown
    with pytest.raises(ValueError, match="saved nowhere"):
        run_node(grid_module.LF_AnimatedGrid, image=[_frames(2)], save_webp=[False], save_gif=[False],
                 save_mp4=[False])


def test_the_published_schema_holds():
    types = grid_module.LF_AnimatedGrid.INPUT_TYPES()
    assert list(types["required"]) == ["image", "fps", "pad", "length", "frame_count", "columns", "cell_width",
                                       "cell_height", "gap_px", "background", "placement", "stand_height",
                                       "save_webp", "webp_quality", "save_gif", "save_mp4", "filename_prefix"]
    assert list(types["optional"]) == ["atlases", "captions", "title", "ui_widget"]
    node = grid_module.LF_AnimatedGrid
    assert node.INPUT_IS_LIST is True and node.OUTPUT_NODE is True
    assert tuple(node.RETURN_NAMES) == ("image", "receipt", "file_names")
    assert tuple(node.RETURN_TYPES) == ("IMAGE", "JSON", "STRING")
    assert tuple(node.OUTPUT_IS_LIST) == (False, False, True)
