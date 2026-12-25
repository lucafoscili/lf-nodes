import copy
import importlib
import itertools
import json
from pathlib import Path

import pytest
import torch
from PIL import Image

from modules.nodes.image import images_editing_breakpoint as breakpoint
from modules.tests.page import heard  # noqa: F401
from modules.tests.run_node import run_node
from modules.utils.helpers.editing.context import get_editing_context
from modules.utils.helpers.editing.dataset import (
    apply_editor_config_to_dataset,
    build_editor_config_from_dataset,
    normalize_editor_image_entries,
)
from modules.utils.helpers.editing.sessions import session as sessions


ENTRIES = [{"id": "one", "label": "First panel"}, {"id": "two", "label": "Second panel"}]


def test_breakpoint_published_schema_unchanged():
    node = breakpoint.LF_ImagesEditingBreakpoint
    inputs = node.INPUT_TYPES()
    declared = [(place, name, spec[0], dict(spec[1]))
                for place in ("required", "optional") for name, spec in inputs[place].items()]
    assert declared == [
        ("required", "image", "IMAGE", {"tooltip": "Batch of images."}),
        ("optional", "model", "MODEL", {"tooltip": "Optional diffusion model reused by inpaint edits."}),
        ("optional", "clip", "CLIP", {"tooltip": "Optional CLIP encoder reused by inpaint edits."}),
        ("optional", "vae", "VAE", {"tooltip": "Optional VAE reused by inpaint edits."}),
        ("optional", "positive_conditioning", "CONDITIONING",
         {"tooltip": "Optional positive conditioning to reuse during inpaint edits."}),
        ("optional", "negative_conditioning", "CONDITIONING",
         {"tooltip": "Optional negative conditioning to reuse during inpaint edits."}),
        ("optional", "wd14_tagger", "TAGGER",
         {"tooltip": "Optional WD14 tagger (HF or ONNX) reused by inpaint edits."}),
        ("optional", "config", "JSON",
         {"tooltip": "Optional image editor configuration JSON (navigation/defaults/selection)."}),
        ("optional", "ui_widget", "LF_IMAGE_EDITOR", {"default": {}}),
    ]
    assert tuple(node.RETURN_TYPES) == ("IMAGE", "IMAGE", "IMAGE", "IMAGE", "JSON")
    assert tuple(node.RETURN_NAMES) == ("image", "image_list", "orig_image", "orig_image_list", "config")
    assert tuple(node.OUTPUT_IS_LIST) == (False, True, False, True, False)


@pytest.mark.parametrize("entries", [[], ENTRIES[:1], [ENTRIES[0], ENTRIES[0]], [{"id": "", "label": "x"}, ENTRIES[1]], None])
def test_invalid_entries_fail(entries):
    with pytest.raises(ValueError, match="image_entries"):
        normalize_editor_image_entries(entries, 2)


