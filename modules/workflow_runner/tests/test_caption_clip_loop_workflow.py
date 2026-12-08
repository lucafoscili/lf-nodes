"""Offline graph and input contracts of caption_clip_loop: no model, LM Studio, GPU or ComfyUI."""

from __future__ import annotations

from types import SimpleNamespace

from PIL import Image
import pytest

from modules.tests.path_roots import open_root
from modules.utils.allowed_path import PathOutsideRoots
from modules.workflow_runner.services.lifecycle import build_output_manifest
from modules.workflow_runner.services.registry import InputValidationError
from modules.workflow_runner.workflows import _WORKFLOW_MODULES
from modules.workflow_runner.workflows import caption_clip_loop as clip
from modules.workflow_runner.workflows import utils as workflow_utils

NATIVE = "http://127.0.0.1:1234/api/v1/chat"


@pytest.fixture(autouse=True)
def lm_studio(monkeypatch):
    import modules.workflow_runner.config as config

    settings = SimpleNamespace(WORKFLOW_RUNNER_LMS_ENDPOINT=NATIVE)
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    return settings


@pytest.fixture(autouse=True)
def comfy_folders(tmp_path, monkeypatch):
    """ComfyUI's input, temp and output folders under the test's own, which is opened to LF Nodes as a user lists a
    folder in lf_nodes_roots.txt."""
    import folder_paths

    roots = {kind: tmp_path / "comfy" / kind for kind in ("input", "temp", "output")}
    for kind, root in roots.items():
        root.mkdir(parents=True)
        monkeypatch.setattr(folder_paths, f"get_{kind}_directory", lambda root=root: str(root))
    monkeypatch.setattr(workflow_utils, "_comfy_image_directories", lambda: tuple(roots.items()))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    open_root(monkeypatch, tmp_path)
    return roots


def _frames(folder, count, size=(288, 512)):
    folder.mkdir(parents=True, exist_ok=True)
    for n in range(1, count + 1):
        Image.new("RGB", size, (n * 10, 0, 0)).save(folder / f"frame-{n:03}.png")
    (folder / "notes.json").write_text("{}", encoding="utf-8")
    return folder


def _configured(inputs):
    graph = clip.WORKFLOW.load_prompt()
    clip.WORKFLOW.configure_prompt(graph, inputs)
    return graph


def test_the_block_is_shipped_with_its_inputs_and_outputs() -> None:
    assert "caption_clip_loop" in _WORKFLOW_MODULES
    assert clip.WORKFLOW.id == "caption_clip_loop"
    assert [cell.id for cell in clip.WORKFLOW.inputs] == [
        "dir", "fps", "loop_format", "columns", "prompt", "name_prompt", "model", "release", "caption_reasoning",
    ]
    assert [(cell.id, cell.node_id) for cell in clip.WORKFLOW.outputs] == [
        ("loop", "loop"), ("caption", "caption_out"), ("name", "name_out"), ("sheet", "sheet"),
    ]
    assert all(cell.description for cell in (*clip.WORKFLOW.inputs, *clip.WORKFLOW.outputs))
    graph = clip.WORKFLOW.load_prompt()
    assert {graph[cell.node_id]["class_type"] for cell in clip.WORKFLOW.outputs} == {
        "LF_AnimatedGrid", "LF_DisplayString", "LF_ImageGrid"}, "each output an output node, as the Runner requires"


