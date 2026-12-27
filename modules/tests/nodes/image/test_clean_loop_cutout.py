from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest
import torch

# Some focused Workflow Runner tests install a deliberately minimal constants
# stub at module scope. Discard that incomplete test double before importing the
# real image package so this suite remains independent of pytest collection order.
constants_module = sys.modules.get("modules.utils.constants")
if constants_module is not None and not hasattr(constants_module, "CATEGORY_PREFIX"):
    sys.modules.pop("modules.utils.constants", None)
helpers_module = sys.modules.get("modules.utils.helpers")
if helpers_module is not None and getattr(helpers_module, "__path__", None) == []:
    for module_name in tuple(sys.modules):
        if module_name == "modules.utils.helpers" or module_name.startswith("modules.utils.helpers."):
            sys.modules.pop(module_name, None)

if "comfy.samplers" not in sys.modules:
    comfy_samplers = types.ModuleType("comfy.samplers")
    comfy_samplers.KSampler = type("KSampler", (), {"SAMPLERS": [], "SCHEDULERS": []})
    sys.modules["comfy.samplers"] = comfy_samplers

from modules.nodes.image import clean_loop_cutout as cleaner_module
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node
from modules.utils.helpers.ui import generated_preview


WHITE = (255, 255, 255)
OUTLINE = (30, 30, 40)
BODY = (180, 80, 80)
FRILL = (236, 236, 246)
GROUND = torch.tensor([10.0, 11.0, 23.0])
FRAMES = 6
SIZE = 96
SLOT = (slice(44, 52), slice(58, 72))
GAP = (slice(60, 70), slice(24, 34))
GARMENT = (slice(26, 36), slice(24, 34))
FRILL_DROPPED = (slice(10, 20), slice(16, 44))
EDGE = (slice(20, 80), 15)


def _box(pixels: torch.Tensor, rows: slice, cols: slice, color: tuple[int, int, int]) -> None:
    pixels[rows, cols] = torch.tensor(color, dtype=torch.float32)


def _outlined(pixels: torch.Tensor, top: int, bottom: int, left: int, right: int, fill) -> None:
    """A box from top to bottom and left to right inclusive, its 2-pixel border the outline colour."""
    _box(pixels, slice(top, bottom + 1), slice(left, right + 1), OUTLINE)
    _box(pixels, slice(top + 2, bottom - 1), slice(left + 2, right - 1), fill)


def _figure() -> torch.Tensor:
    """One frame of an outlined figure on white, in levels: a light frill on top of a body that holds a pocket open
    to the outside on its right, an enclosed gap, a pure-white garment patch, and a soft left edge blended half way
    between its outline and the background."""
    pixels = torch.full((SIZE, SIZE, 3), 255.0)
    _outlined(pixels, 8, 21, 16, 71, FRILL)
    _outlined(pixels, 20, 79, 16, 71, BODY)
    _outlined(pixels, 24, 37, 22, 35, WHITE)
    _outlined(pixels, 58, 71, 22, 35, WHITE)
    _box(pixels, slice(42, 54), slice(56, 72), OUTLINE)
    _box(pixels, SLOT[0], SLOT[1], WHITE)
    pixels[EDGE] = (torch.tensor(OUTLINE, dtype=torch.float32) + 255.0) / 2.0
    return pixels


def _loop(**overrides) -> torch.Tensor:
    """The figure over FRAMES frames beside a matte that keeps the pocket, holds the gap in two frames of six, and
    drops the frill's left half in frame 3."""
    color = _figure()
    batch = torch.zeros((FRAMES, SIZE, SIZE, 4))
    for t in range(FRAMES):
        alpha = torch.zeros((SIZE, SIZE))
        alpha[8:80, 15:72] = 1.0
        alpha[GAP] = 1.0 if t in (1, 4) else 0.0
        if t == 3:
            alpha[FRILL_DROPPED] = 0.0
        batch[t, ..., :3] = color / 255.0
        batch[t, ..., 3] = alpha
    for key, value in overrides.items():
        batch = value(batch) if key == "edit" else batch
    return batch


