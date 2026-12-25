"""LF_LoadLoraTags with stand-ins for the LoRA files' loader and ComfyUI's patcher: what it gives and sends."""

import hashlib
import importlib
from pathlib import Path
from types import SimpleNamespace

import comfy.sd
import comfy.utils
import folder_paths
import pytest

from modules.nodes.configuration import load_lora_tags
from modules.tests.page import heard  # noqa: F401  (a fixture)
from modules.tests.run_node import run_node


@pytest.fixture
def loras(monkeypatch, tmp_path):
    """Two LoRA files, one with a card saved beside it, and a patcher that writes down what it was asked."""

    names = ["style/ink.safetensors", "paper.safetensors"]
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    (tmp_path / "paper.info").write_text('{"nodes": [{"id": "saved card"}]}', encoding="utf-8")
    find = lambda _folder, name: str(tmp_path / name)

    listing = importlib.import_module("modules.utils.helpers.comfy.get_comfy_list")
    monkeypatch.setattr(listing, "get_filename_list", lambda _folder: list(names))
    monkeypatch.setattr(load_lora_tags, "get_full_path", find)
    monkeypatch.setattr(folder_paths, "get_full_path", find)

    applied = []

    def patch(model, clip, lora, model_weight, clip_weight):
        applied.append((lora, model_weight, clip_weight))
        return f"{model}+", f"{clip}+"

    monkeypatch.setattr(comfy.utils, "load_torch_file",
                        lambda path, safe_load: f"weights of {Path(path).relative_to(tmp_path).as_posix()}", raising=False)
    monkeypatch.setattr(comfy.sd, "load_lora_for_models", patch, raising=False)
    return SimpleNamespace(folder=tmp_path, applied=applied)


def _run(tags, get_civitai_info=True):
    return run_node(load_lora_tags.LF_LoadLoraTags, node_id="8", get_civitai_info=get_civitai_info, model="model",
                    clip="clip", tags=tags)


@pytest.mark.parametrize("tags", ("", "no tags here", "<lora:what?>"))
def test_without_a_tag_the_models_pass_and_the_page_is_told_to_fetch_nothing(loras, heard, tags):
    assert _run(tags) == ("model", "clip")
    assert loras.applied == []
    assert heard == [("lf-loadloratags", {"apiFlags": [False], "node": "8"})]


def test_each_lora_found_is_applied_once_and_its_card_sent(loras, heard):
    assert _run("a <lora:ink:0.5> b <lora:paper:0.25:0.75> <lora:ink:2>") == ("model++", "clip++")
    assert loras.applied == [
        ("weights of style/ink.safetensors", 0.5, 0.5),
        ("weights of paper.safetensors", 0.25, 0.75),
    ]
    [(event, payload)] = heard
    assert event == "lf-loadloratags"
    ink_hash = hashlib.sha256(b"style/ink.safetensors").hexdigest()
    paper_hash = hashlib.sha256(b"paper.safetensors").hexdigest()
    assert list(payload) == ["datasets", "hashes", "apiFlags", "paths", "chip", "node"]
    assert payload["hashes"] == [ink_hash, paper_hash]
    assert payload["apiFlags"] == [True, False]  # a saved card is not fetched again
    assert payload["paths"] == [str(loras.folder / "style/ink.safetensors"), str(loras.folder / "paper.safetensors")]
    assert payload["datasets"][0]["nodes"][0]["id"] == "style/ink.safetensors"
    assert payload["datasets"][0]["nodes"][0]["cells"]["text2"] == {"value": ink_hash}
    assert payload["datasets"][1] == {"nodes": [{"id": "saved card"}]}
    assert payload["chip"] == {"nodes": [{"icon": "check", "description": "Each LoRA has been loaded successfully!",
                                          "id": "0", "value": "LoRA loaded successfully!"}]}


def test_what_cannot_be_loaded_is_a_chip_each_time_it_is_written(loras, heard):
    def chip(value):
        return {"icon": "x", "description": "Failed to load this LoRA.", "id": value, "value": value}

    assert _run("<hypernet:x:1> <lora> <lora:gone:1> <lora:ink:heavy> <lora:gone:1>", False) == ("model", "clip")
    assert loras.applied == []
    [(_event, payload)] = heard
    # a tag of another kind stands whole, its parts in a list, and a bad weight chips the LoRA's name
    assert payload["chip"]["nodes"] == [chip(["hypernet", "x", "1"]), chip(["lora"]), chip("gone"), chip("ink"),
                                        chip("gone")]
    assert payload["datasets"] == payload["hashes"] == payload["apiFlags"] == payload["paths"] == []
