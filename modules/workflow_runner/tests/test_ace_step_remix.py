"""Offline contracts for the opt-in ACE-Step remix vertical slice."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import types

import pytest

from modules.nodes.io import ace_step_remix as remix
from modules.tests.page import heard  # noqa: F401  (a fixture)
from modules.tests.run_node import run_node
from modules.workflow_runner.services.registry import InputValidationError
from modules.workflow_runner.workflows.ace_step_remix import WORKFLOW
from modules.workflow_runner.workflows import _WORKFLOW_MODULES


class _Response:
    def __init__(self, payload=None, content=b"", headers=None):
        self._payload = payload
        self._content = content
        self.headers = headers or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=0):
        yield self._content


class _HTTP:
    def __init__(self):
        self.posts = []
        self.gets = []
        self.queries = 0

    def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        if url.endswith("/release_task"):
            return _Response({"data": {"task_id": "job-1"}})
        self.queries += 1
        if self.queries == 1:
            return _Response({"data": [{"status": 0}]})
        return _Response({"data": [{"status": 1, "result": json.dumps([{"file": "/v1/audio?path=rendered.mp3"}])}]})

    def get(self, url, **kwargs):
        self.gets.append((url, kwargs))
        return _Response(content=b"fake-audio", headers={"Content-Length": "10"})


@pytest.fixture
def managed_roots(tmp_path, monkeypatch):
    roots = {name: tmp_path / name for name in ("input", "temp", "output")}
    for root in roots.values():
        root.mkdir()
    monkeypatch.setattr(remix.folder_paths, "get_input_directory", lambda: str(roots["input"]))
    monkeypatch.setattr(remix.folder_paths, "get_temp_directory", lambda: str(roots["temp"]))
    monkeypatch.setattr(remix.folder_paths, "get_output_directory", lambda: str(roots["output"]))
    source = roots["input"] / "reference.m4a"
    source.write_bytes(b"source")
    return roots, source


def _defaults(source):
    return dict(
        source_audio=str(source), mode="cover", style_prompt="warm synthwave",
        lyrics="", instrumental=True, audio_cover_strength=0.8,
        cover_noise_strength=0.15, repaint_start=0.0, repaint_end=-1.0,
        seed=42, inference_steps=8, guidance_scale=6.5, infer_method="ode",
        shift=1.0, output_format="mp3",
    )


def test_a_remix_gives_and_sends_exactly_this(managed_roots, monkeypatch, heard):
    roots, source = managed_roots
    http = _HTTP()
    monkeypatch.setenv("LF_ACESTEP_API_TOKEN", "secret")
    monkeypatch.setenv("LF_ACESTEP_API_URL", "http://127.0.0.1:8001/")
    monkeypatch.delenv("LF_ACESTEP_TIMEOUT_SECONDS", raising=False)
    monkeypatch.setattr(remix, "_HTTP", http)
    monkeypatch.setattr(remix, "_SLEEP", lambda _: None)
    monkeypatch.setattr(remix.uuid, "uuid4", lambda: types.SimpleNamespace(hex="a" * 32))
    controls = _defaults(source)
    controls.update(source_audio="reference.m4a", style_prompt="  warm synthwave \n", lyrics="la la")

    given = run_node(remix.LF_ACEStepRemix, **controls)

    name = f"{'a' * 32}.mp3"
    output_reference = f"lf-workflow-runner/ace-step/{name} [output]"
    receipt = {
        "schema": "lf.ace-step-remix.v1",
        "status": "completed",
        "task_id": "job-1",
        "source_reference": "reference.m4a [input]",
        "source_root": "input",
        "controls": {
            "audio_cover_strength": 0.8, "cover_noise_strength": 0.15, "repaint_start": 0.0, "repaint_end": -1.0,
            "seed": 42, "inference_steps": 8, "guidance_scale": 6.5, "shift": 1.0, "mode": "cover",
            "style_prompt": "warm synthwave", "lyrics": "la la", "instrumental": True, "infer_method": "ode",
            "output_format": "mp3",
        },
        "output_reference": output_reference,
        "bytes": 10,
        "sha256": hashlib.sha256(b"fake-audio").hexdigest(),
    }
    assert given == {
        "ui": {"audio": [{"filename": name, "subfolder": "lf-workflow-runner/ace-step", "type": "output"}]},
        "result": (output_reference, receipt),
    }
    assert list(given["result"][1]) == list(receipt)
    assert list(given["result"][1]["controls"]) == list(receipt["controls"])
    assert (roots["output"] / "lf-workflow-runner" / "ace-step" / name).read_bytes() == b"fake-audio"
    assert heard == []  # the page hears nothing from this node

    headers, timeout = {"Authorization": "Bearer secret"}, (10, 30)
    (release, request), *queries = http.posts
    handle = request["files"]["src_audio"][1]
    assert release == "http://127.0.0.1:8001/release_task"
    assert request == {
        "data": {
            "task_type": "cover", "prompt": "warm synthwave", "caption": "warm synthwave", "lyrics": "[Instrumental]",
            "audio_cover_strength": "0.8", "cover_noise_strength": "0.15", "repainting_start": "0.0",
            "repainting_end": "-1.0", "seed": "42", "use_random_seed": "false", "inference_steps": "8",
            "guidance_scale": "6.5", "infer_method": "ode", "shift": "1.0", "audio_format": "mp3", "batch_size": "1",
        },
        "files": {"src_audio": ("reference.m4a", handle,
                                mimetypes.guess_type("reference.m4a")[0] or "application/octet-stream")},
        "headers": headers,
        "timeout": timeout,
    }
    assert queries == [("http://127.0.0.1:8001/query_result",
                        {"json": {"task_id_list": ["job-1"]}, "headers": headers, "timeout": timeout})] * 2
    assert http.gets == [("http://127.0.0.1:8001/v1/audio?path=rendered.mp3",
                          {"headers": headers, "stream": True, "timeout": timeout})]


def test_cover_submission_is_multipart_and_returns_audio_ui_and_receipt(managed_roots, monkeypatch):
    roots, source = managed_roots
    http = _HTTP()
    monkeypatch.setenv("LF_ACESTEP_API_TOKEN", "secret")
    monkeypatch.setenv("LF_ACESTEP_API_URL", "http://127.0.0.1:8001")
    monkeypatch.setattr(remix, "_HTTP", http)
    monkeypatch.setattr(remix, "_SLEEP", lambda _: None)

    result = run_node(remix.LF_ACEStepRemix, **_defaults(source))

    release_url, request = http.posts[0]
    assert release_url.endswith("/release_task")
    assert request["headers"] == {"Authorization": "Bearer secret"}
    assert request["data"]["task_type"] == "cover"
    assert request["data"]["use_random_seed"] == "false"
    assert request["data"]["batch_size"] == "1"
    assert request["data"]["infer_method"] == "ode"
    assert request["data"]["shift"] == "1.0"
    assert "src_audio" not in request["data"]
    assert "duration" not in request["data"]
    assert request["files"]["src_audio"][0] == "reference.m4a"
    output_reference, receipt = result["result"]
    assert output_reference.endswith(" [output]")
    assert result["ui"]["audio"][0]["type"] == "output"
    assert receipt["schema"] == "lf.ace-step-remix.v1"
    assert receipt["source_reference"] == "reference.m4a [input]"
    assert (roots["output"] / "lf-workflow-runner" / "ace-step").is_dir()


def test_repaint_controls_are_sent_and_source_path_escape_is_rejected(managed_roots, monkeypatch, tmp_path):
    roots, source = managed_roots
    http = _HTTP()
    monkeypatch.setattr(remix, "_HTTP", http)
    monkeypatch.setattr(remix, "_SLEEP", lambda _: None)
    controls = _defaults(source)
    controls.update(mode="repaint", repaint_start=3.0, repaint_end=12.0, cover_noise_strength=0.4)
    run_node(remix.LF_ACEStepRemix, **controls)
    assert http.posts[0][1]["data"]["task_type"] == "repaint"
    assert http.posts[0][1]["data"]["repainting_start"] == "3.0"
    assert http.posts[0][1]["data"]["repainting_end"] == "12.0"

    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"no")
    controls["source_audio"] = str(outside)
    with pytest.raises(ValueError, match="inside ComfyUI"):
        run_node(remix.LF_ACEStepRemix, **controls)


def test_workflow_is_packaged_with_sensible_defaults():
    assert "ace_step_remix" in _WORKFLOW_MODULES
    assert [(cell.node_id, cell.id, cell.shape) for cell in WORKFLOW.inputs[:2]] == [
        ("reference", "youtube_url", "textfield"),
        ("remix", "mode", "select"),
    ]
    assert WORKFLOW.inputs[1].props == {
        "lfDataset": {
            "nodes": [
                {"id": "cover", "value": "Cover", "workflowValue": "cover"},
                {"id": "repaint", "value": "Repaint", "workflowValue": "repaint"},
            ],
        },
        "lfTextfieldProps": {"lfLabel": "Mode"},
        "lfValue": "cover",
    }
    assert WORKFLOW.inputs[2].props["lfValue"] == (
        "Atmospheric cinematic folk with warm strings, soft percussion, subtle synth pads, "
        "a somber nocturnal mood, moderate tempo, and clear expressive lead vocals."
    )
    prompt = WORKFLOW.load_prompt()
    WORKFLOW.configure_prompt(prompt, {
        "youtube_url": "https://youtu.be/ETPjddfrk_w",
        "mode": "repaint",
        "repaint_start": 1,
        "repaint_end": 8,
    })
    assert prompt["reference"]["inputs"] == {
        "youtube_url": "https://www.youtube.com/watch?v=ETPjddfrk_w",
        "media_kind": "audio_flac",
    }
    assert prompt["remix"]["inputs"]["mode"] == "repaint"
    assert prompt["remix"]["inputs"]["style_prompt"] == WORKFLOW.inputs[2].props["lfValue"]
    assert prompt["remix"]["inputs"]["source_audio"] == ["reference", 0]
    assert prompt["remix"]["inputs"]["infer_method"] == "ode"
    assert prompt["remix"]["inputs"]["shift"] == 3.0
    assert prompt["remix"]["inputs"]["output_format"] == "flac"
    assert remix.LF_ACEStepRemix.INPUT_TYPES()["required"]["output_format"][1]["default"] == "flac"

    assert [(cell.node_id, cell.id, cell.shape) for cell in WORKFLOW.outputs] == [
        ("remix", "audio", "masonry"),
        ("output_reference", "output_reference", "code"),
        ("receipt", "receipt", "code"),
    ]
    assert prompt["output_reference"]["inputs"] == {
        "ui_widget": "",
        "string": ["remix", 0],
    }
    assert prompt["receipt"]["inputs"] == {
        "ui_widget": "",
        "json_input": ["remix", 1],
    }


@pytest.mark.parametrize(
    "youtube_url",
    [
        "",
        "https://youtu.be/ETPjddfrk_w?t=30",
        "https://www.youtube.com/shorts/ETPjddfrk_w",
        42,
    ],
)
def test_packaged_workflow_rejects_invalid_youtube_sources(youtube_url):
    with pytest.raises(InputValidationError) as exc:
        WORKFLOW.configure_prompt(WORKFLOW.load_prompt(), {"youtube_url": youtube_url})

    assert exc.value.input_name == "youtube_url"


def test_timeout_is_configurable_and_bounded(monkeypatch):
    monkeypatch.delenv("LF_ACESTEP_TIMEOUT_SECONDS", raising=False)
    assert remix._poll_timeout_seconds() == 3600

    monkeypatch.setenv("LF_ACESTEP_TIMEOUT_SECONDS", "7200")
    assert remix._poll_timeout_seconds() == 7200

    for value in ("0", "86401", "not-a-number"):
        monkeypatch.setenv("LF_ACESTEP_TIMEOUT_SECONDS", value)
        with pytest.raises(ValueError, match="LF_ACESTEP_TIMEOUT_SECONDS"):
            remix._poll_timeout_seconds()


def test_random_seed_mode_is_explicit(managed_roots, monkeypatch):
    _, source = managed_roots
    http = _HTTP()
    monkeypatch.setattr(remix, "_HTTP", http)
    monkeypatch.setattr(remix, "_SLEEP", lambda _: None)
    controls = _defaults(source)
    controls["seed"] = -1

    run_node(remix.LF_ACEStepRemix, **controls)

    assert http.posts[0][1]["data"]["use_random_seed"] == "true"