def _on_ground(frame: torch.Tensor) -> torch.Tensor:
    alpha = frame[..., 3:4]
    return frame[..., :3] * 255.0 * alpha + GROUND * (1.0 - alpha)


def test_clears_the_outside_and_the_pocket_the_matte_keeps() -> None:
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop())
    assert cleaned.shape == (FRAMES, SIZE, SIZE, 4)
    for t in range(FRAMES):
        assert float(cleaned[t][SLOT][..., 3].max()) == 0.0
        assert float(cleaned[t, :6, :, 3].max()) == 0.0
        assert receipt["frames"][t]["clearedOutsidePixels"] >= 8 * 14


def test_decides_an_enclosed_gap_once_for_the_whole_loop() -> None:
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop())
    gap = torch.stack([cleaned[t][GAP][..., 3] for t in range(FRAMES)])
    assert float(gap.max()) == 0.0
    summary = receipt["summary"]
    assert summary["lightFlickerBefore"] > 0
    assert summary["lightFlickerAfter"] == 0


def test_keeps_a_pure_white_garment_the_matte_holds_in_every_frame() -> None:
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop())
    for t in range(FRAMES):
        patch = cleaned[t][GARMENT]
        assert float(patch[..., 3].min()) == 1.0
        assert float(patch[..., :3].min()) == 1.0


def _with_tip(batch: torch.Tensor) -> torch.Tensor:
    """A light outlined tip beside the body in frame 2 alone, as a fast-moving frill shows in one frame."""
    pixels = batch[2, ..., :3] * 255.0
    _outlined(pixels, 26, 37, 74, 85, FRILL)
    batch[2, ..., :3] = pixels / 255.0
    batch[2, 26:38, 74:86, 3] = 1.0
    return batch


def test_keeps_a_light_part_inside_its_own_outline_that_moves_between_frames() -> None:
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_with_tip))
    inner = cleaned[2][29:35, 77:83]
    assert float(inner[..., 3].min()) == 1.0


def _with_parting(batch: torch.Tensor) -> torch.Tensor:
    """A gap the matte holds for frame 2 alone, enclosed there; in the frames beside it the same place is body on
    its left and, on its right, background open to the outside (four columns of ten: under half)."""
    for t in range(FRAMES):
        pixels = batch[t, ..., :3] * 255.0
        _outlined(pixels, 60, 71, 74, 87, WHITE if t == 2 else BODY)
        if t != 2:
            _box(pixels, slice(62, 70), slice(82, 88), WHITE)
        batch[t, ..., :3] = pixels / 255.0
        batch[t, 60:72, 74:88, 3] = 1.0
    return batch


def test_clears_a_gap_that_opens_to_the_outside_in_a_neighbouring_frame() -> None:
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop(edit=_with_parting))
    assert float(cleaned[2][62:70, 76:86][..., 3].max()) == 0.0
    assert receipt["frames"][2]["islandPixelsKept"] == receipt["frames"][0]["islandPixelsKept"]


def test_brings_back_a_light_garment_edge_the_matte_drops_for_a_frame() -> None:
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop())
    frill = cleaned[3][FRILL_DROPPED]
    inner = frill[2:, 2:]
    assert float(inner[..., 3].min()) == 1.0
    assert torch.allclose(inner[..., :3] * 255.0, torch.tensor(FRILL, dtype=torch.float32).expand_as(inner[..., :3]))
    assert receipt["frames"][3]["restoredPixels"] >= inner.shape[0] * inner.shape[1]


def test_a_soft_edge_on_a_dark_ground_is_no_lighter_than_the_outline() -> None:
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop())
    outline = torch.tensor(OUTLINE, dtype=torch.float32)
    for t in range(FRAMES):
        edge = _on_ground(cleaned[t])[EDGE]
        assert float((edge - outline).max()) <= 1.0
        assert 0.3 <= float(cleaned[t][EDGE][..., 3].mean()) <= 0.7
        assert receipt["frames"][t]["edgePixelsFromColor"] >= 60


