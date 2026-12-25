"""Tone readers on synthetic images: Grade split, Luma ratio map, Tone profile, Region reads and Intrinsic layers."""
import json
import sys
import types

import numpy as np
import pytest
import torch

from modules.nodes.analytics import intrinsic_layers as intrinsic_module
from modules.nodes.analytics.grade_split import LF_GradeSplit
from modules.nodes.analytics.luma_ratio_map import LF_LumaRatioMap
from modules.nodes.analytics.region_reads import LF_RegionReads
from modules.nodes.analytics.tone_profile import LF_ToneProfile
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node
from modules.utils.helpers.tone import parse_reads
from modules.utils.helpers.torch import intrinsic_layers as intrinsic_helper
from modules.utils.helpers.ui import generated_preview


@pytest.fixture(autouse=True)
def preview_root(monkeypatch, tmp_path):
    monkeypatch.setattr(generated_preview, "preview_cache_base", lambda: str(tmp_path / "input"))


def _scene(height=96, width=128, seed=3):
    generator = torch.Generator().manual_seed(seed)
    return torch.rand(1, height, width, 3, generator=generator) * 0.8 + 0.1


def _regions(masks, ids):
    """An lf.text-region-masks.v1 set for disjoint [R,H,W] masks."""
    rows = [{"id": name, "prompt": name, "priority": index} for index, name in enumerate(ids)]
    records = [{"id": name, "area": int(mask.sum()), "raw_area": int(mask.sum()), "empty": int(mask.sum()) == 0,
                "overlap_lost": []} for name, mask in zip(ids, masks)]
    height, width = masks.shape[-2:]
    return masks.float(), {"schema": "lf.text-region-masks.v1", "source_size": [width, height], "image_count": 1,
                           "ordering": "image-major", "regions": rows,
                           "mask_sets": [{"image_index": 0, "regions": records}]}


def _square(height, width, top, left, side):
    mask = torch.zeros(height, width, dtype=torch.bool)
    mask[top:top + side, left:left + side] = True
    return mask


def test_grade_split_schema_is_published_api():
    types_ = LF_GradeSplit.INPUT_TYPES()
    assert list(types_["required"]) == ["before", "after", "lut_size", "local_size", "local_sigma", "fine_sigma",
                                        "coarse_sigma"]
    assert tuple(LF_GradeSplit.RETURN_NAMES) == ("report", "change", "left")
    assert tuple(LF_GradeSplit.RETURN_TYPES) == ("JSON", "IMAGE", "IMAGE")


def test_a_pure_grade_is_explained_by_the_lookup_and_a_light_gradient_is_not():
    before = _scene()
    graded = before ** 0.8
    response = run_node(LF_GradeSplit, before=before, after=graded)
    report, change, left = response["result"]
    assert report["schema"] == "lf.grade-split.v1"
    assert report["explained"]["grade"] > 0.97
    assert change.shape == left.shape == (1, 96, 128, 3)
    assert [row["after"] > row["before"] for row in report["tone_curve"]] == [True] * len(report["tone_curve"])
    assert response["ui"]["lf_output"][0]["report"] is report
    json.dumps(report, allow_nan=False)

    ramp = torch.linspace(0.6, 1.4, 128).view(1, 1, 128, 1)
    lit = (before * ramp).clamp(0, 1)
    report = run_node(LF_GradeSplit, before=before, after=lit)["result"][0]
    assert report["explained"]["grade"] < 0.85
    assert report["left_bands"]["coarse"] > report["left_bands"]["fine"]


def test_grade_split_refuses_unregistered_or_identical_frames():
    before = _scene()
    with pytest.raises(ValueError, match="registered renders of the same size"):
        run_node(LF_GradeSplit, before=before, after=_scene(height=64))
    with pytest.raises(ValueError, match="identical"):
        run_node(LF_GradeSplit, before=before, after=before.clone())