def test_one_clips_frames_are_looped_slowly_laid_on_a_sheet_said_and_named(tmp_path) -> None:
    folder = _frames(tmp_path / "wave", 8)
    graph = _configured({"dir": f" {folder} "})
    assert graph["frames"]["inputs"]["dir"] == str(folder) and graph["frames"]["inputs"]["cache_images"] is False
    loop = graph["loop"]["inputs"]
    assert loop["image"] == ["frames", 0], "the frames as one batch: one cell"
    assert loop["fps"] == 4.0 and loop["save_webp"] is True and loop["save_gif"] is False
    assert (loop["cell_width"], loop["cell_height"], loop["gap_px"]) == (0, 0, 0), "the frames' own shape, no border"
    assert loop["filename_prefix"].startswith("LF_Nodes/CaptionClipLoop/")
    sheet = graph["sheet"]["inputs"]
    assert sheet["image"] == ["frames", 1], "the frames as a list, in order"
    assert (len(sheet["dataset"]["columns"]), len(sheet["dataset"]["nodes"])) == (4, 2), "eight frames, four a row"
    assert (sheet["cell_width"], sheet["cell_height"]) == (288, 512), "a cell the first frame's shape"
    caption, name = graph["caption"]["inputs"], graph["name"]["inputs"]
    assert caption["prompt"].startswith("These 8 frames") and "{frames}" not in caption["prompt"]
    assert caption["image"] == ["sheet", 0] and caption["model"] == "" and caption["reasoning"] == "off"
    assert name["prompt"] == ["caption", 0] and name["reasoning"] == "off" and name["system_message"]
    assert {caption["url"], name["url"]} == {NATIVE}
    assert "model" not in graph and "release" not in graph, "no model named: the one LM Studio holds says it"
    assert graph["caption_out"]["inputs"]["string"] == ["caption", 0]
    assert graph["name_out"]["inputs"]["string"] == ["name", 0]


def test_a_named_model_is_loaded_and_let_go_after_the_name_unless_kept(tmp_path) -> None:
    folder = _frames(tmp_path / "a", 4)
    graph = _configured({"dir": str(folder), "model": " vision/model "})
    assert graph["model"]["inputs"]["model"] == "vision/model" and graph["model"]["inputs"]["url"] == NATIVE
    assert graph["caption"]["inputs"]["model"] == ["model", 0] and graph["name"]["inputs"]["model"] == ["model", 0]
    assert graph["release"]["inputs"]["prompt"] == ["name", 0] and graph["release"]["inputs"]["url"] == NATIVE
    assert graph["name_out"]["inputs"]["string"] == ["release", 0], "its name read once the model is let go"
    kept = _configured({"dir": str(folder), "model": "vision/model", "release": False})
    assert "release" not in kept and kept["name_out"]["inputs"]["string"] == ["name", 0]
    assert len(kept["sheet"]["inputs"]["dataset"]["nodes"]) == 1


def test_the_callers_words_pace_format_and_sheet_are_honoured(tmp_path) -> None:
    folder = _frames(tmp_path / "a", 6, size=(1024, 512))
    graph = _configured({"dir": str(folder), "fps": "12", "loop_format": "gif", "columns": 3,
                         "prompt": "Say what the {frames} frames show.", "name_prompt": "Name it.",
                         "caption_reasoning": "on"})
    assert graph["loop"]["inputs"]["fps"] == 12.0
    assert graph["loop"]["inputs"]["save_gif"] is True and graph["loop"]["inputs"]["save_webp"] is False
    sheet = graph["sheet"]["inputs"]
    assert (len(sheet["dataset"]["columns"]), len(sheet["dataset"]["nodes"])) == (3, 2)
    assert (sheet["cell_width"], sheet["cell_height"]) == (512, 256), "fitted to 512 px on its longer side"
    assert graph["caption"]["inputs"]["prompt"] == "Say what the 6 frames show."
    assert graph["caption"]["inputs"]["reasoning"] == "on" and graph["name"]["inputs"]["reasoning"] == "off"
    assert graph["name"]["inputs"]["system_message"] == "Name it."