PALE = (250, 230, 230)
FRINGE = (slice(26, 37), 72)


def _with_pale_rim(batch: torch.Tensor) -> torch.Tensor:
    """A pale highlight just inside the body's right outline (within light_levels of the white ground) and, past the
    outline, the light fringe a video draws there: a blend of the white with that highlight, which the matte drops."""
    for t in range(FRAMES):
        pixels = batch[t, ..., :3] * 255.0
        _box(pixels, slice(26, 37), slice(66, 70), PALE)
        pixels[FRINGE] = 0.4 * 255.0 + 0.6 * torch.tensor(PALE, dtype=torch.float32)
        batch[t, ..., :3] = pixels / 255.0
    return batch


def test_a_light_fringe_past_the_outline_is_no_blend_of_a_colour_near_the_ground() -> None:
    """The cloth visitor's walk on white (2 December 2026): a fringe just past her hair's outline came out opaque and
    near-white, its alpha read from colour against a pale highlight a few pixels in, within light_levels of the white;
    a colour that near the ground explains anything near it as opaque. Its blend with the outline is what it is."""
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_with_pale_rim))
    for t in range(FRAMES):
        assert float(cleaned[t][FRINGE][..., 3].max()) < 0.2
        assert float(cleaned[t][26:37, 66:70][..., 3].min()) == 1.0


def test_leaves_the_subject_itself_as_it_was() -> None:
    source = _loop()
    cleaned, _ = cleaner_module.clean_loop_cutout(source)
    body = (slice(40, 56), slice(38, 54))
    for t in range(FRAMES):
        assert torch.equal(cleaned[t][body], source[t][body])


GLOVE = (slice(30, 38), slice(72, 82))


def _with_glove(batch: torch.Tensor) -> torch.Tensor:
    """A white glove on the white ground beside the body's right outline, no outline of its own between it and the
    ground: the matte holds it whole in every frame, and its colour is the ground's."""
    batch[:, GLOVE[0], GLOVE[1], 3] = 1.0
    return batch