def test_ratio_map_reports_a_lift_inside_and_outside_a_mask():
    before = torch.full((1, 64, 64, 3), 0.2)
    after = before.clone()
    after[:, :, :32] *= 1.5
    mask = torch.zeros(1, 64, 64)
    mask[:, :, :32] = 1
    report, picture = run_node(LF_LumaRatioMap, before=before, after=after, mask=mask, sigma=0.0)["result"]
    band = next(row for row in report["bands"] if row["band"][0] <= 0.2 < row["band"][1])
    assert band["ratio_inside"] == pytest.approx(1.5, rel=1e-4)
    assert band["ratio"] == pytest.approx(1.0, abs=1e-6)
    assert 1.0 < band["ratio_frame"] < 1.5
    assert band["share"] == pytest.approx(1.0)
    assert picture.shape == (1, 64, 64, 3)
    assert float(picture[0, 0, 0, 0]) > 0.7 and float(picture[0, 0, 63, 0]) == pytest.approx(0.5)
    with pytest.raises(ValueError, match="strictly increasing"):
        run_node(LF_LumaRatioMap, before=before, after=after, band_edges="0.5,0.1")


def test_tone_profile_reads_each_region_and_its_curve_against_a_reference():
    image = torch.full((1, 40, 40, 3), 0.25)
    image[:, :20] = 0.75
    masks, metadata = _regions(torch.stack([_square(40, 40, 0, 0, 20) | _square(40, 40, 0, 20, 20),
                                            _square(40, 40, 20, 0, 20)]), ["top", "bottom_left"])
    report = run_node(LF_ToneProfile, image=image, masks=masks, metadata=metadata)["result"][0]
    assert report["schema"] == "lf.tone-profile.v1"
    assert report["regions"]["top"]["mean"] == pytest.approx(0.75)
    assert report["regions"]["bottom_left"]["mean"] == pytest.approx(0.25)
    assert report["regions"]["frame"]["n"] == 1600
    brighter = (image * 1.2).clamp(0, 1)
    against = run_node(LF_ToneProfile, image=brighter, masks=masks, metadata=metadata,
                       reference=report)["result"][0]["against_reference"]
    assert against["bottom_left"]["mean_ratio"] == pytest.approx(1.2, rel=1e-4)
    small = run_node(LF_ToneProfile, image=image, masks=masks, metadata=metadata, min_pixels=500)["result"][0]
    assert "warning" in small["regions"]["bottom_left"]
    with pytest.raises(ValueError, match="come together"):
        run_node(LF_ToneProfile, image=image, masks=masks)


def test_region_reads_compare_a_region_with_its_ring_and_its_outline_with_its_interior():
    image = torch.full((1, 120, 120, 3), 0.2)
    face = _square(120, 120, 40, 40, 40)
    image[0, face] = 0.6
    image[0, 40:44, 40:80] = 0.9  # a bright rim along the face's top edge
    masks, metadata = _regions(face[None], ["face"])
    reads = "lift: face / ring(face)\nrim: edge(face) & top / inside(face)"
    top, top_meta = _regions(_square(120, 120, 40, 40, 40)[None] & (torch.arange(120)[None, :, None] < 44),
                             ["top"])
    response = run_node(LF_RegionReads, image=image, masks=masks, metadata=metadata, masks_2=top,
                        metadata_2=top_meta, reads=reads, edge_px=4, inside_px=4, min_pixels=100)
    report, preview, previews = response["result"]
    lift, rim = report["reads"]
    assert lift["luma_ratio"] > 2.5
    assert rim["a"]["luma"] == pytest.approx(0.9, rel=1e-3)
    assert rim["luma_ratio"] == pytest.approx(1.5, rel=1e-3)
    assert len(previews) == 2 and preview.shape[0] == 2
    json.dumps(report, allow_nan=False)


def test_region_reads_take_a_facing_map_and_fail_loud_on_bad_lines():
    image = torch.full((1, 32, 32, 3), 0.5)
    image[:, :, :8] = 0.25
    facing = torch.ones(1, 32, 32, 3)
    facing[:, :, :8] = 0.1
    masks, metadata = _regions(torch.ones(1, 32, 32, dtype=torch.bool), ["skin"])
    report = run_node(LF_RegionReads, image=image, masks=masks, metadata=metadata, facing=facing,
                      reads="skin & facing<0.3 / skin & facing>0.7")["result"][0]
    assert report["reads"][0]["luma_ratio"] == pytest.approx(0.5, rel=1e-4)
    with pytest.raises(ValueError, match="facing map"):
        run_node(LF_RegionReads, image=image, masks=masks, metadata=metadata, reads="facing<0.3 / skin")
    with pytest.raises(ValueError, match="no region named 'hair'"):
        run_node(LF_RegionReads, image=image, masks=masks, metadata=metadata, reads="hair / skin")
    with pytest.raises(ValueError, match="exactly one"):
        parse_reads("a / b / c")
    with pytest.raises(ValueError, match="alternate"):
        parse_reads("a & / b")


