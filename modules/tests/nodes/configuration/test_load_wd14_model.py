import importlib
import sys


def test_wd14_node_registration_does_not_require_optional_timm(monkeypatch):
    module_name = "modules.nodes.configuration.load_wd14_model"
    sys.modules.pop(module_name, None)
    monkeypatch.setitem(sys.modules, "timm", None)

    module = importlib.import_module(module_name)

    assert "LF_LoadWD14Model" in module.NODE_CLASS_MAPPINGS


# region WD14 ONNX model_id as a local folder
import types

import folder_paths
import pytest

from modules.tests.path_roots import open_root
from modules.utils.helpers.comfy.allowed_path import PathOutsideRoots
from modules.utils.helpers.tagging import wd14_onnx


@pytest.fixture
def onnx(monkeypatch, tmp_path):
    """No onnxruntime or Hub: a session that names its model file, and downloads into a cache folder."""
    cache = tmp_path / "hub"
    cache.mkdir()
    monkeypatch.setattr(wd14_onnx, "_ensure_ort", lambda: None)
    monkeypatch.setattr(wd14_onnx, "_ensure_hf", lambda: None)
    monkeypatch.setattr(wd14_onnx, "ort", types.SimpleNamespace(InferenceSession=lambda path, providers: path))

    def download(repo, filename):
        (cache / filename).write_text("name,category\nhub_tag,0\n" if filename.endswith(".csv") else "")
        return str(cache / filename)

    monkeypatch.setattr(wd14_onnx, "hf_hub_download", download)
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(input_dir))
    return types.SimpleNamespace(cache=cache, input=input_dir)


def _model_folder(folder):
    folder.mkdir(parents=True)
    (folder / "model.onnx").write_text("")
    (folder / "selected_tags.csv").write_text("name,category\nlocal_tag,0\n")
    return folder


def test_a_local_model_folder_outside_the_roots_is_refused(onnx, tmp_path):
    outside = _model_folder(tmp_path / "outside" / "wd14")
    for given in (str(outside), "../outside/wd14"):
        with pytest.raises(PathOutsideRoots, match=r"^model_id: .*lf_nodes_roots"):
            wd14_onnx._load_onnx_and_tags(given)


def test_a_local_model_folder_inside_a_root_is_read_and_a_repo_id_downloads(onnx, tmp_path, monkeypatch):
    models = _model_folder(tmp_path / "models" / "wd14")
    open_root(monkeypatch, tmp_path / "models")
    session, tags, *_ = wd14_onnx._load_onnx_and_tags(str(models))
    assert session == str((models / "model.onnx").resolve()) and tags == ["local tag"]
    session, tags, *_ = wd14_onnx._load_onnx_and_tags("SmilingWolf/wd-vit-large-tagger-v3")
    assert session == str(onnx.cache / "model.onnx") and tags == ["hub tag"]
# endregion