def test_names_each_region_it_clears_that_the_matte_held_whole(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING", logger=cleaner_module.__name__):
        cleaned, receipt = cleaner_module.clean_loop_cutout(_loop(edit=_with_glove))
    for t in range(FRAMES):
        assert float(cleaned[t][GLOVE][..., 3].max()) == 0.0  # the colour cannot tell it from the ground
        regions = {tuple(region["box"]): region for region in receipt["frames"][t]["heldClearedRegions"]}
        assert regions[(72, 30, 82, 38)] == {"rule": "outside", "pixels": 80, "box": [72, 30, 82, 38]}
        assert regions[(58, 44, 72, 52)]["rule"] == "outside"  # the pocket the matte keeps, said the same way
        gap = regions.get((24, 60, 34, 70))
        assert (gap is not None) == (t in (1, 4))  # the gap the matte holds in two frames, cleared by its track
        assert gap is None or gap["rule"] == "islandCleared"
        assert receipt["frames"][t]["heldClearedPixels"] == sum(r["pixels"] for r in regions.values())
    assert receipt["summary"]["heldClearedFrames"] == FRAMES
    assert receipt["summary"]["heldClearedRegions"] == 2 * FRAMES + 2
    assert receipt["settings"]["minimumHeldAlpha"] == cleaner_module._HELD_WHOLE
    warnings = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert len(warnings) == 1, "one line a run, not one a frame"
    assert "the matte held whole" in warnings[0]
    assert "14 regions in 6 of 6 frames" in warnings[0]
    assert "frame 0: outside, 112 pixels at x 58-71, y 44-51" in warnings[0]


def test_says_nothing_when_it_clears_nothing_the_matte_held(caplog: pytest.LogCaptureFixture) -> None:
    def honest(batch: torch.Tensor) -> torch.Tensor:
        batch[:, SLOT[0], SLOT[1], 3] = 0.0
        batch[:, GAP[0], GAP[1], 3] = 0.0
        return batch

    with caplog.at_level("WARNING", logger=cleaner_module.__name__):
        _, receipt = cleaner_module.clean_loop_cutout(_loop(edit=honest))
    assert all(frame["heldClearedRegions"] == [] for frame in receipt["frames"])
    assert all(frame["heldClearedPixels"] == 0 for frame in receipt["frames"])
    assert receipt["summary"]["heldClearedRegions"] == 0
    assert not [record for record in caplog.records if record.levelname == "WARNING"]


def test_receipt_names_the_background_and_its_settings() -> None:
    _, receipt = cleaner_module.clean_loop_cutout(_loop())
    assert receipt["schema"] == "lf.clean_loop_cutout.receipt.v1"
    assert receipt["frameCount"] == FRAMES
    assert receipt["size"] == {"width": SIZE, "height": SIZE}
    first = receipt["frames"][0]["background"]
    assert first["color"] == "#ffffff"
    assert first["source"] == "border_median"
    assert first["plainShare"] == 1.0
    assert receipt["settings"]["tolerance"] == 8
    assert receipt["summary"]["islandTracks"] >= 2
    assert receipt["summary"]["islandTracksKept"] >= 1
    assert receipt["summary"]["haloAfter"] <= receipt["summary"]["haloBefore"]
    _, given = cleaner_module.clean_loop_cutout(_loop(), background_color="#FFFFFF")
    assert given["frames"][0]["background"]["source"] == "given"


def test_each_island_track_names_its_ring_its_wall_and_its_colour() -> None:
    def lit(batch: torch.Tensor) -> torch.Tensor:
        batch[..., :3][:, 12:18, 30:40] = 1.0  # a white highlight inside the light frill, its shading around it
        return batch

    _, receipt = cleaner_module.clean_loop_cutout(_loop(edit=lit))
    tracks = {tuple(track["box"]): track for track in receipt["tracks"]}
    garment = tracks[(24, 26, 34, 36)]  # ringed by its outline, ten pixels in from the outside at the left
    assert garment["ringLight"] == 0.0
    assert 9.0 <= garment["wall"] <= 11.0
    assert garment["apart"] == 0.0
    highlight = tracks[(30, 12, 40, 18)]  # ringed by the frill's light fill, under its outline at the top
    assert highlight["ringLight"] == 1.0
    assert 4.0 <= highlight["wall"] <= 6.0
    assert highlight["apart"] == 0.0


def test_refuses_a_border_that_is_not_one_plain_colour() -> None:
    def paint(batch: torch.Tensor) -> torch.Tensor:
        batch[2, :, :40, :3] = torch.tensor([0.9, 0.1, 0.1])
        return batch

    with pytest.raises(ValueError, match="frame 2: its border is not one plain colour"):
        cleaner_module.clean_loop_cutout(_loop(edit=paint))


def test_refuses_an_empty_figure() -> None:
    def empty(batch: torch.Tensor) -> torch.Tensor:
        batch[..., :3] = 1.0
        batch[..., 3] = 0.0
        return batch

    with pytest.raises(ValueError, match="frame 0: nothing of the subject is left"):
        cleaner_module.clean_loop_cutout(_loop(edit=empty))


def test_refuses_a_matte_that_holds_the_background() -> None:
    def everything(batch: torch.Tensor) -> torch.Tensor:
        batch[4, ..., 3] = 1.0
        return batch

    with pytest.raises(ValueError, match="frame 4: the matte holds .* cannot be decided"):
        cleaner_module.clean_loop_cutout(_loop(edit=everything))


@pytest.mark.parametrize(
    "image, settings, message",
    [
        (lambda: _loop()[..., :3], {}, "must be RGBA"),
        (lambda: [_loop()[:1], _loop()[:1, :80]], {}, "share one size"),
        (_loop, {"tolerance": 0}, "tolerance"),
        (_loop, {"light_levels": 4}, "light_levels"),
        (_loop, {"island_hold": 1.5}, "island_hold"),
        (_loop, {"temporal_radius": 2.5}, "temporal_radius"),
        (_loop, {"background_color": "#12"}, "background_color"),
    ],
)
def test_refuses_incoherent_inputs(image, settings, message) -> None:
    with pytest.raises(ValueError, match=message):
        cleaner_module.clean_loop_cutout(image(), **settings)


def test_node_declares_its_contract_and_previews_its_frames(monkeypatch: pytest.MonkeyPatch, heard) -> None:
    monkeypatch.setattr(
        generated_preview, "cache_generated_preview", lambda image: SimpleNamespace(url="/view?n=0")
    )
    schema = cleaner_module.LF_CleanLoopCutout.INPUT_TYPES()
    assert list(schema["required"]) == [
        "image",
        "tolerance",
        "light_levels",
        "temporal_radius",
        "island_hold",
        "loop",
        "background_color",
    ]
    assert schema["optional"]["ui_widget"][0] == "LF_MASONRY"
    assert schema["hidden"] == {
        "unique_id": ("UNIQUE_ID",), "prompt": ("PROMPT",), "extra_pnginfo": ("EXTRA_PNGINFO",)}
    node = cleaner_module.LF_CleanLoopCutout
    assert node.INPUT_IS_LIST is True and node.OUTPUT_NODE is True
    assert tuple(node.RETURN_TYPES) == ("IMAGE", "JSON", "IMAGE")
    assert tuple(node.RETURN_NAMES) == ("image", "receipt", "image_list")
    assert tuple(node.OUTPUT_IS_LIST) == (False, False, True)
    assert cleaner_module.NODE_CLASS_MAPPINGS == {"LF_CleanLoopCutout": node}

    response = run_node(
        node,
        image=[_loop()],
        tolerance=[8],
        light_levels=[48],
        temporal_radius=[2],
        island_hold=[0.5],
        loop=[True],
        background_color=[""],
        node_id="clean-7",
    )
    cleaned, receipt, frames = response["result"]
    assert cleaned.shape == (FRAMES, SIZE, SIZE, 4)
    assert len(frames) == FRAMES and torch.equal(torch.cat(frames, dim=0), cleaned)
    payload = response["ui"]["lf_output"][0]
    assert payload["receipt"] is receipt
    assert payload["preview"]["displayedFrameCount"] == FRAMES
    assert heard == [("lf-cleanloopcutout", {**payload, "node": "clean-7"})]


KEY = (0, 177, 64)
SPECK = (slice(74, 77), slice(40, 43))


def _keyed(batch: torch.Tensor) -> torch.Tensor:
    """The figure shot on a saturated key colour instead of white: the ground, the pocket and the enclosed gap are
    the key, the garment stays white, the soft left edge blends the outline into the key, and a three-pixel speck
    of the key sits inside the body. The matte holds the gap and the speck in every frame."""
    key = torch.tensor(KEY, dtype=torch.float32) / 255.0
    for t in range(FRAMES):
        rgb = batch[t, ..., :3]
        white = (rgb == 1.0).all(dim=-1)
        white[GARMENT] = False
        rgb[white] = key
        rgb[EDGE] = (torch.tensor(OUTLINE, dtype=torch.float32) / 255.0 + key) / 2.0
        rgb[SPECK] = key
        batch[t, ..., 3][GAP] = 1.0
    return batch


def test_on_a_key_ground_an_enclosed_patch_of_the_key_is_cleared_whatever_the_matte_held() -> None:
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop(edit=_keyed))
    assert receipt["frames"][0]["background"]["color"] == "#00b140"
    assert receipt["frames"][0]["background"]["key"] is True
    for t in range(FRAMES):
        assert float(cleaned[t][GAP][..., 3].max()) == 0.0
        assert float(cleaned[t][SPECK][..., 3].max()) == 0.0
        assert float(cleaned[t][SLOT][..., 3].max()) == 0.0
        garment = cleaned[t][GARMENT]
        assert float(garment[..., 3].min()) == 1.0
        assert float(garment[..., :3].min()) == 1.0


