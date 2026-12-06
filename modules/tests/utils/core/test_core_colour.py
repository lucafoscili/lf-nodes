"""The core's colour: Rec. 709 luma, sRGB's transfer both ways, CIE XYZ and Lab under D65, the normal texel codec."""
from __future__ import annotations

from pathlib import Path
import re

import numpy as np
import pytest

from modules.utils.core import colour

MODULES = Path(colour.__file__).resolve().parents[2]
# A Python line writing a number of the core's colour as its own: Rec. 709's red or green weight, sRGB's thresholds,
# scales or XYZ's first entry, or D65's X; a longer number that only begins alike is not one.
COPY = re.compile(r"(^|[^0-9.])(0?\.2126|0?\.7152|0?\.04045|0?\.0031308|12\.92|1\.055|0?\.4124564|0?\.95047)([^0-9]|$)")


def colour_copies(root: Path) -> list[str]:
    """The Python files under ``root``, the core and the tests aside, writing a number of the core's colour."""
    found = []
    for path in sorted(root.rglob("*.py")):
        parts = path.relative_to(root).parts
        if parts[0] == "tests" or parts[:2] == ("utils", "core"):
            continue
        if any(COPY.search(line) for line in path.read_text(encoding="utf-8-sig").splitlines()):
            found.append(path.relative_to(root).as_posix())
    return found


def test_no_module_writes_the_cores_colour_numbers_of_its_own() -> None:
    # tone, the LUT's highlights, the patch probe, the palette's OKLab, the intrinsic layers and the region colour
    # stats wrote them until the core took them
    assert colour_copies(MODULES) == []


def test_a_copy_is_found_and_a_longer_number_is_not(tmp_path: Path) -> None:
    lines = {"weights": "y = 0.2126 * r + 0.7152 * g + 0.0722 * b",
             "short": "x = np.where(x <= .0031308, 12.92*x, 1.055*x**(1/2.4)-.055)",
             "white": "white = (0.95047, 1.0, 1.08883)",
             "longer": "size = 312.925; edge = 0.040451; scale = 0.21265",
             "reading": "from ...core.colour import luma, linear_light"}
    for name, line in lines.items():
        (tmp_path / f"{name}.py").write_text(line + "\n", encoding="utf-8")
    assert colour_copies(tmp_path) == ["short.py", "weights.py", "white.py"]


def test_luma_weighs_rec_709_and_keeps_a_pictures_precision() -> None:
    assert colour.LUMA == (0.2126, 0.7152, 0.0722)
    assert sum(colour.LUMA) == pytest.approx(1.0, abs=1e-12)
    picture = np.array([[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [0.5, 0.5, 0.5]]], np.float32)
    values = colour.luma(picture)
    assert values.dtype == np.float32 and values.shape == (1, 4)
    assert values[0].tolist() == pytest.approx([0.2126, 0.7152, 0.0722, 0.5], abs=1e-6)
    assert float(colour.luma([0.2, 0.4, 0.6])) == pytest.approx(0.2126 * 0.2 + 0.7152 * 0.4 + 0.0722 * 0.6)


def test_every_byte_survives_decoding_and_encoding_again() -> None:
    codes = np.arange(256) / 255
    assert np.array_equal(np.round(colour.encoded(colour.linear_light(codes)) * 255), np.arange(256))
    assert float(colour.linear_light(0.5)) == pytest.approx(0.214041, abs=1e-6)
    assert float(colour.encoded(0.18)) == pytest.approx(0.461356, abs=1e-6)
    assert float(colour.linear_light(1.0)) == 1.0
    assert float(colour.encoded(1.0)) == pytest.approx(1.0, abs=1e-15)  # 1.055 - 0.055 in floats


def test_the_transfers_segments_meet_and_a_value_off_either_end_says_nothing() -> None:
    edge = colour.SRGB_LINEAR_EDGE
    assert edge == colour.SRGB_LINEAR_THRESHOLD / colour.SRGB_LINEAR_SCALE
    assert float(colour.encoded(np.nextafter(edge, 1))) == pytest.approx(colour.SRGB_LINEAR_THRESHOLD, abs=1e-6)
    with np.errstate(all="raise"):  # the power segment is never taken below its edge, so no NaN is warned
        assert colour.linear_light([-0.5, 2.0]).tolist()[0] == -0.5 / colour.SRGB_LINEAR_SCALE
        assert np.allclose(colour.encoded([-0.5, 2.0]), [0.0, 1.0], rtol=0, atol=1e-15)
        unclamped = colour.encoded([-0.5, 2.0], clamp=False).tolist()
    assert unclamped[0] == -0.5 * colour.SRGB_LINEAR_SCALE
    assert unclamped[1] > 1.0


def test_the_transfer_keeps_a_pictures_precision() -> None:
    half = np.full(3, 0.5, np.float32)
    assert (colour.linear_light(half).dtype, colour.encoded(half).dtype) == (np.float32, np.float32)


def test_lab_reads_the_whites_and_primaries_as_cie_does() -> None:
    lab = colour.lab(np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0], [1.0, 0.0, 0.0], [0.18, 0.18, 0.18]]))
    assert lab[0].tolist() == pytest.approx([0.0, 0.0, 0.0], abs=1e-9)
    assert lab[1].tolist() == pytest.approx([100.0, 0.0, 0.0], abs=1e-3)
    assert lab[2].tolist() == pytest.approx([53.2408, 80.0925, 67.2032], abs=1e-3)  # sRGB's red, D65
    assert lab[3, 0] == pytest.approx(49.4961, abs=1e-3)  # middle grey's L*
    assert colour.xyz([1.0, 1.0, 1.0]).tolist() == pytest.approx(colour.D65_WHITE.tolist(), abs=1e-4)


def test_lab_goes_back_to_the_same_light() -> None:
    rng = np.random.default_rng(7)
    linear = rng.random((4, 5, 3))
    assert np.allclose(colour.linear_from_lab(colour.lab(linear)), linear, rtol=0, atol=1e-12)
    dark = np.full(3, 1e-4)  # below Lab's knee: its linear segment both ways
    assert np.allclose(colour.linear_from_lab(colour.lab(dark)), dark, rtol=0, atol=1e-15)


def test_a_normal_texel_reads_minus_one_to_one_and_writes_back_its_byte() -> None:
    codes = np.arange(256, dtype=np.uint8)
    normals = colour.normal_from_texel(codes)
    assert normals[0] == -1.0 and normals[255] == 1.0
    assert normals.dtype == np.float64
    assert np.array_equal(colour.texel_from_normal(normals), codes)
    written = colour.texel_from_normal([[-1.5, 0.0, 2.0]])
    assert written.dtype == np.uint8 and written.tolist() == [[0, 128, 255]]
