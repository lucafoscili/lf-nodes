"""Execute the Titanic sprite specimen's settings through the real CPU nodes.

The live case asserts named values in each node's history; this proves offline that the drawn key-ground loop and
the checked-in widget values produce them: the ground cleared to the figure's own pixels, a sprite at the case's
height, and the sprite on the palette's colours alone.
"""
import pytest
import torch

from modules.nodes.image import clean_loop_cutout, palette_map, pixeloe_pixelize
from modules.tests.titanic_specimen import assert_named_values, case as manifest_case, generator, single, widgets
from modules.utils.helpers.ui import generated_preview

SPRITE = generator("sprite")


@pytest.fixture(autouse=True)
def preview_root(monkeypatch, tmp_path):
    monkeypatch.setattr(generated_preview, "get_comfy_dir", lambda _kind: str(tmp_path / "input"))
    for module in (clean_loop_cutout, palette_map, pixeloe_pixelize):
        monkeypatch.setattr(module, "safe_send_sync", lambda *_args: None)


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


def matte():
    """SolidMask 711 multiplied by SolidMask 712 at MaskComposite 713's place, then joined as Core joins it."""
    controls = single(widgets(713))
    ground, figure = single(widgets(711)), single(widgets(712))
    mask = torch.full((ground["height"], ground["width"]), float(ground["value"]))
    x, y = controls["x"], controls["y"]
    mask[y:y + figure["height"], x:x + figure["width"]] *= float(figure["value"])
    return 1.0 - mask


def test_specimen_settings_produce_the_case_expectations():
    case = manifest_case("cpu.sprite-loop")
    assert case == SPRITE.CASE
    shot = composited(708, 709, 710)
    cutout = torch.cat([shot, matte().expand(shot.shape[0], -1, -1)[..., None]], dim=-1)

    outputs = {"715": clean_loop_cutout.LF_CleanLoopCutout().on_exec(image=[cutout], **widgets(715))}
    cleaned, cleaning = outputs["715"]["result"][:2]
    figure_pixels = SPRITE.FIGURE_WIDTH * SPRITE.FIGURE_HEIGHT
    assert [frame["subjectPixels"] for frame in cleaning["frames"]] == [figure_pixels] * SPRITE.FRAMES
    assert int((cleaned[..., 3] > 0.5).sum()) == figure_pixels * SPRITE.FRAMES

    outputs["716"] = pixeloe_pixelize.LF_PixelOE().on_exec(image=[cleaned], **widgets(716))
    sprites, _, pixelized = outputs["716"]["result"][:3]
    heights = {item["output"]["height"] for item in pixelized["images"]}
    assert len(pixelized["images"]) == SPRITE.FRAMES and len(heights) == 1

    palette = composited(717, 718, 719)
    outputs["720"] = palette_map.LF_PaletteMap().on_exec(image=[sprites], palette=[palette], **widgets(720))
    mapped = outputs["720"]["result"][2]
    assert mapped["paletteColours"] == 2
    assert all(item["opaque"] > 0 and set(item["indices"]) <= {0, 1} for item in mapped["images"])

    assert_named_values(case, outputs)