def test_on_a_key_ground_the_soft_edge_keeps_no_key_colour() -> None:
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_keyed))
    outline = torch.tensor(OUTLINE, dtype=torch.float32)
    for t in range(FRAMES):
        edge = cleaned[t][EDGE]
        assert 0.3 <= float(edge[..., 3].mean()) <= 0.7
        assert float((edge[..., :3] * 255.0 - outline).abs().max()) <= 2.0


def test_a_plain_light_ground_is_not_a_key() -> None:
    _, receipt = cleaner_module.clean_loop_cutout(_loop())
    assert receipt["frames"][0]["background"]["key"] is False


SPILL = (slice(24, 40), slice(72, 75))


def _spilled(batch: torch.Tensor) -> torch.Tensor:
    """The keyed figure with a video's colour bleed: a three-pixel band of greyed key outside the body's right
    outline, too far from the key for the outside flood, which the matte holds at a third."""
    batch = _keyed(batch)
    bleed = (torch.tensor(KEY, dtype=torch.float32) * 0.6 + 120.0 * 0.4) / 255.0
    for t in range(FRAMES):
        batch[t, ..., :3][SPILL] = bleed
        batch[t, ..., 3][SPILL] = 0.3
    return batch


def test_on_a_key_ground_a_colour_bleed_at_the_edge_keeps_no_key_colour() -> None:
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_spilled))
    for t in range(FRAMES):
        spill = cleaned[t][SPILL]
        alpha, rgb = spill[..., 3], spill[..., :3] * 255.0
        green = rgb[..., 1] - torch.maximum(rgb[..., 0], rgb[..., 2])
        assert float(alpha.mean()) <= 0.5
        shown = green[alpha > 0.05]
        assert shown.numel() == 0 or float(shown.max()) <= 24.0


