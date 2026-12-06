"""Detect regions reads its YOLO model and the model's label sidecar only inside the folders LF Nodes may read."""
from __future__ import annotations

import pytest
import torch

from modules.nodes.regions import detect_regions as node_module
from modules.tests.path_roots import open_root
from modules.utils.helpers.comfy.allowed_path import PathOutsideRoots
from modules.utils.helpers.detection import load_label_map, yolo


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "outside" / "detector.onnx"
    path.parent.mkdir()
    path.write_bytes(b"onnx")
    path.with_suffix(".txt").write_text("person\ncar\n", encoding="utf-8")
    return path


def test_the_node_refuses_a_model_outside_the_roots(model, monkeypatch):
    monkeypatch.setattr(node_module, "load_yolo_session", lambda **_: pytest.fail("an outside model reached ONNX"))
    with pytest.raises(PathOutsideRoots, match=r"^model_path: .*lf_nodes_roots"):
        node_module.LF_DetectRegions().on_exec(image=torch.zeros(1, 8, 8, 3), model_path=str(model))


def test_the_session_loader_and_the_label_sidecar_refuse_an_outside_model(model, monkeypatch):
    monkeypatch.setattr(yolo, "_ensure_ort", lambda: None)
    with pytest.raises(PathOutsideRoots, match=r"^model_path: "):
        yolo.load_yolo_session(model_path=model)
    with pytest.raises(PathOutsideRoots, match=r"^model_path's label sidecar: "):
        load_label_map(model)


def test_the_label_sidecar_of_a_model_inside_a_root_is_read(model, monkeypatch):
    open_root(monkeypatch, model.parent)
    assert load_label_map(model) == ["person", "car"]


def test_a_detector_listed_by_the_onnx_selector_may_be_read(monkeypatch, tmp_path):
    import importlib

    helper = importlib.import_module("modules.utils.helpers.comfy.allowed_path")  # the module, not the function
    monkeypatch.setattr(helper.folder_paths, "models_dir", str(tmp_path / "models"), raising=False)
    onnx_root = tmp_path / "models" / "onnx"  # where ONNX_ROOT sits: a folder ComfyUI registers no key for
    assert helper.allowed_path(onnx_root / "yolo" / "detector.onnx", what="model_path").is_relative_to(onnx_root.resolve())
