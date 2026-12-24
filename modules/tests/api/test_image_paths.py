"""The image routes keep every folder and file they are given inside the folders LF Nodes may touch."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from PIL import Image

from modules.tests.api.route_host import FormRequest, host, route_module  # noqa: F401 (fixtures)
from modules.tests.path_roots import link_folder, open_root
from modules.utils.allowed_path import ROOTS_FILE, allowed_roots


@pytest.fixture
def image_api(route_module):
    return route_module("image")


def _call(handler, form: dict[str, str]):
    return asyncio.run(handler(FormRequest(form)))


@pytest.mark.parametrize("route", ["get_images_in_directory", "explore_filesystem"])
def test_a_directory_outside_the_roots_is_refused_naming_the_setting(image_api, host, route) -> None:
    response = _call(getattr(image_api, route), {"directory": str(host["elsewhere"])})

    assert response.status == 403
    assert ROOTS_FILE in response.text


def test_a_directory_in_an_opened_root_is_listed(image_api, host, tmp_path, monkeypatch) -> None:
    shots = tmp_path / "projects" / "shots"
    shots.mkdir(parents=True)
    open_root(monkeypatch, tmp_path / "projects")

    response = _call(image_api.get_images_in_directory, {"directory": str(shots)})

    assert response.status == 200


def test_a_tree_node_outside_the_roots_is_refused(image_api, host) -> None:
    response = _call(
        image_api.explore_filesystem,
        {"directory": str(host["input"]), "scope": "tree", "node": str(host["elsewhere"])},
    )

    assert response.status == 403
    assert ROOTS_FILE in response.text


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
    assert ROOTS_FILE in response.text
    assert list(host["elsewhere"].iterdir()) == []


def test_process_image_reads_a_rooted_subfolder_as_rooted_on_every_system(image_api, host, monkeypatch) -> None:
    # A leading separator was stripped, so on Linux the absolute subfolder above became temp's own subfolder and the
    # write went through (publish run 47775905012); "/x" is rooted on Windows too, at the drive of the type's folder.
    rooted = "/" + host["elsewhere"].as_posix().split(":", 1)[-1].lstrip("/")
    settings = {"subfolder": rooted, "filename": "out.png", "resource_type": "temp"}

    response, _filtered = _process(image_api, host, monkeypatch, subfolder="", settings=settings)

    assert response.status == 403
    assert not any(host["temp"].rglob("out.png"))


def test_process_image_writes_a_named_file_into_a_subfolder_of_its_type(image_api, host, monkeypatch) -> None:
    settings = {"subfolder": "edits", "filename": "out.png", "resource_type": "temp"}

    response, _filtered = _process(image_api, host, monkeypatch, subfolder="", settings=settings)

    assert response.status == 200
    assert (host["temp"] / "edits" / "out.png").is_file()


class _FileField:
    """aiohttp's FileField as ``request.post()`` gives a file part."""
    name, filename = "directory", "a.png"


@pytest.mark.parametrize("route", ["get_images_in_directory", "explore_filesystem"])
@pytest.mark.parametrize("directory", [_FileField(), "in\0put", "x" * 40000], ids=["file", "nul", "long"])
def test_a_directory_that_is_no_path_is_refused_not_failed(image_api, host, route, directory) -> None:
    response = _call(getattr(image_api, route), {"directory": directory})

    assert response.status == 403


@pytest.mark.parametrize("node", [_FileField(), "in\0put"], ids=["file", "nul"])
def test_a_tree_node_that_is_no_path_is_refused_not_failed(image_api, host, node) -> None:
    response = _call(image_api.explore_filesystem, {"directory": str(host["input"]), "scope": "tree", "node": node})

    assert response.status == 403


def _tree_names(response) -> set[str]:
    return {node["value"] for node in json.loads(response.text)["data"]["tree"]["nodes"]}


def test_the_tree_never_lists_a_folder_linked_out_of_the_roots(image_api, host) -> None:
    (host["input"] / "shots").mkdir()
    link_folder(host["input"] / "looks-local", host["elsewhere"])
    (host["elsewhere"] / "inner").mkdir()

    tree = _call(image_api.explore_filesystem, {"directory": str(host["input"]), "scope": "tree"})
    roots = _call(image_api.explore_filesystem, {"scope": "roots"})

    assert _tree_names(tree) == {"shots"}
    input_root = next(node for node in json.loads(roots.text)["data"]["tree"]["nodes"] if node["value"] == "Input")
    assert json.loads(input_root["cells"]["lfCode"]["value"])["hasChildren"] is True
    assert "1 folders" in input_root["cells"]["items"]["value"]


def test_the_image_list_never_shows_a_file_linked_out_of_the_roots(image_api, host, monkeypatch) -> None:
    import os

    Image.new("RGB", (2, 2), "red").save(host["elsewhere"] / "secret.png")
    Image.new("RGB", (2, 2), "red").save(host["input"] / "mine.png")
    try:
        os.symlink(host["elsewhere"] / "secret.png", host["input"] / "leak.png")
    except OSError as exc:
        pytest.skip(f"File symlinks need a privilege this host lacks (junctions link folders only): {exc}")
    monkeypatch.setattr(image_api, "create_masonry_node", lambda name, url, index: {"value": name})

    nodes = image_api._list_image_nodes(str(host["input"]), "", is_external=False)

    assert [node["value"] for node in nodes] == ["mine.png"]


@pytest.mark.parametrize("resource_type", ["user", "base", "backup"])
def test_process_image_saves_only_into_input_output_or_temp(image_api, host, monkeypatch, resource_type) -> None:
    settings_file = host["user"] / "comfy.settings.json"
    settings_file.write_text("{}", encoding="utf-8")
    settings = {"filename": "comfy.settings.json", "resource_type": resource_type}

    response, _filtered = _process(image_api, host, monkeypatch, subfolder="", settings=settings)

    assert response.status == 400
    assert settings_file.read_text(encoding="utf-8") == "{}"


def test_the_page_s_folder_walks_leave_the_event_loop_free(image_api, host, monkeypatch) -> None:
    # A cache of 220,000 previews walked on the loop kept Core from answering anyone for over three minutes.
    import asyncio
    import importlib
    import threading

    preview_api = importlib.import_module("modules.api.preview")
    walked: dict[str, int] = {}
    monkeypatch.setattr(image_api, "_build_root_tree_dataset",
                        lambda: walked.setdefault("tree", threading.get_ident()) and {})
    monkeypatch.setattr(preview_api, "get_comfy_dir", lambda kind: str(host[kind]))
    monkeypatch.setattr(preview_api, "_folder_size",
                        lambda folder: walked.setdefault("previews", threading.get_ident()) and (7, 1))

    async def ask() -> int:
        await image_api.explore_filesystem(FormRequest({"directory": "", "scope": "roots"}))
        await preview_api.get_preview_stats(FormRequest({}))
        return threading.get_ident()

    loop = asyncio.run(ask())
    assert set(walked) == {"tree", "previews"}
    assert loop not in walked.values()