def _bled_gap(batch: torch.Tensor) -> torch.Tensor:
    """The keyed figure whose enclosed gap shows the key greyed by a video's bleed (no pixel of it near the key
    itself), which the matte holds at a third."""
    batch = _keyed(batch)
    bleed = (torch.tensor(KEY, dtype=torch.float32) * 0.8 + 120.0 * 0.2) / 255.0
    for t in range(FRAMES):
        batch[t, ..., :3][GAP] = bleed
        batch[t, ..., 3][GAP] = 0.3
    return batch


def test_on_a_key_ground_an_enclosed_bleed_of_the_key_is_cleared() -> None:
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_bled_gap))
    for t in range(FRAMES):
        gap = cleaned[t][GAP]
        alpha, rgb = gap[..., 3], gap[..., :3] * 255.0
        green = rgb[..., 1] - torch.maximum(rgb[..., 0], rgb[..., 2])
        assert float(alpha.mean()) <= 0.2
        shown = green[alpha > 0.05]
        assert shown.numel() == 0 or float(shown.max()) <= 24.0


TINT = (slice(24, 40), slice(66, 70))


def _tinted(batch: torch.Tensor) -> torch.Tensor:
    """The keyed figure with the key's bleed reaching a few pixels inside the body's right outline: a dark colour
    leaning the key's way, which the matte holds whole."""
    batch = _keyed(batch)
    tint = (torch.tensor(OUTLINE, dtype=torch.float32) * 0.6 + torch.tensor(KEY, dtype=torch.float32) * 0.4) / 255.0
    for t in range(FRAMES):
        batch[t, ..., :3][TINT] = tint
    return batch


