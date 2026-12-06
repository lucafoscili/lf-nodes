"""The image routes keep every folder and file they are given inside the folders LF Nodes may touch."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from PIL import Image

from modules.tests.api.route_host import FormRequest, host, route_module  # noqa: F401 (fixtures)
from modules.utils.allowed_path import EXTRA_ROOTS_KEY, allowed_roots


@pytest.fixture
def image_api(route_module):
    return route_module("image")


def _call(handler, form: dict[str, str]):
    return asyncio.run(handler(FormRequest(form)))


@pytest.mark.parametrize("route", ["get_images_in_directory", "explore_filesystem"])
def test_a_directory_outside_the_roots_is_refused_naming_the_setting(image_api, host, route) -> None:
    response = _call(getattr(image_api, route), {"directory": str(host["elsewhere"])})

    assert response.status == 403
    assert EXTRA_ROOTS_KEY in response.text


def test_a_directory_in_an_opened_root_is_listed(image_api, host, tmp_path, monkeypatch) -> None:
    import folder_paths

    shots = tmp_path / "projects" / "shots"
    shots.mkdir(parents=True)
    monkeypatch.setitem(folder_paths.folder_names_and_paths, EXTRA_ROOTS_KEY, ([str(tmp_path / "projects")], set()))

    response = _call(image_api.get_images_in_directory, {"directory": str(shots)})

    assert response.status == 200


def test_a_tree_node_outside_the_roots_is_refused(image_api, host) -> None:
    response = _call(
        image_api.explore_filesystem,
        {"directory": str(host["input"]), "scope": "tree", "node": str(host["elsewhere"])},
    )

    assert response.status == 403
    assert EXTRA_ROOTS_KEY in response.text


def test_the_top_level_lists_the_allowed_folders_not_the_drives(image_api, host) -> None:
    response = _call(image_api.explore_filesystem, {"scope": "roots"})

    assert response.status == 200
    nodes = json.loads(response.text)["data"]["tree"]["nodes"]
    listed = {Path(json.loads(node["cells"]["lfCode"]["value"])["paths"]["resolved"]) for node in nodes}
    assert listed == {root for root in allowed_roots() if root.is_dir()}
    assert {node["value"] for node in nodes} == {"Input", "Output", "Temp", "User", "Models"}


def _process(image_api, host, monkeypatch, *, subfolder: str, settings: dict | None = None):
    source = host["temp"] / "source.png"
    Image.new("RGB", (2, 2), "red").save(source)
    monkeypatch.setattr(image_api, "resolve_url", lambda _url: ("source.png", "temp", subfolder))
    filtered = []

    def process_filter(_filter_type, image, _settings):
        filtered.append(image)
        return image, {}

    monkeypatch.setattr(image_api, "process_filter", process_filter)
    form = {"url": "/view", "type": "brightness", "settings": json.dumps(settings or {})}
    return _call(image_api.process_image, form), filtered


@pytest.mark.parametrize("escape", ["elsewhere", "input"])
def test_process_image_reads_only_inside_its_types_folder(image_api, host, monkeypatch, escape) -> None:
    Image.new("RGB", (2, 2), "blue").save(host[escape] / "source.png")

    response, filtered = _process(image_api, host, monkeypatch, subfolder=f"../../{host[escape].relative_to(host['temp'].parent.parent).as_posix()}")

    assert response.status == 403
    assert filtered == []


def test_process_image_writes_nothing_outside_the_roots(image_api, host, monkeypatch) -> None:
    settings = {"subfolder": str(host["elsewhere"]), "filename": "out.png", "resource_type": "temp"}

    response, _filtered = _process(image_api, host, monkeypatch, subfolder="", settings=settings)

    assert response.status == 403
    assert EXTRA_ROOTS_KEY in response.text
    assert list(host["elsewhere"].iterdir()) == []


def test_process_image_writes_a_named_file_into_a_subfolder_of_its_type(image_api, host, monkeypatch) -> None:
    settings = {"subfolder": "edits", "filename": "out.png", "resource_type": "temp"}

    response, _filtered = _process(image_api, host, monkeypatch, subfolder="", settings=settings)

    assert response.status == 200
    assert (host["temp"] / "edits" / "out.png").is_file()
