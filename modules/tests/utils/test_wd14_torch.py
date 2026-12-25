"""A tagger's weights through PyTorch answer as its ONNX file's session does, in whole floats, on the card named alone."""
import json

import numpy as np
import pytest
import torch

from modules.tests.path_roots import open_root
from modules.utils.helpers.tagging import wd14_onnx, wd14_torch

timm = pytest.importorskip("timm")
save_file = pytest.importorskip("safetensors.torch").save_file

ARGUMENTS = dict(img_size=28, patch_size=14, embed_dim=24, depth=2, num_heads=2, class_token=False, fc_norm=False,
                 act_layer="gelu_tanh")


@pytest.fixture
def folder(tmp_path):
    """A tagger of three tags as its repository holds it, and the model whose weights they are."""
    torch.manual_seed(1)
    model = timm.create_model("vit_tiny_patch16_224", num_classes=3, global_pool="avg", **ARGUMENTS).eval()
    save_file(model.state_dict(), tmp_path / "model.safetensors")
    (tmp_path / "config.json").write_text(json.dumps({
        "architecture": "vit_tiny_patch16_224", "num_classes": 3, "global_pool": "avg",
        "model_args": {**ARGUMENTS, "global_pool": "avg"},
        "pretrained_cfg": {"input_size": [3, 28, 28], "mean": [0.5, 0.5, 0.5], "std": [0.5, 0.5, 0.5]}}))
    (tmp_path / "selected_tags.csv").write_text("name,category\nmild,9\nred_hat,0\nblue_hat,0\n")
    return tmp_path, model


def _session(folder):
    return wd14_torch.TorchSession(str(folder / "config.json"), str(folder / "model.safetensors"), torch.device("cpu"))


def test_it_takes_and_answers_what_the_onnx_file_does(folder):
    folder, model = folder
    session = _session(folder)
    array = np.random.default_rng(1).uniform(0, 255, (2, 28, 28, 3)).astype(np.float32)
    assert session.get_inputs()[0].shape == ["batch_size", 28, 28, 3]
    found = session.run([session.get_outputs()[0].name], {session.get_inputs()[0].name: array[..., ::-1]})[0]
    with torch.no_grad():
        wanted = model(torch.from_numpy(array[..., ::-1].copy()).permute(0, 3, 1, 2) / 127.5 - 1).sigmoid().numpy()
    assert found.shape == (2, 3) and np.abs(found - wanted).max() < 1e-6


def test_it_runs_in_whole_floats_whatever_was_set_and_leaves_that_as_it_was(folder, monkeypatch):
    session = _session(folder[0])
    seen, model = [], session._model
    flags = lambda: (torch.backends.cudnn.allow_tf32, torch.backends.cuda.matmul.allow_tf32)
    monkeypatch.setattr(torch.backends.cudnn, "allow_tf32", True)
    monkeypatch.setattr(torch.backends.cuda.matmul, "allow_tf32", True)

    def watched(pixels):
        seen.append((*flags(), pixels.dtype))
        return model(pixels)

    session._model = watched
    given = {session.get_inputs()[0].name: np.zeros((1, 28, 28, 3), np.float32)}
    session.run(None, given)
    assert seen == [(False, False, torch.float32)] and flags() == (True, True)
    session._model = lambda pixels: 1 / 0
    with pytest.raises(ZeroDivisionError):
        session.run(None, given)
    assert flags() == (True, True)


@pytest.mark.parametrize("name", ["gpu:2", "gpu:", "gpu:-1", "cuda", "GPU", "default", ""])
def test_a_card_that_is_not_there_is_refused_and_nothing_loads_in_its_place(folder, monkeypatch, name):
    monkeypatch.setattr(torch.cuda, "device_count", lambda: 2)
    monkeypatch.setattr(wd14_onnx, "TorchSession", lambda *_: pytest.fail("loaded"))
    with pytest.raises(ValueError, match="device"):
        wd14_onnx.create_wd14_onnx_tagger(str(folder[0]), device=name)


def test_a_tagger_on_a_card_needs_no_onnx_file_or_runtime(folder, tmp_path, monkeypatch):
    folder, _ = folder
    open_root(monkeypatch, folder)
    monkeypatch.setattr(wd14_onnx, "ort", None)
    monkeypatch.setattr(wd14_onnx, "_ensure_hf", lambda: None)
    monkeypatch.setattr(torch.cuda, "device_count", lambda: 2)
    asked = []

    def session(config, weights, device):
        asked.append(device)
        return wd14_torch.TorchSession(config, weights, torch.device("cpu"))

    monkeypatch.setattr(wd14_onnx, "TorchSession", session)
    tagger = wd14_onnx.create_wd14_onnx_tagger(str(folder), device="gpu:1")
    answer = tagger.probabilities([wd14_onnx.PilImage.new("RGB", (30, 20), "red")])[0]
    assert asked == [torch.device("cuda", 1)] and list(answer) == ["mild", "red hat", "blue hat"]
    assert all(0 < value < 1 for value in answer.values()) and tagger.rating_names() == ["mild"]