def test_on_a_key_ground_the_key_bleeding_inside_the_edge_is_taken_out() -> None:
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_tinted))
    for t in range(FRAMES):
        tint = cleaned[t][TINT]
        rgb = tint[..., :3] * 255.0
        green = rgb[..., 1] - torch.maximum(rgb[..., 0], rgb[..., 2])
        assert float(tint[..., 3].min()) == 1.0
        assert float(green.max()) <= 24.0


TEAL = (40, 200, 210)
LEAF = (60, 220, 90)
PATCH = (slice(58, 75), slice(44, 72))


def _patched(colour: tuple[int, int, int]):
    """The keyed figure with a garment of COLOUR over the body's lower right, through its outline, so it meets the
    key directly on its right; the matte holds it, as a background remover does, at a soft 0.97."""

    def edit(batch: torch.Tensor) -> torch.Tensor:
        batch = _keyed(batch)
        for t in range(FRAMES):
            batch[t, ..., :3][PATCH] = torch.tensor(colour, dtype=torch.float32) / 255.0
            batch[t, ..., 3][PATCH] = 0.97
        return batch

    return edit


@pytest.mark.parametrize("colour", [TEAL, LEAF], ids=["teal", "a-garment-of-the-keys-hue"])
def test_on_a_key_ground_a_colour_of_its_own_beside_the_key_keeps_its_alpha_and_its_colour(colour) -> None:
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_patched(colour)))
    own = torch.tensor(colour, dtype=torch.float32)
    for t in range(FRAMES):
        inside = cleaned[t][PATCH][:, : -cleaner_module._EDGE_RADIUS - 1]  # past the edge band against the key
        assert float(inside[..., 3].min()) == 1.0
        assert float((inside[..., :3] * 255.0 - own).abs().max()) <= 2.0


EYE = (slice(44, 52), slice(26, 36))


def _eyed(batch: torch.Tensor) -> torch.Tensor:
    """The figure with a teal iris inside the body, ringed by the outline, which the matte drops in the last half of
    the loop's frames: a background remover reading a colour that leans the key's way as the ground."""
    for t in range(FRAMES):
        batch[t, ..., :3][42:54, 24:38] = torch.tensor(OUTLINE, dtype=torch.float32) / 255.0
        batch[t, ..., :3][EYE] = torch.tensor(TEAL, dtype=torch.float32) / 255.0
        if t >= FRAMES // 2:
            batch[t, ..., 3][EYE] = 0.1
    return batch


@pytest.mark.parametrize("ground", ["white", "key"])
def test_a_colour_of_its_own_the_matte_drops_inside_the_subject_stays_opaque(ground) -> None:
    edit = _eyed if ground == "white" else (lambda batch: _eyed(_keyed(batch)))
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop(edit=edit))
    teal = torch.tensor(TEAL, dtype=torch.float32)
    for t in range(FRAMES):
        eye = cleaned[t][EYE]
        assert float(eye[..., 3].min()) == 1.0, f"frame {t}"
        assert float((eye[..., :3] * 255.0 - teal).abs().max()) <= 2.0, f"frame {t}"
        if t >= FRAMES // 2:
            assert receipt["frames"][t]["holesFilledPixels"] >= 8 * 10


IRIS = (30, 120, 90)
MID_GREEN = (40, 160, 110)
WIDE_EYE = (slice(42, 52), slice(24, 38))
MID = (slice(45, 49), slice(28, 34))


def _green_eyed(batch: torch.Tensor) -> torch.Tensor:
    """The keyed figure with a green iris ringed by the outline, a patch of a lighter green inside it within
    light_levels of the key and leaning its way (as an iris's own shading does), which the matte drops whole in the
    last half of the loop's frames."""
    batch = _keyed(batch)
    for t in range(FRAMES):
        batch[t, ..., :3][40:54, 22:40] = torch.tensor(OUTLINE, dtype=torch.float32) / 255.0
        batch[t, ..., :3][WIDE_EYE] = torch.tensor(IRIS, dtype=torch.float32) / 255.0
        batch[t, ..., :3][MID] = torch.tensor(MID_GREEN, dtype=torch.float32) / 255.0
        if t >= FRAMES // 2:
            batch[t, ..., 3][WIDE_EYE] = 0.1
    return batch


