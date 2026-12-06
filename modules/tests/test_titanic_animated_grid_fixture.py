"""Execute the Titanic Animated grid specimen's settings through the real node.

The live case asserts named values in the node's history; this proves offline that the drawn atlas, the still and the
checked-in widget values produce them: the atlas plays red then blue beside the still, and the board is saved as a
WebP shown from ComfyUI's output.
"""
from pathlib import Path

from PIL import Image
import torch

from modules.nodes.image import animated_grid
from modules.tests.titanic_specimen import assert_named_values, case as manifest_case, generator, single, widgets

GRID = generator("animated_grid")


def empty(identifier):
    """Core EmptyImage from its serialized widgets: a batch of one 0xRRGGBB colour."""
    controls = single(widgets(identifier))
    rgb = torch.tensor([(controls["color"] >> shift & 0xFF) / 255 for shift in (16, 8, 0)])
    return rgb.expand(controls["batch_size"], controls["height"], controls["width"], 3).clone()


def composited(destination, source, identifier):
    """Core ImageCompositeMasked without a mask: the source laid on every frame at the node's x and y."""
    controls = single(widgets(identifier))
    result, piece = empty(destination), empty(source)
    x, y = controls["x"], controls["y"]
    result[:, y:y + piece.shape[1], x:x + piece.shape[2]] = piece
    return result


def test_specimen_settings_produce_the_case_expectations(monkeypatch, tmp_path):
    case = manifest_case("cpu.animated-grid")
    assert case == GRID.CASE
    monkeypatch.setattr(animated_grid, "get_comfy_dir", lambda _kind: str(tmp_path))
    monkeypatch.setattr(animated_grid, "safe_send_sync", lambda *_args: None)

    def resolve(*, filename_prefix, base_output_path, extension, **_):
        folder = Path(base_output_path) / Path(filename_prefix).parent
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{Path(filename_prefix).name}_00001_.{extension}"
        return str(folder / name), Path(filename_prefix).parent.as_posix(), name

    monkeypatch.setattr(animated_grid, "resolve_filepath", resolve)
    cells = [composited(723, 724, 725), empty(726)]
    outputs = {"728": animated_grid.LF_AnimatedGrid().on_exec(image=cells, **widgets(728))}
    _, receipt, file_names = outputs["728"]["result"]
    assert [cell["frames"] for cell in receipt["cells"]] == [2, 1]
    assert [cell["caption"] for cell in receipt["cells"]] == ["atlas", "still"]
    assert file_names == ["LF_Nodes/Titanic/AnimatedGrid_00001_.webp"]
    with Image.open(tmp_path / file_names[0]) as board:
        x0, y0, x1, y1 = receipt["cells"][0]["box"]
        centres = []
        for index in range(board.n_frames):
            board.seek(index)
            centres.append(board.convert("RGB").getpixel(((x0 + x1) // 2, (y0 + y1) // 2)))
    assert [max(range(3), key=centre.__getitem__) for centre in centres] == [0, 2], "red, then blue"
    shown = outputs["728"]["ui"]["lf_output"][0]["dataset"]["nodes"][0]["cells"]["lfImage"]["lfValue"]
    assert "type=output" in shown
    assert_named_values(case, outputs)