def test_labels_order_snapshot_identity_and_legacy_collection(tmp_path, monkeypatch):
    for name, color in [("red.png", (255, 0, 0, 64)), ("blue.png", (0, 0, 255, 128)), ("edited.png", (0, 255, 0, 64))]:
        Image.new("RGBA", (2, 2), color).save(tmp_path / name)
    from modules.tests.path_roots import open_root

    open_root(monkeypatch, tmp_path)  # the test's temp folder stands in for ComfyUI's
    monkeypatch.setattr(sessions, "get_comfy_dir", lambda _: str(tmp_path))
    dataset = {"context_id": str(tmp_path / "session.json"), "nodes": [
        {"id": str(index), "cells": {"lfImage": {"value": f"/view?filename={name}&type=temp", "htmlProps": {"id": name}}}}
        for index, name in enumerate(["red.png", "blue.png"])
    ]}
    config = {"image_entries": copy.deepcopy(ENTRIES), "defaults": {"brush": {"size": 20}}}
    apply_editor_config_to_dataset(dataset, config)
    assert build_editor_config_from_dataset(dataset)["image_entries"] == ENTRIES
    assert dataset["nodes"][0]["cells"]["lfImage"]["htmlProps"]["title"] == "First panel"
    captioned_cell = dataset["nodes"][0]["cells"]["lfImage"]
    assert "content: attr(title)" in captioned_cell["lfStyle"]
    assert "pointer-events: none" in captioned_cell["lfStyle"]
    assert "First panel" not in captioned_cell["lfStyle"]
    assert captioned_cell["lfHtmlAttributes"]["alt"] == "First panel"
    session = sessions.EditingSession("entry-test")
    session.bind_dataset_context(dataset, default_status="pending")
    session.register_context(dataset, holds_graph=True)
    # Save snapshot updates only the existing cell URLs, preserving node identity.
    cell = dataset["nodes"][0]["cells"]["lfImage"]
    cell["value"] = cell["lfValue"] = "/view?filename=edited.png&type=temp"
    dataset["nodes"].reverse()
    result = session.collect_results(dataset)
    assert result.image_list[0][0, 0, 0, :3].tolist() == [0, 1, 0]
    assert result.image_list[1][0, 0, 0, :3].tolist() == [0, 0, 1]
    assert result.image_list[0].shape == (1, 2, 2, 4)
    assert float(result.image_list[0][0, 0, 0, 3]) == pytest.approx(64 / 255)
    assert sessions.EditingSession("legacy").collect_results(dataset).image_list[0][0, 0, 0, :3].tolist() == [0, 0, 1]
    for nodes, message in [
        (dataset["nodes"][:1], "deleted"),
        ([dataset["nodes"][0]] * 2, "duplicate"),
        ([{"id": "unexpected"}], "unexpected"),
    ]:
        with pytest.raises(ValueError, match=message):
            session.collect_results({**dataset, "nodes": nodes})
    session.cleanup(dataset)


@pytest.mark.parametrize("query", ["filename=../outside/secret.png&type=temp",
                                   "filename=secret.png&subfolder=../outside&type=temp",
                                   "filename={absolute}&type=temp"])
def test_an_image_url_cannot_reach_outside_the_roots(tmp_path, monkeypatch, query):
    from modules.tests.path_roots import open_root

    (tmp_path / "temp").mkdir()
    (tmp_path / "outside").mkdir()
    Image.new("RGBA", (2, 2), (255, 0, 0, 255)).save(tmp_path / "outside" / "secret.png")
    open_root(monkeypatch, tmp_path / "temp")
    monkeypatch.setattr(sessions, "get_comfy_dir", lambda _: str(tmp_path / "temp"))
    url = "/view?" + query.format(absolute=(tmp_path / "outside" / "secret.png").as_posix())
    dataset = {"nodes": [{"id": "0", "cells": {"lfImage": {"value": url}}}]}
    with pytest.raises(ValueError, match=r"could not be loaded: image url: .*lf_nodes_roots"):
        sessions.EditingSession("escape").collect_results(dataset)


