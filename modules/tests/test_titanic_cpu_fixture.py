"""Execute the checked-in synthetic six-node inputs through real CPU nodes."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

from PIL import Image
import pytest
import torch

from modules.nodes.filters.brightness import LF_Brightness
from modules.nodes.io.apply_texture_to_glb import LF_ApplyTextureToGLB
from modules.nodes.io.scale_glb_nodes import LF_ScaleGLBNodes
from modules.nodes.regions.compose_image_layers import LF_ComposeImageLayers
from modules.nodes.regions.load_image_layers import LF_LoadImageLayers
from modules.nodes.regions.compose_image_regions import LF_ComposeImageRegions
from modules.nodes.regions.extract_image_regions import LF_ExtractImageRegions
from modules.tests.run_node import run_node
from modules.tests.titanic_specimen import open_fixtures
from modules.utils.glb_texture import read_glb


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "scripts/quality/fixtures/titanic-cpu"
WORKFLOW = json.loads((ROOT / "scripts/quality/fixtures/E2E.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fixtures_readable(monkeypatch):
    open_fixtures(monkeypatch)


def widgets(identifier):
    return copy.deepcopy(next(n for n in WORKFLOW["nodes"] if n["id"] == identifier)["widgets_values_named"])


def base_image():
    controls = widgets(617)
    rgb = [int(controls["color"][i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return torch.tensor(rgb).reshape(1, 1, 1, 3).expand(1, controls["height"], controls["width"], 3).clone()


def test_synthetic_asset_generator_reproduces_every_pinned_input():
    path = ROOT / "scripts/quality/update_titanic_cpu_coverage.py"
    spec = importlib.util.spec_from_file_location("titanic_cpu_fixture_generator", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    manifest = json.loads((ROOT / "scripts/quality/titanic_cases.json").read_text(encoding="utf-8"))
    pins = {Path(row["path"]).name: row["expectedSha256"] for row in manifest["fixtures"]}
    for name, data in module.synthetic_assets().items():
        assert data == (ASSETS / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == pins[name]


def test_glb_branch_replaces_texture_scales_skin_and_preserves_motion():
    source = ASSETS / "synthetic.glb"
    original_bytes = source.read_bytes()
    original, binary = read_glb(original_bytes)
    textured, = run_node(LF_ApplyTextureToGLB, source_glb=[str(source)], texture=[base_image()], material_index=[0])
    texture_document, texture_binary = read_glb(textured.get_bytes())
    targets = json.loads(widgets(613)["ui_widget"])
    scaled, = run_node(LF_ScaleGLBNodes, glb=[textured], targets=[targets], percent=[widgets(614)["percent"]])
    document, payload = read_glb(scaled.get_bytes())
    assert document["meshes"] == original["meshes"]
    assert document["animations"] == original["animations"]
    assert payload == texture_binary and payload[:len(binary)] == binary
    assert document["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"] == 1
    assert document["nodes"][-1]["scale"] == [.75] * 3
    assert document["skins"][0]["joints"] == [4, 2]
    view = texture_document["bufferViews"][-1]
    from io import BytesIO
    with Image.open(BytesIO(texture_binary[view["byteOffset"]:view["byteOffset"] + view["byteLength"]])) as image:
        assert image.mode == "RGB" and image.size == (64, 48)
    assert source.read_bytes() == original_bytes


def test_region_and_combined_layer_branches_edit_pixels_keep_alpha_and_reduce_coverage():
    base = base_image()
    regions = json.loads(widgets(616)["ui_widget"])
    batch, images, layout, config = run_node(LF_ExtractImageRegions, image=[base], regions=[regions],
                                             canvas_size=[32])
    assert [row["id"] for row in config["image_entries"]] == ["left", "right"]
    edits = run_node(LF_Brightness, image=batch, **widgets(619))["result"][1]
    composed, _ = run_node(LF_ComposeImageRegions, original=[base], edited=edits, original_regions=images,
                           layout=[layout])
    assert not torch.equal(composed[:, :24, :32], base[:, :24, :32])
    assert torch.equal(composed[:, :24, 32:], base[:, :24, 32:])
    assert torch.equal(composed[:, 24:, :32], base[:, 24:, :32])

    manifest = json.loads(widgets(622)["ui_widget"])
    manifest["root"] = str(ASSETS)
    before = {row["file"]: (ASSETS / row["file"]).read_bytes() for row in manifest["layers"]}
    batch, canvases, layout, config, sources = run_node(
        LF_LoadImageLayers, manifest=[manifest], canvas_size=[32], include_masks=[True], base=[base],
        base_regions=[regions])
    assert [row["id"] for row in config["image_entries"]] == [
        "base:left", "base:right", "layer:lower", "mask:lower", "layer:upper", "mask:upper"]
    assert len(canvases) == 6 and [tuple(i.shape) for i in sources] == [(1, 8, 16, 4), (1, 8, 8, 4)]
    edited = run_node(LF_Brightness, image=batch, **widgets(624))["result"][1]
    atlas, _, layers = run_node(
        LF_ComposeImageLayers, base=[base], edited=edited, original_layers=canvases, source_layers=sources,
        layout=[layout], base_mask=[torch.ones((1, 48, 64))])
    assert atlas.shape == (1, 48, 64, 4)
    assert torch.all(atlas[..., 3] == 1)
    for restored, source in zip(layers, sources):
        assert torch.equal(restored[..., 3] == 0, source[..., 3] == 0)
        assert torch.all(restored[..., 3] <= source[..., 3])
        assert torch.any(restored[..., 3] < source[..., 3])
    assert {name: (ASSETS / name).read_bytes() for name in before} == before
    assert torch.equal(base, base_image())
