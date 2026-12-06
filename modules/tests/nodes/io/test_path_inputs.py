"""The io nodes whose STRING input becomes a path read only inside the folders LF Nodes may touch."""
from __future__ import annotations

import json

import folder_paths
import pytest

from modules.nodes.io import load_file_once, load_local_json, region_extractor
from modules.tests.path_roots import open_root
from modules.utils.allowed_path import PathOutsideRoots
from modules.utils.helpers.logic import resolve_uploaded_filepath


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    for module in (load_file_once, load_local_json, region_extractor):
        monkeypatch.setattr(module, "safe_send_sync", lambda *_args, **_kwargs: None)


@pytest.fixture
def outside(tmp_path):
    folder = tmp_path / "outside"
    folder.mkdir()
    (folder / "secret.txt").write_text("secret", encoding="utf-8")
    (folder / "secret.json").write_text('{"secret": true}', encoding="utf-8")
    (folder / "secret.py").write_text("# region secret\nX = 1\n# endregion\n", encoding="utf-8")
    return folder


@pytest.fixture
def input_dir(tmp_path, monkeypatch):
    folder = tmp_path / "input"
    folder.mkdir()
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(folder))
    return folder


def _load_once(dir):
    return load_file_once.LF_LoadFileOnce().on_exec(dir=dir, subdir=False, strip_ext=True, enable_history=False,
                                                   filter="")


def _regions(dir):
    return region_extractor.LF_RegionExtractor().on_exec(dir=dir, subdir=False, enable_history=False, extension="py")


# region LF_LoadFileOnce
def test_load_file_once_refuses_a_dir_outside_the_roots(outside, input_dir):
    with pytest.raises(PathOutsideRoots, match=r"^dir: .*lf_nodes_roots"):
        _load_once(str(outside))
    with pytest.raises(PathOutsideRoots, match=r"^dir: "):
        _load_once("../outside")


def test_load_file_once_reads_a_dir_in_an_opened_root_and_relative_to_input(outside, input_dir, monkeypatch):
    open_root(monkeypatch, outside)
    assert _load_once(str(outside))[2] == "secret"
    (input_dir / "texts").mkdir()
    (input_dir / "texts" / "a.txt").write_text("hello", encoding="utf-8")
    assert _load_once("texts")[1:3] == ("hello", "a")
# endregion


# region LF_RegionExtractor
def test_region_extractor_refuses_a_dir_or_file_outside_the_roots(outside, input_dir):
    for given in (str(outside), str(outside / "secret.py")):
        with pytest.raises(PathOutsideRoots, match=r"^dir: "):
            _regions(given)


def test_region_extractor_reads_inside_an_opened_root(outside, input_dir, monkeypatch):
    open_root(monkeypatch, outside)
    regions, _ = _regions(str(outside / "secret.py"))
    assert [region["name"] for region in regions] == ["secret"]
# endregion


# region LF_LoadLocalJSON
@pytest.mark.parametrize("form", ["{}", "file://{}"])
def test_load_local_json_refuses_a_file_outside_the_roots(outside, input_dir, form):
    with pytest.raises(PathOutsideRoots, match=r"^url: "):
        load_local_json.LF_LoadLocalJSON().on_exec(url=form.format((outside / "secret.json").as_posix()))


def test_load_local_json_reads_an_opened_root_and_input_relative_files(outside, input_dir, monkeypatch):
    open_root(monkeypatch, outside)
    url = f"file://{(outside / 'secret.json').as_posix()}"
    assert load_local_json.LF_LoadLocalJSON().on_exec(url=url) == ({"secret": True},)
    (input_dir / "data.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert load_local_json.LF_LoadLocalJSON().on_exec(url="data.json") == ([1, 2],)
# endregion


# region resolve_uploaded_filepath
@pytest.mark.parametrize("name", ["../outside/secret.txt", "sub/../../outside/secret.txt"])
def test_an_uploaded_name_cannot_climb_out_of_its_directory(input_dir, outside, name):
    with pytest.raises(PathOutsideRoots, match=r"^file_name: "):
        resolve_uploaded_filepath(str(input_dir), name)


def test_an_absolute_uploaded_name_is_refused_even_inside_another_root(input_dir, tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    (other / "x.png").write_bytes(b"x")
    open_root(monkeypatch, other)
    with pytest.raises(PathOutsideRoots, match=r"^file_name: "):
        resolve_uploaded_filepath(str(input_dir), str(other / "x.png"))


def test_an_uploaded_name_resolves_inside_its_directory(input_dir):
    (input_dir / "My Photo.png").write_bytes(b"x")
    path, name = resolve_uploaded_filepath(str(input_dir), "My Photo.png")
    assert (path, name) == (str(input_dir / "My Photo.png"), "My Photo.png")
    path, name = resolve_uploaded_filepath(str(input_dir), "absent.png")
    assert (path, name) == (str(input_dir / "absent.png"), "absent.png")
# endregion


# region Links out of a root
@pytest.fixture
def linked_input(input_dir, outside):
    """input/texts holds a.txt and a.py and a junction or symlink ``out`` to the folder outside the roots."""
    from modules.tests.path_roots import link_folder

    texts = input_dir / "texts"
    texts.mkdir()
    (texts / "a.txt").write_text("mine", encoding="utf-8")
    (texts / "a.py").write_text("# region mine\nY = 2\n# endregion\n", encoding="utf-8")
    link_folder(texts / "out", outside)
    return texts


def test_load_file_once_never_walks_through_a_link_out_of_the_roots(linked_input):
    loaded = load_file_once.LF_LoadFileOnce().on_exec(dir="texts", subdir=True, strip_ext=True, enable_history=True,
                                                      filter="secret*")
    assert loaded[1:3] == (None, None)


def test_region_extractor_never_walks_through_a_link_out_of_the_roots(linked_input):
    regions, _ = region_extractor.LF_RegionExtractor().on_exec(dir="texts", subdir=True, enable_history=False,
                                                               extension="py")
    assert [region["name"] for region in regions] == ["mine"]


def test_an_uploaded_name_found_through_a_link_out_is_refused(input_dir, outside):
    from modules.tests.path_roots import link_folder

    # 'My Photo.png' climbs nowhere, but its sanitized twin on disk is a link out of the folder.
    link_folder(input_dir / "My_Photo.png", outside)
    with pytest.raises(PathOutsideRoots, match=r"^file_name: "):
        resolve_uploaded_filepath(str(input_dir), "My Photo.png")
# endregion