@pytest.fixture
def editor(tmp_path, monkeypatch):
    """A stand-in for the person at the editor, beside a real editing session in the test's folder.

    It holds on to what it was shown, paints the first picture green, sets a brush and says it is done; ``leaves`` says
    otherwise.
    """

    from modules.tests.path_roots import open_root

    paths = importlib.import_module("modules.utils.helpers.comfy.resolve_filepath")
    open_root(monkeypatch, tmp_path)
    monkeypatch.setattr(sessions, "get_comfy_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(paths, "get_comfy_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(paths, "get_save_image_path",
                        lambda filename_prefix, output_dir, **_: (output_dir, "shown", 0, "", filename_prefix))
    seen: dict = {"leaves": None}

    def wait(session, dataset, **_):
        identifier = dataset["context_id"]
        with open(identifier, encoding="utf-8") as stored:
            seen.update(shown=json.load(stored), context=dict(get_editing_context(identifier)), context_id=identifier)
        if seen["leaves"]:
            raise seen["leaves"]
        Image.new("RGB", (2, 2), (0, 255, 0)).save(tmp_path / "edited.png")
        cell = dataset["nodes"][0]["cells"]["lfImage"]
        cell["value"] = cell["lfValue"] = "/view?filename=edited.png&type=temp"
        dataset["defaults"] = {**dataset.get("defaults", {}), "tool": "brush"}
        return dataset

    monkeypatch.setattr(sessions.EditingSession, "wait_for_completion", wait)
    return seen


def pictures():
    return torch.stack([torch.full((2, 2, 3), level) for level in (0.0, 1.0)])


def test_breakpoint_gives_what_its_editor_leaves_and_tells_the_page(editor, heard, tmp_path):
    positive, negative = [[torch.zeros(1), {"a": 1}]], [[torch.ones(1), {"b": 2}]]
    config = {"image_entries": copy.deepcopy(ENTRIES), "defaults": {"brush": {"size": 20}}}

    given = run_node(breakpoint.LF_ImagesEditingBreakpoint, node_id="463", image=pictures(), model="a model",
                     clip="a clip", vae="a vae", positive_conditioning=positive, negative_conditioning=negative,
                     wd14_tagger="a tagger", config=config,
                     ui_widget={"defaults": {"unread": True}})  # the config that is fed wins over the widget's

    image, image_list, original, original_list, config_out = given
    assert image.shape == (2, 2, 2, 3) and image[0, 0, 0].tolist() == [0, 1, 0]
    assert torch.equal(image[1:], pictures()[1:])
    assert torch.equal(torch.cat(image_list), image)
    assert torch.equal(original, pictures()) and torch.equal(torch.cat(original_list), pictures())
    assert config_out == {"image_entries": ENTRIES, "defaults": {"brush": {"size": 20}, "tool": "brush"}}

    shown, context = editor["shown"], editor["context"]
    assert [(node["id"], node["value"]) for node in shown["nodes"]] == [("one", "First panel"), ("two", "Second panel")]
    assert shown["prefix"] == "edit_breakpoint" and shown["lf_node_id"] == "463"
    assert context["node_id"] == "463" and context["node_event"] == "imageseditingbreakpoint"
    assert context["holds_graph"] is True
    assert (context["model"], context["clip"], context["vae"], context["wd14_tagger"]) == (
        "a model", "a clip", "a vae", "a tagger")
    assert context["positive_conditioning"] == positive and context["negative_conditioning"] == negative
    assert heard == [("lf-imageseditingbreakpoint", {"value": editor["context_id"], "node": "463"})]
    assert get_editing_context(editor["context_id"]) is None and not Path(editor["context_id"]).exists()


def test_breakpoint_reads_its_widget_when_no_config_is_fed(editor, heard):
    widget = json.dumps({"navigation": {"isTreeOpen": True}, "defaults": {"brush": {"size": 3}}, "nodes": []})

    *_, config_out = run_node(breakpoint.LF_ImagesEditingBreakpoint, node_id="463", image=pictures(), ui_widget=widget)

    assert config_out == {"navigation": {"isTreeOpen": True}, "defaults": {"brush": {"size": 3}, "tool": "brush"}}
    assert editor["shown"]["navigation"] == {"isTreeOpen": True}
    assert editor["context"]["model"] is None and editor["context"]["positive_conditioning"] is None


def test_breakpoint_closes_its_session_when_the_wait_fails(editor, heard):
    editor["leaves"] = RuntimeError("the editor left")

    with pytest.raises(RuntimeError, match="the editor left"):
        run_node(breakpoint.LF_ImagesEditingBreakpoint, node_id="463", image=pictures())

    assert get_editing_context(editor["context_id"]) is None and not Path(editor["context_id"]).exists()


def test_breakpoint_removes_what_its_own_earlier_runs_left(editor, heard, tmp_path, monkeypatch):
    """A run's pictures stay through the node's next run and go with the one after; another node's runs leave them."""

    paths = importlib.import_module("modules.utils.helpers.comfy.resolve_filepath")
    counter = itertools.count()
    monkeypatch.setattr(paths, "get_save_image_path",
                        lambda filename_prefix, output_dir, **_: (output_dir, "shown", next(counter), "", filename_prefix))
    monkeypatch.setattr(breakpoint.LF_ImagesEditingBreakpoint, "_temp_caches", {})

    def saved_by_a_run_of(node_id):
        before = set(tmp_path.rglob("shown*.PNG"))
        run_node(breakpoint.LF_ImagesEditingBreakpoint, node_id=node_id, image=pictures())
        return set(tmp_path.rglob("shown*.PNG")) - before

    first = saved_by_a_run_of("1")
    assert first

    saved_by_a_run_of("1")
    saved_by_a_run_of("2")
    saved_by_a_run_of("2")
    assert all(path.exists() for path in first)

    saved_by_a_run_of("1")
    assert not any(path.exists() for path in first)