def test_on_a_key_ground_an_iris_whose_shading_leans_the_keys_way_stays_opaque() -> None:
    maps: list = []
    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=_green_eyed), class_maps=maps)
    for t in range(FRAMES):
        eye = cleaned[t][WIDE_EYE]
        assert float(eye[..., 3].min()) == 1.0, f"frame {t}: {cleaner_module.CLASS_NAMES[int(maps[t][MID].max())]}"


NEAR_KEY = (12, 165, 78)
GLINT = (slice(46, 49), slice(29, 33))


def test_on_a_key_ground_a_speck_of_an_iris_near_the_key_the_matte_holds_stays_opaque() -> None:
    """A few pixels of an iris's shading a little past the key's tolerance, closed off from the ground: the edge band
    reads them as a blend of the key with the outline beside it, which would show the ground through for a frame."""

    def glinted(batch: torch.Tensor) -> torch.Tensor:
        batch = _green_eyed(batch)
        for t in range(FRAMES):
            batch[t, ..., :3][GLINT] = torch.tensor(NEAR_KEY, dtype=torch.float32) / 255.0
            batch[t, ..., 3][WIDE_EYE] = 1.0
        return batch

    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=glinted))
    for t in range(FRAMES):
        assert float(cleaned[t][WIDE_EYE][..., 3].min()) == 1.0, f"frame {t}"


def test_a_hole_the_matte_drops_that_shows_the_ground_stays_clear() -> None:
    def holed(batch: torch.Tensor) -> torch.Tensor:
        batch = _keyed(batch)
        key = torch.tensor(KEY, dtype=torch.float32) / 255.0
        for t in range(FRAMES):
            batch[t, ..., :3][EYE] = key
            batch[t, ..., 3][EYE] = 0.0
        return batch

    cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=holed))
    for t in range(FRAMES):
        assert float(cleaned[t][EYE][..., 3].max()) == 0.0


def test_class_maps_name_the_rule_that_decided_each_pixel() -> None:
    maps: list = []
    cleaned, receipt = cleaner_module.clean_loop_cutout(_loop(edit=_eyed), class_maps=maps)
    assert len(maps) == FRAMES
    names = cleaner_module.CLASS_NAMES
    for t, classes in enumerate(maps):
        assert classes.shape == (SIZE, SIZE) and classes.dtype.name == "uint8"
        assert names[int(classes[2, 2])] == "outside"
        assert {names[int(c)] for c in classes[SLOT].ravel()} == {"outside"}
        assert {names[int(c)] for c in classes[GAP].ravel()} == {"islandCleared"}
        assert names[int(classes[46, 40])] == "subject"
        counts = receipt["frames"][t]
        assert int((classes == names.index("holeFilled")).sum()) == counts["holesFilledPixels"]
        assert int((classes == names.index("outside")).sum()) == counts["outsidePixels"]
        if t >= FRAMES // 2:
            assert {names[int(c)] for c in classes[EYE].ravel()} == {"holeFilled"}
    assert cleaned.shape[0] == FRAMES


def test_inside_the_subject_the_mattes_soft_values_are_opaque() -> None:
    def soft(batch: torch.Tensor) -> torch.Tensor:
        batch[..., 3][batch[..., 3] == 1.0] = 0.97
        return batch

    for edit in (soft, lambda batch: soft(_keyed(batch))):
        cleaned, _ = cleaner_module.clean_loop_cutout(_loop(edit=edit))
        body = (slice(40, 56), slice(38, 54))
        for t in range(FRAMES):
            assert float(cleaned[t][body][..., 3].min()) == 1.0
            assert torch.allclose(cleaned[t][body][..., :3], torch.tensor(BODY, dtype=torch.float32) / 255.0)
