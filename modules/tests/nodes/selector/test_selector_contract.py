"""What the selectors give and send, with stand-ins for ComfyUI's folders and loaders, the clock and the hash worker.

The stand-ins sit under the nodes (``folder_paths``, ``comfy``, the metadata worker, the page's server), so a test says
what a selector does and not how it is written.
"""

import hashlib
import importlib
import os
from datetime import datetime
from types import SimpleNamespace

import comfy.sd
import comfy.utils
import folder_paths
import pytest

from modules.nodes.selector import (checkpoint_selector, diffusion_model_selector, embedding_selector,
                                    lora_and_embedding_selector, lora_selector, onnx_selector, sampler_selector,
                                    scheduler_selector, upscale_model_selector, vae_selector)
from modules.tests.run_node import run_node

# Their packages re-export a function over the module of the same name.
process_model = importlib.import_module("modules.utils.helpers.api.process_model")
listing = importlib.import_module("modules.utils.helpers.comfy.get_comfy_list")
history = importlib.import_module("modules.utils.helpers.ui.create_history_node")
discovery = importlib.import_module("modules.utils.helpers.detection.discover_ultralytics_models")

NOW = "Execution date: 02/01/2030, 03:04:05."


@pytest.fixture
def page(monkeypatch) -> list[tuple]:
    """Each event as ``(event, payload)``, and the client it goes to where the run had one."""

    events: list[tuple] = []
    server = SimpleNamespace(client_id="the page", send_sync=lambda *sent: events.append(sent))
    monkeypatch.setattr(importlib.import_module("server").PromptServer, "instance", server)
    return events


@pytest.fixture
def models(monkeypatch, tmp_path):
    """ComfyUI's folders, each with the files a test writes, and a hash worker that waits to be told."""

    folders: dict[str, list[str]] = {}

    def add(folder: str, name: str) -> str:
        path = tmp_path / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        folders.setdefault(folder, []).append(name)
        return str(path)

    def find(folder: str, name: str):
        return str(tmp_path / folder / name) if name in folders.get(folder, []) else None

    def found(folder: str, name: str) -> str:
        if path := find(folder, name):
            return path
        raise FileNotFoundError(f"no {folder} named {name}")

    jobs: list[tuple] = []
    listed = lambda folder: list(folders.get(folder, []))
    monkeypatch.setattr(listing, "get_filename_list", listed)
    monkeypatch.setattr(folder_paths, "get_filename_list", listed)
    monkeypatch.setattr(folder_paths, "get_full_path", find)
    monkeypatch.setattr(folder_paths, "get_full_path_or_raise", found)
    monkeypatch.setattr(folder_paths, "get_folder_paths", lambda folder: [str(tmp_path / folder)])
    monkeypatch.setattr(process_model, "_EXECUTOR", SimpleNamespace(submit=lambda *job: jobs.append(job)))
    for name in ("_METADATA_CACHE", "_INFLIGHT_CALLBACKS"):
        monkeypatch.setattr(process_model, name, {})
    monkeypatch.setattr(process_model, "_INFLIGHT_KEYS", set())

    def work() -> None:
        while jobs:
            job, *given = jobs.pop(0)
            job(*given)

    return SimpleNamespace(add=add, root=tmp_path, work=work, jobs=jobs)


@pytest.fixture
def loaded(monkeypatch) -> list[tuple]:
    """ComfyUI's loaders, each written down: what they give is a word for what they read."""

    calls: list[tuple] = []

    def checkpoint(path, **words):
        calls.append(("checkpoint", path, words))
        return "model", "clip", "vae", "vision"

    def diffusion(path, model_options):
        calls.append(("diffusion", path, dict(model_options)))
        return f"model {len(calls)}"

    class VAE:
        def __init__(self, sd):
            calls.append(("vae", sd))
            self.sd = sd

        def throw_exception_if_invalid(self):
            pass

    monkeypatch.setattr(comfy.sd, "load_checkpoint_guess_config", checkpoint, raising=False)
    monkeypatch.setattr(comfy.sd, "load_diffusion_model", diffusion, raising=False)
    monkeypatch.setattr(comfy.sd, "VAE", VAE, raising=False)
    monkeypatch.setattr(comfy.utils, "load_torch_file", lambda path: {os.path.basename(path): 1}, raising=False)
    return calls