def test_intrinsic_releases_need_all_five_stages(tmp_path):
    complete, partial = tmp_path / "complete", tmp_path / "partial"
    complete.mkdir()
    partial.mkdir()
    for stage in range(5):
        (complete / f"stage_{stage}_v21.pt").write_bytes(b"")
    (partial / "stage_0.pt").write_bytes(b"")
    assert intrinsic_helper.available_releases([str(complete), str(partial)]) == ["v21"]
    assert intrinsic_helper.available_releases([str(partial)]) == ["none found"]
    with pytest.raises(FileNotFoundError, match="stage_0..stage_4"):
        intrinsic_helper.stage_paths("v2", [str(partial)])


@pytest.mark.parametrize("release", ["../v21", "v21/../../x", "..", "", "a/b", "C:", None])
def test_an_intrinsic_release_is_one_name_and_never_a_path(tmp_path, release):
    complete = tmp_path / "models" / "intrinsic"
    complete.mkdir(parents=True)
    for stage in range(5):
        (tmp_path / "models" / f"stage_{stage}_x.pt").write_bytes(b"")
    with pytest.raises(ValueError, match=r"^release: .* is not a release name"):
        intrinsic_helper.stage_paths(release, [str(complete)])


def test_intrinsic_layers_come_back_at_the_source_size(monkeypatch):
    calls = {}

    def run_pipeline(models, image, resize_conf, base_size, device):
        calls.update(models=models, shape=image.shape, resize_conf=resize_conf, device=device)
        small = np.full((32, 48, 3), 0.25, np.float32)
        return {"image": small, "hr_alb": small, "dif_shd": small[..., 0] * 2, "residual": small - 0.25,
                "lin_img": small}

    pipeline = types.ModuleType("intrinsic.pipeline")
    pipeline.run_pipeline = run_pipeline
    monkeypatch.setitem(sys.modules, "intrinsic", types.ModuleType("intrinsic"))
    monkeypatch.setitem(sys.modules, "intrinsic.pipeline", pipeline)
    monkeypatch.setattr(intrinsic_helper, "load_release", lambda release, device: {"release": release})
    image = torch.full((1, 64, 96, 3), 0.5)
    result = run_node(intrinsic_module.LF_IntrinsicLayers, image=image, release="v21", resize_conf=0.0)["result"]
    albedo, shading, residual, report = result[:4]
    assert albedo.shape == shading.shape == residual.shape == (1, 64, 96, 3)
    assert float(shading.mean()) == pytest.approx(0.5)
    assert report["worked_at"] == [48, 32] and report["size"] == [96, 64]
    assert calls["shape"] == (64, 96, 3) and calls["models"] == {"release": "v21"}
    with pytest.raises(ValueError, match="no intrinsic release"):
        run_node(intrinsic_module.LF_IntrinsicLayers, image=image, release="none found")


def test_intrinsic_loading_refuses_a_console_prompt_instead_of_hanging():
    import builtins

    original = builtins.input
    with pytest.raises(RuntimeError, match="trusted_list"):
        with intrinsic_helper._no_console_prompts():
            input("Do you trust this repository (y/N)?")
    assert builtins.input is original


def test_tone_profile_labels_a_black_region():
    image = torch.full((1, 40, 40, 3), 0.5)
    image[:, 20:] = 0.0
    masks, metadata = _regions(_square(40, 40, 20, 0, 20)[None], ["night"])
    response = run_node(LF_ToneProfile, image=image, masks=masks, metadata=metadata)
    night = response["result"][0]["regions"]["night"]
    assert night["fill"] is None and night["sheen"] is None
    assert "fill n/a" in response["ui"]["lf_output"][0]["dataset"]["nodes"][1]["value"]