@pytest.mark.parametrize("given", [
    {},
    {"dir": 7},
    {"dir": "{frame}"},
    {"dir": "{folder}", "fps": "fast"},
    {"dir": "{folder}", "fps": 0},
    {"dir": "{folder}", "fps": 51},
    {"dir": "{folder}", "loop_format": "mp4"},
    {"dir": "{folder}", "columns": 0},
    {"dir": "{folder}", "prompt": " "},
    {"dir": "{folder}", "name_prompt": 7},
    {"dir": "{folder}", "model": 7},
    {"dir": "{folder}", "release": "yes"},
    {"dir": "{folder}", "caption_reasoning": "deep"},
])
def test_what_it_cannot_honour_is_refused_by_its_input(tmp_path, given) -> None:
    folder = _frames(tmp_path / "a", 8)
    filled = {key: value.format(folder=folder, frame=folder / "frame-001.png") if isinstance(value, str) else value
              for key, value in given.items()}
    with pytest.raises(InputValidationError):
        _configured(filled)


def test_frames_the_sheet_cannot_hold_are_refused_by_name(tmp_path) -> None:
    with pytest.raises(ValueError, match="do not fill rows of 4"):
        _configured({"dir": str(_frames(tmp_path / "six", 6))})
    with pytest.raises(ValueError, match="holds 0 frames"):
        _configured({"dir": str(_frames(tmp_path / "none", 0))})
    with pytest.raises(ValueError, match="holds 20 frames"):
        _configured({"dir": str(_frames(tmp_path / "many", 20))})


def test_its_frames_are_what_load_images_reads(tmp_path) -> None:
    # the cold reader (8 December 2026): .webp frames passed and Load Images read none; a stray .gif it reads was not
    # counted, so the sheet's matrix and the frames disagreed
    webp = tmp_path / "webp"
    webp.mkdir()
    for n in range(8):
        Image.new("RGB", (64, 64)).save(webp / f"frame-{n}.webp")
    with pytest.raises(ValueError, match="holds 0 frames"):
        _configured({"dir": str(webp)})
    mixed = _frames(tmp_path / "mixed", 7)
    Image.new("RGB", (288, 512)).save(mixed / "frame-008.gif")
    assert len(_configured({"dir": str(mixed)})["sheet"]["inputs"]["dataset"]["nodes"]) == 2, "eight, four a row"


def test_a_folder_outside_the_folders_lf_nodes_may_read_is_refused_before_it_is_listed(tmp_path_factory) -> None:
    elsewhere = _frames(tmp_path_factory.mktemp("elsewhere") / "clip", 8)
    with pytest.raises(PathOutsideRoots):
        _configured({"dir": str(elsewhere)})


def test_a_folder_that_is_not_there_is_refused_naming_it(tmp_path) -> None:
    for missing in (tmp_path / "missing", "relative/missing/folder"):
        with pytest.raises(FileNotFoundError, match="missing"):
            _configured({"dir": str(missing)})


def test_a_relative_folder_is_read_from_comfys_input(comfy_folders) -> None:
    _frames(comfy_folders["input"] / "clips" / "wave", 4)
    graph = _configured({"dir": "clips/wave"})
    assert graph["frames"]["inputs"]["dir"] == str((comfy_folders["input"] / "clips" / "wave").resolve())


def test_an_endpoint_that_cannot_turn_reasoning_off_is_refused(tmp_path, lm_studio) -> None:
    lm_studio.WORKFLOW_RUNNER_LMS_ENDPOINT = "http://127.0.0.1:1234/v1/chat/completions"
    with pytest.raises(ValueError, match="WORKFLOW_RUNNER_LMS_ENDPOINT"):
        _configured({"dir": str(_frames(tmp_path / "a", 8))})


def test_the_loop_comes_back_as_a_file_a_client_can_select() -> None:
    manifest = build_output_manifest("submission-1", "prompt-1", {"body": {"payload": {
        "preferred_output": "loop",
        "history": {"outputs": {"loop": {"lf_output": [{
            "dataset": {"nodes": []},
            "file_names": ["LF_Nodes/CaptionClipLoop/loop_00001_.webp"],
            "receipt": {},
        }]}}},
    }}})
    assert [(row["node_id"], row["media_type"], row["filename"]) for row in manifest["artifacts"]] == [
        ("loop", "image/webp", "loop_00001_.webp")]