@pytest.fixture
def clock(monkeypatch) -> None:
    monkeypatch.setattr(history, "datetime", SimpleNamespace(now=lambda: datetime(2030, 1, 2, 3, 4, 5)))


def _sha(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def _cards(sent: tuple) -> dict:
    """An event's payload with each card told by its name and hash."""

    payload = dict(sent[1])
    payload["datasets"] = [(card["nodes"][0]["id"], card["nodes"][0]["cells"]["text2"]["value"])
                           if "cells" in card["nodes"][0] else card for card in payload["datasets"]]
    return payload


@pytest.mark.parametrize(("node", "settings", "kept"), (
    (checkpoint_selector.LF_CheckpointSelector, {"checkpoint": "a", "get_civitai_info": True}, ("a", True)),
    (diffusion_model_selector.LF_DiffusionModelSelector,
     {"diffusion_model": "a", "get_civitai_info": True, "weight_dtype": "default"}, ("a", "default", True)),
    (vae_selector.LF_VAESelector, {"vae": "a", "enable_history": True}, ("a", True)),
))
def test_a_fingerprint_takes_the_widget_when_it_comes_and_does_without_it(node, settings, kept):
    """A graph sent without a page leaves ``ui_widget`` out. A fingerprint that asks for it fails there, and ComfyUI
    then runs the node again each time."""

    still = {**settings, "randomize": False, "filter": "x*", "seed": 7}
    drawn = {**still, "randomize": True}

    for more in ({}, {"ui_widget": {"nodes": []}}, {"linked_in_an_older_version": 1}):
        assert node.fingerprint_inputs(**still, **more) == (*kept, None)
        assert node.fingerprint_inputs(**drawn, **more) == (*kept, ("x*", 7))


# region the selectors of one model file
def _checkpoint(**given):
    words = {"checkpoint": "None", "get_civitai_info": True, "randomize": False, "filter": "", "seed": 42}
    return run_node(checkpoint_selector.LF_CheckpointSelector, **{**words, **given})


def _diffusion(**given):
    words = {"diffusion_model": "None", "get_civitai_info": True, "randomize": False, "filter": "", "seed": 42,
             "weight_dtype": "default"}
    return run_node(diffusion_model_selector.LF_DiffusionModelSelector, **{**words, **given})


def _lora(**given):
    words = {"lora": "None", "get_civitai_info": True, "weight": 1.0, "randomize": False, "filter": "", "seed": 42}
    return run_node(lora_selector.LF_LoraSelector, **{**words, **given})


def _embedding(**given):
    words = {"embedding": "None", "get_civitai_info": True, "weight": 1.0, "randomize": False, "filter": "",
             "seed": 42}
    return run_node(embedding_selector.LF_EmbeddingSelector, **{**words, **given})


def test_checkpoint_shows_its_card_at_once_and_again_when_hashed(models, loaded, page):
    path = models.add("checkpoints", "a.safetensors")

    result = _checkpoint(node_id="c1", checkpoint="a.safetensors")

    assert result == ("a.safetensors", "a.safetensors", path, None, "model", "clip", "vae")
    assert loaded == [("checkpoint", path, {"output_vae": True, "output_clip": True,
                                            "embedding_directory": [str(models.root / "embeddings")]})]
    pending = {"datasets": [("a.safetensors", "Unknown")], "hashes": [""], "apiFlags": [False], "paths": [path],
               "node": "c1"}
    assert [(sent[0], _cards(sent), *sent[2:]) for sent in page] == [("lf-checkpointselector", pending, "the page")]

    page.clear()
    models.work()
    ready = {**pending, "datasets": [("a.safetensors", _sha("a.safetensors"))], "hashes": [_sha("a.safetensors")],
             "apiFlags": [True]}
    assert [(sent[0], _cards(sent), *sent[2:]) for sent in page] == [("lf-checkpointselector", ready, "the page")]

    page.clear()  # loaded once, and its card known
    _checkpoint(node_id="c1", checkpoint="a.safetensors")
    assert len(loaded) == 1 and models.jobs == []
    assert [_cards(sent) for sent in page] == [ready]


def test_a_card_of_an_earlier_choice_is_not_shown_over_a_later_one(models, loaded, page):
    models.add("loras", "old.safetensors")
    models.add("loras", "new.safetensors")
    _lora(node_id="late", lora="old.safetensors")
    _lora(node_id="late", lora="new.safetensors")
    page.clear()

    models.work()

    assert [_cards(sent)["datasets"] for sent in page] == [[("new.safetensors", _sha("new.safetensors"))]]


@pytest.mark.parametrize(("run", "folder", "event", "asks_again"), (
    (_checkpoint, "checkpoints", "lf-checkpointselector", False),
    (_diffusion, "unet", "lf-diffusionmodelselector", True),  # this one asks CivitAI beside a saved card too
    (_lora, "loras", "lf-loraselector", False),
    (_embedding, "embeddings", "lf-embeddingselector", False),
))
def test_beside_a_saved_card_civitai_is_not_asked(models, loaded, page, run, folder, event, asks_again):
    path = models.add(folder, "carded.safetensors")
    open(path.replace(".safetensors", ".info"), "w").write('{"nodes": [{"id": "saved"}]}')
    open(path.replace(".safetensors", ".sha256"), "w").write("f" * 64)
    name = {_checkpoint: "checkpoint", _diffusion: "diffusion_model", _lora: "lora", _embedding: "embedding"}[run]

    run(node_id=f"card {folder}", **{name: "carded.safetensors"})

    assert [(sent[0], sent[1]["datasets"], sent[1]["hashes"], sent[1]["apiFlags"]) for sent in page] == [
        (event, [{"nodes": [{"id": "saved"}]}], ["f" * 64], [asks_again])]


@pytest.mark.parametrize(("run", "folder"), (
    (_checkpoint, "checkpoints"), (_diffusion, "unet"), (_lora, "loras"), (_embedding, "embeddings"),
))
def test_civitai_is_not_asked_where_the_node_says_so(models, loaded, page, run, folder):
    path = models.add(folder, "plain.safetensors")
    open(path.replace(".safetensors", ".sha256"), "w").write("e" * 64)
    name = {_checkpoint: "checkpoint", _diffusion: "diffusion_model", _lora: "lora", _embedding: "embedding"}[run]

    run(node_id=f"quiet {folder}", get_civitai_info=False, **{name: "plain.safetensors"})

    assert [(sent[1]["hashes"], sent[1]["apiFlags"]) for sent in page] == [(["e" * 64], [False])]


def test_randomize_picks_by_seed_among_what_the_filter_leaves(models, loaded, page):
    for name in ("x/a.safetensors", "x/b.safetensors", "x/c.safetensors", "y/d.safetensors"):
        for folder in ("checkpoints", "unet", "loras", "embeddings"):
            models.add(folder, name)

    for seed, picked in ((0, "x/b.safetensors"), (1, "x/a.safetensors"), (42, "x/c.safetensors")):
        given = {"randomize": True, "filter": "x\\*", "seed": seed}
        assert _checkpoint(**given)[0] == picked
        assert _diffusion(**given)[0] == picked
        assert _lora(**given)[0] == picked
        assert _embedding(**given)[0] == picked
    assert _lora(randomize=True, seed=0)[0] == "y/d.safetensors"
    for run in (_checkpoint, _diffusion, _lora, _embedding):
        with pytest.raises(ValueError, match=r"^Not found a model with the specified filter: z\*$"):
            run(randomize=True, filter="z*")


@pytest.mark.parametrize("run", (_lora, _embedding))
def test_randomize_on_an_empty_folder_has_nothing_to_choose(models, run):
    with pytest.raises(IndexError):
        run(randomize=True)


@pytest.mark.parametrize(("dtype", "options"), (
    ("default", {}),
    ("fp8_e4m3fn", {"dtype": "float8_e4m3fn"}),
    ("fp8_e4m3fn_fast", {"dtype": "float8_e4m3fn", "fp8_optimizations": True}),
    ("fp8_e5m2", {"dtype": "float8_e5m2"}),
))
def test_diffusion_model_is_loaded_with_its_weight_type(models, loaded, page, dtype, options):
    path = models.add("diffusion_models", f"{dtype}.safetensors")

    result = _diffusion(diffusion_model=f"{dtype}.safetensors", weight_dtype=dtype)

    [(_what, read, given)] = loaded
    assert read == path
    assert {**given, **({"dtype": str(given["dtype"]).removeprefix("torch.")} if "dtype" in given else {})} == options
    assert result[4] == "model 1"


def test_diffusion_model_is_looked_for_in_both_folders_and_given_as_nothing_when_in_neither(models, loaded, page,
                                                                                           capsys):
    path = models.add("unet", "old_place.safetensors")
    assert _diffusion(diffusion_model="old_place.safetensors")[2:] == (path, None, "model 1")

    assert _diffusion(diffusion_model="gone.safetensors") == ("gone.safetensors", "gone.safetensors", None, None, None)
    assert capsys.readouterr().out == ("Failed to load diffusion model gone.safetensors: "
                                       "no unet named gone.safetensors\n")


@pytest.mark.parametrize(("weight", "stack", "prompt", "tag"), (
    (1.0, "", "embedding:n.safetensors", "<lora:n.safetensors:1.0>"),
    (-0.5, "before", "(embedding:n.safetensors:-0.5), before", "<lora:n.safetensors:-0.5>, before"),
))
def test_embedding_and_lora_write_their_prompt(models, page, weight, stack, prompt, tag):
    lora = models.add("loras", "n.safetensors")
    embedding = models.add("embeddings", "n.safetensors")

    assert _embedding(node_id="e", embedding="n.safetensors", weight=weight, embedding_stack=stack) == (
        "n.safetensors", prompt, "n.safetensors", embedding, None)
    assert _lora(node_id="l", lora="n.safetensors", weight=weight, lora_stack=stack) == (
        "n.safetensors", tag, "n.safetensors", lora, None)
    assert [(sent[0], _cards(sent)["apiFlags"], sent[1]["node"]) for sent in page] == [
        ("lf-embeddingselector", [False], "e"), ("lf-loraselector", [False], "l")]


@pytest.mark.parametrize(("run", "event", "outputs"), (
    (_lora, "lf-loraselector", (None, "kept", "", "", None)),
    (_embedding, "lf-embeddingselector", (None, "kept", "", "", None)),
))
def test_without_a_choice_the_stack_passes_and_the_card_is_forgotten(models, page, run, event, outputs):
    models.add("loras", "was.safetensors")
    models.add("embeddings", "was.safetensors")
    name, stack = ("lora", "lora_stack") if run is _lora else ("embedding", "embedding_stack")
    run(node_id="pass", **{name: "was.safetensors"})
    page.clear()

    assert run(node_id="pass", **{stack: "kept"}) == outputs
    models.work()  # the card of the earlier choice arrives after it

    assert page == [(event, {"apiFlags": [False], "node": "pass"}, "the page")]
# endregion


# region the pair
def _pair(**given):
    words = {"lora": "None", "get_civitai_info": True, "weight": 1.0, "randomize": False, "filter": "", "seed": 42}
    return run_node(lora_and_embedding_selector.LF_LoraAndEmbeddingSelector, **{**words, **given})


def test_the_pair_shows_both_cards_and_each_again_when_hashed(models, page):
    lora = models.add("loras", "n.safetensors")
    embedding = models.add("embeddings", "n.safetensors")

    result = _pair(node_id="p", lora="n.safetensors", weight=0.5, lora_stack="ls", embedding_stack="es")

    assert result == ("n.safetensors", "n.safetensors", "<lora:n.safetensors:0.5>, ls",
                      "(embedding:n.safetensors:0.5), es", "n.safetensors", "n.safetensors", lora, embedding, None, None)
    # unlike a selector of one file, the pair says "Unknown" for a hash it has not got yet
    pending = {"datasets": [("n.safetensors", "Unknown")] * 2, "hashes": ["Unknown"] * 2, "apiFlags": [False] * 2,
               "paths": [lora, embedding], "node": "p"}
    assert [(sent[0], _cards(sent), *sent[2:]) for sent in page] == [("lf-loraandembeddingselector", pending,
                                                                      "the page")]

    page.clear()
    models.work()
    digest = _sha("n.safetensors")
    assert [(_cards(sent)["hashes"], _cards(sent)["apiFlags"], sent[2]) for sent in page] == [
        ([digest, "Unknown"], [True, False], "the page"), ([digest, digest], [True, True], "the page")]


def test_the_pair_asks_civitai_for_neither_card_where_one_is_saved_or_the_node_says_so(models, page):
    for folder in ("loras", "embeddings"):
        path = models.add(folder, "n.safetensors")
        open(path.replace(".safetensors", ".sha256"), "w").write("d" * 64)
    _pair(node_id="p2", lora="n.safetensors", get_civitai_info=False)
    open(path.replace(".safetensors", ".info"), "w").write('{"nodes": [{"id": "saved"}]}')
    process_model._METADATA_CACHE.clear()
    _pair(node_id="p2", lora="n.safetensors")

    assert [sent[1]["apiFlags"] for sent in page] == [[False, False], [True, False]]


def test_the_pair_without_a_choice_passes_both_stacks(models, page):
    assert _pair(node_id="p3", lora_stack="ls", embedding_stack="es") == (
        None, None, "ls", "es", "", "", "", "", None, None)
    assert page == [("lf-loraandembeddingselector", {"apiFlags": [False], "node": "p3"}, "the page")]


def test_the_pair_picks_a_lora_and_wants_an_embedding_of_its_name(models, page):
    for name in ("a.safetensors", "b.safetensors", "c.safetensors"):
        models.add("loras", name)
    models.add("embeddings", "b.safetensors")

    assert _pair(randomize=True, seed=0)[:2] == ("b.safetensors", "b.safetensors")
    with pytest.raises(ValueError, match=r"^Not found an embedding named c\.safetensors$"):
        _pair(randomize=True, seed=42)
    with pytest.raises(ValueError, match=r"^Not found a model with the specified filter: z\*$"):
        _pair(randomize=True, filter="z*")
# endregion


# region the selectors with a history
def _listed(value: str) -> dict:
    return {"icon": "history", "id": value, "description": NOW, "value": value}


@pytest.mark.parametrize(("module", "node", "name", "event"), (
    (sampler_selector, "LF_SamplerSelector", "sampler", "lf-samplerselector"),
    (scheduler_selector, "LF_SchedulerSelector", "scheduler", "lf-schedulerselector"),
    (upscale_model_selector, "LF_UpscaleModelSelector", "upscale_model", "lf-upscalemodelselector"),
    (vae_selector, "LF_VAESelector", "vae", "lf-vaeselector"),
))
def test_a_history_grows_by_what_is_given(models, monkeypatch, page, clock, module, node, name, event):
    if name in ("sampler", "scheduler"):
        monkeypatch.setattr(module, f"{name.upper()}S", ["aa", "ab", "b"])
    for one in ("aa", "ab", "b"):
        models.add("upscale_models", one)
        models.add("vae", one)
    monkeypatch.setattr(comfy.sd, "VAE", lambda sd: SimpleNamespace(throw_exception_if_invalid=lambda: None),
                        raising=False)
    monkeypatch.setattr(comfy.utils, "load_torch_file", lambda path: path, raising=False)
    select = getattr(module, node)
    words = {"enable_history": True, "randomize": False, "filter": "", "seed": 42}
    seen = {"nodes": [{"icon": "history", "id": "aa", "description": "once", "value": "aa"}]}

    result = run_node(select, node_id="h", **{**words, name: "None", "ui_widget": seen, "randomize": True,
                                              "filter": "a*", "seed": 1})
    assert result[:2] == ("aa", "aa")
    assert page == [(event, {"dataset": {"nodes": [_listed("aa")]}, "node": "h"}, "the page")]

    page.clear()
    assert run_node(select, node_id="h", **{**words, name: "b", "ui_widget": '{"nodes": []}'})[:2] == ("b", "b")
    assert page == [(event, {"dataset": {"nodes": [_listed("b")]}, "node": "h"}, "the page")]

    page.clear()
    run_node(select, node_id="h", **{**words, name: "b", "enable_history": False})
    assert page == [(event, {"dataset": {"nodes": []}, "node": "h"}, "the page")]

    with pytest.raises(ValueError, match=r"^Not found a model with the specified filter: z$"):
        run_node(select, **{**words, name: "b", "randomize": True, "filter": "z"})


def _vae(**given):
    words = {"vae": "None", "enable_history": False, "randomize": False, "filter": "", "seed": 42}
    return run_node(vae_selector.LF_VAESelector, **{**words, **given})


def test_vae_is_loaded_once_from_its_file(models, loaded, page):
    models.add("vae", "once.safetensors")

    first = _vae(vae="once.safetensors")[2]

    assert first.sd == {"once.safetensors": 1}
    assert _vae(vae="once.safetensors")[2] is first


@pytest.mark.parametrize(("name", "scale", "shift"), (
    ("taesd", 0.18215, 0.0), ("taesdxl", 0.13025, 0.0), ("taesd3", 1.5305, 0.0609), ("taef1", 0.3611, 0.1159),
))
def test_vae_puts_a_taesd_together_from_its_two_halves(models, loaded, page, name, scale, shift):
    models.add("vae_approx", f"{name}_encoder.pth")
    models.add("vae_approx", f"{name}_decoder.pth")

    built = _vae(vae=name)[2].sd

    assert list(built) == [f"taesd_encoder.{name}_encoder.pth", f"taesd_decoder.{name}_decoder.pth", "vae_scale",
                           "vae_shift"]
    assert (round(float(built["vae_scale"]), 6), round(float(built["vae_shift"]), 6)) == (scale, shift)


@pytest.fixture
def detectors(monkeypatch, tmp_path):
    (tmp_path / "yolo").mkdir()
    for name in ("yolo/b.onnx", "a.onnx"):
        (tmp_path / name).write_bytes(b"")
    monkeypatch.setattr(discovery, "ONNX_ROOT", tmp_path)
    return tmp_path


def _onnx(**given):
    return run_node(onnx_selector.LF_ONNXSelector, node_id="o", **{"enable_history": True, **given})


def test_onnx_offers_the_models_it_finds(detectors, monkeypatch):
    offered = onnx_selector.LF_ONNXSelector.INPUT_TYPES()["required"]["detector"]
    choices = offered[1]["options"] if offered[0] == "COMBO" else offered[0]
    assert (list(choices), offered[1]["default"]) == (["a.onnx", "yolo/b.onnx"], "a.onnx")

    monkeypatch.setattr(discovery, "ONNX_ROOT", detectors / "nowhere")
    offered = onnx_selector.LF_ONNXSelector.INPUT_TYPES()["required"]["detector"]
    choices = offered[1]["options"] if offered[0] == "COMBO" else offered[0]
    assert (list(choices), offered[1]["default"]) == (["-- no models found --"], "-- no models found --")


def test_onnx_gives_the_model_and_its_path_and_keeps_a_history(detectors, page, clock):
    path = str(detectors / "yolo" / "b.onnx")

    assert _onnx(detector="yolo/b.onnx") == ("yolo/b.onnx", path)
    assert page == [("lf-onnxselector", {"dataset": {"nodes": [_listed("yolo/b.onnx")]}, "node": "o"}, "the page")]

    page.clear()
    assert _onnx(detector="a.onnx", enable_history=False, ui_widget=["not", "a", "history"])[0] == "a.onnx"
    assert page == [("lf-onnxselector", {"dataset": {"nodes": []}, "node": "o"}, "the page")]


def test_onnx_names_what_it_has_not_got(detectors, monkeypatch, page):
    with pytest.raises(ValueError, match=r"^Unknown ONNX model 'c\.onnx'\. Refresh the selector"):
        _onnx(detector="c.onnx")
    monkeypatch.setattr(discovery, "ONNX_ROOT", detectors / "nowhere")
    with pytest.raises(ValueError, match=r"^No ONNX models found\."):
        _onnx(detector="a.onnx")
    assert page == []
# endregion