def test_tone_profile_reads_the_black_level_the_darkest_one_percent():
    # 1000 pixels: twenty at 0.02, the rest climbing from 0.3; the darkest 1% stands at 0.02 where the shade, the
    # darkest quarter's mean, and the first decile stand far above it.
    values = np.concatenate([np.full(20, 0.02), np.linspace(0.3, 0.9, 980)]).astype(np.float32)
    image = torch.from_numpy(np.repeat(values.reshape(1, 20, 50, 1), 3, axis=3))
    response = run_node(LF_ToneProfile, image=image)
    frame = response["result"][0]["regions"]["frame"]
    assert frame["p1"] == pytest.approx(np.quantile(values, 0.01))
    assert frame["p1"] < 0.03 < 0.3 < min(frame["deciles"][0], frame["shade"])
    line = response["ui"]["lf_output"][0]["dataset"]["nodes"][0]["children"][3]["value"]
    assert line.startswith(f"p1 {frame['p1']:.3f} | deciles")


def test_a_read_function_takes_a_union_of_regions():
    image = torch.full((1, 120, 120, 3), 0.2)
    image[0, :, :20] = 0.8  # far from both squares: outside every ring
    masks, metadata = _regions(torch.stack([_square(120, 120, 40, 30, 20), _square(120, 120, 40, 70, 20)]),
                               ["left", "right"])
    assert parse_reads("x: ring( left | right ) / left")[0]["a"] == [("func", "ring", "left|right")]
    report = run_node(LF_RegionReads, image=image, masks=masks, metadata=metadata, ring_inner=2, ring_outer=6,
                      min_pixels=10, reads="both: ring(left|right) / ring(left)")["result"][0]
    both = report["reads"][0]
    assert both["a"]["n"] > both["b"]["n"]
    assert both["a"]["luma"] == pytest.approx(0.2)


def test_intrinsic_layers_give_each_layer_on_its_socket_and_send_them_to_the_widget(monkeypatch, heard):
    asked = []

    def run_pipeline(models, image, resize_conf, base_size, device):
        asked.append((models, resize_conf, base_size, device))
        flat = lambda value: np.full(image.shape, value, np.float32)
        residual = flat(0.5)
        residual[:, :4] = -0.25
        return {"image": flat(0.0), "hr_alb": flat(0.25), "dif_shd": flat(1.5)[..., 0], "residual": residual,
                "lin_img": flat(0.125)}

    pipeline = types.ModuleType("intrinsic.pipeline")
    pipeline.run_pipeline = run_pipeline
    monkeypatch.setitem(sys.modules, "intrinsic", types.ModuleType("intrinsic"))
    monkeypatch.setitem(sys.modules, "intrinsic.pipeline", pipeline)
    monkeypatch.setattr(intrinsic_helper, "load_release", lambda release, device: release)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    image = torch.full((1, 8, 8, 3), 0.5)
    given = run_node(intrinsic_module.LF_IntrinsicLayers, image=image, release="v21", resize_conf=-1.0,
                     base_size=512, node_id="9")
    assert asked == [("v21", None, 512, "cpu")]

    def flat(value):
        return torch.full((1, 8, 8, 3), value)

    def display(value):
        return torch.from_numpy(intrinsic_helper.to_display(np.full((1, 8, 8, 3), value, np.float32)))

    albedo, shading, residual, report, albedo_display, shading_display = given["result"]
    expected_residual = flat(0.5)
    expected_residual[:, :, :4] = -0.25
    assert torch.equal(albedo, flat(0.25)) and torch.equal(shading, flat(1.5))
    assert torch.equal(residual, expected_residual)
    assert torch.equal(albedo_display, display(0.25)) and torch.equal(shading_display, display(0.75))

    def layer(mean, low, high):
        return {"mean": [mean] * 3, "max": high, "min": low}

    assert report == {
        "schema": "lf.intrinsic-layers.v1", "release": "v21", "size": [8, 8], "worked_at": [8, 8],
        "resize_conf": None, "base_size": 512, "device": "cpu",
        "layers": {"albedo": layer(0.25, 0.25, 0.25), "diffuse_shading": layer(1.5, 1.5, 1.5),
                   "residual": layer(0.125, -0.25, 0.5), "linear_image": layer(0.125, 0.125, 0.125)}}
    payload, = given["ui"]["lf_output"]
    assert list(payload) == ["dataset", "report"] and payload["report"] == report
    assert [(node["id"], node["value"]) for node in payload["dataset"]["nodes"]] == [
        ("image_1", "image / albedo"), ("image_2", "albedo / diffuse shading (x0.5)"),
        ("image_3", "image / positive residual")]
    assert heard == [("lf-intrinsiclayers", {**payload, "node": "9"})]
