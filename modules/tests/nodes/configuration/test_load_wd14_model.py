import importlib
import os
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
from modules.utils.allowed_path import PathOutsideRoots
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


# region the two WD14 loaders, with stand-ins for the Hub, the model and the tagger
from modules.tests.page import heard  # noqa: F401  (a fixture)
from modules.tests.run_node import run_node


@pytest.fixture
def hf(monkeypatch):
    """No Hub and no transformers: a download that steps its progress bar, a processor and a model that are words."""
    module = importlib.import_module("modules.nodes.configuration.load_wd14_model")
    asked = []

    def download(repo_id, tqdm_class, local_dir_use_symlinks):
        asked.append(("download", repo_id, local_dir_use_symlinks))
        bar = tqdm_class(total=2, disable=False, file=open(os.devnull, "w"))
        bar.update()
        bar.update()

    model = types.SimpleNamespace(config=types.SimpleNamespace(), eval=lambda: asked.append(("eval",)))

    def loader(what, given):
        def from_pretrained(repo_id):
            asked.append((what, repo_id))
            return given
        return types.SimpleNamespace(from_pretrained=from_pretrained)

    monkeypatch.setitem(sys.modules, "transformers", types.SimpleNamespace(
        AutoImageProcessor=loader("processor", "a processor"), AutoModelForImageClassification=loader("model", model)))
    monkeypatch.setattr(module, "snapshot_download", download)
    monkeypatch.setattr(module, "create_wd14_hf_tagger", lambda **given: given)
    return types.SimpleNamespace(node=module.LF_LoadWD14Model, asked=asked, model=model)


def test_wd14_model_gives_a_tagger_and_tells_the_download(hf, heard):
    (tagger,) = run_node(hf.node, node_id="4", model_id="org/tagger", architecture="vit", num_classes=3, image_size=8,
                         mean="0.5,0.5,0.5", std="0.5,0.5,0.5", max_tags=7)

    assert tagger == {"model_id": "org/tagger", "processor": "a processor", "model": hf.model,
                      "min_probability": 0.25, "max_tags": 7, "tags_to_exclude": ""}
    assert hf.model.config.hf_hub_id == "org/tagger"
    assert hf.asked == [("download", "org/tagger", False), ("processor", "org/tagger"), ("model", "org/tagger"),
                        ("eval",)]
    assert [event for event, _payload in heard] == ["lf-loadwd14model"] * 3
    assert all(payload["node"] == "4" for _event, payload in heard)
    first, second, last = (payload["value"] for _event, payload in heard)
    assert first == "## Load WD14 Model\n\nChecking model cache... **org/tagger**\n"
    # the odd marks, and a bar that reads 0% when it is full, are the node's own words
    dot = "\ufffd?\ufffd"
    assert second == first + (f"_{dot} Downloading model files: 2/2 (0% {dot} /s {dot} elapsed 0s {dot} ETA 0s)_\n")
    assert last == second + ("- \ufffdo. Model loaded via Transformers "
                             "(AutoImageProcessor/AutoModelForImageClassification).\n")


def test_wd14_model_reads_mean_and_std_before_anything_is_fetched(hf, heard):
    with pytest.raises(ValueError, match="could not convert"):
        run_node(hf.node, model_id="org/tagger", architecture="vit", num_classes=3, image_size=8, mean="half",
                 std="0.5")
    assert hf.asked == [] and heard == []


@pytest.fixture
def tagger_of(monkeypatch):
    module = importlib.import_module("modules.nodes.configuration.load_wd14_onnx")

    def create(**given):
        if given["model_id"] == "org/broken":
            raise OSError("no such model")
        return given

    monkeypatch.setattr(module, "create_wd14_onnx_tagger", create)
    return module.LF_LoadWD14Onnx


@pytest.mark.parametrize(("given", "read"), (
    ({"model_id": "org/tagger", "min_probability": 0.5, "max_tags": 4, "tags_to_exclude": "a", "device": "gpu:1"},
     {"model_id": "org/tagger", "min_probability": 0.5, "max_tags": 4, "tags_to_exclude": "a", "device": "gpu:1"}),
    ({"model_id": "", "min_probability": 0.4, "max_tags": 30, "tags_to_exclude": ""},
     {"model_id": "SmilingWolf/wd-vit-large-tagger-v3", "min_probability": 0.4, "max_tags": 30, "tags_to_exclude": "",
      "device": "cpu"}),
))
def test_wd14_onnx_gives_a_tagger_and_says_where_it_runs(tagger_of, heard, given, read):
    assert run_node(tagger_of, node_id="5", **given) == (read,)
    assert heard == [("lf-loadwd14onnx", {"node": "5", "value": (
        f"## Load WD14 ONNX\n\n- Model: **{read['model_id']}** on {read['device']}\n- ✅ ONNX model and tags loaded.\n"
    )})]


def test_wd14_onnx_tells_the_page_why_a_model_did_not_load(tagger_of, heard):
    with pytest.raises(OSError, match="no such model"):
        run_node(tagger_of, node_id="5", model_id="org/broken", min_probability=0.4, max_tags=30, tags_to_exclude="")
    assert heard == [("lf-loadwd14onnx", {"node": "5", "value": (
        "## Load WD14 ONNX\n\n- Model: **org/broken** on cpu\n- ❌ Failed to load WD14 ONNX model: no such model\n"
    )})]
# endregion
