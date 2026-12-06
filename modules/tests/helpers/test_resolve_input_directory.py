"""resolve_input_directory_path refuses an existing folder outside the folders LF Nodes may touch."""

from __future__ import annotations

import os

import pytest

import folder_paths
from modules.tests.path_roots import link_folder, open_root
from modules.utils.helpers.comfy import resolve_input_directory as resolver
from modules.utils.allowed_path import ROOTS_FILE, PathOutsideRoots


@pytest.fixture
def host(tmp_path, monkeypatch):
    dirs = {name: tmp_path / "comfy" / name for name in ("input", "output", "temp", "user")}
    for path in dirs.values():
        path.mkdir(parents=True)
    for name, path in dirs.items():
        monkeypatch.setattr(folder_paths, f"get_{name}_directory", lambda path=path: str(path))
    monkeypatch.setattr(folder_paths, "base_path", str(tmp_path / "comfy"), raising=False)
    monkeypatch.setattr(resolver, "get_comfy_dir", lambda kind: str(dirs[kind]))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return dict(dirs, elsewhere=elsewhere, tmp=tmp_path)


def test_an_existing_folder_outside_the_roots_is_refused_naming_the_roots_file(host) -> None:
    with pytest.raises(PathOutsideRoots, match=ROOTS_FILE):
        resolver.resolve_input_directory_path(str(host["elsewhere"]))


def test_a_folder_in_an_opened_root_is_external(host, monkeypatch) -> None:
    shots = host["tmp"] / "projects" / "shots"
    shots.mkdir(parents=True)
    open_root(monkeypatch, host["tmp"] / "projects")

    assert resolver.resolve_input_directory_path(str(shots)) == (os.path.abspath(shots), "", True)


def test_a_folder_inside_input_is_relative(host) -> None:
    (host["input"] / "clips").mkdir()

    resolved = resolver.resolve_input_directory_path("clips")

    assert resolved == (os.path.join(str(host["input"]), "clips"), "clips", False)


def test_a_relative_folder_is_read_from_input_never_the_working_directory(host, monkeypatch) -> None:
    # The working directory holds a 'clips' the user did not mean; input holds the one they did.
    working = host["tmp"] / "comfy"
    (working / "clips").mkdir()
    (host["input"] / "clips").mkdir()
    open_root(monkeypatch, working)
    monkeypatch.chdir(working)

    resolved = resolver.resolve_input_directory_path("clips")

    assert resolved == (os.path.join(str(host["input"]), "clips"), "clips", False)


def test_a_linked_subfolder_leading_out_of_the_roots_is_refused(host) -> None:
    link = host["input"] / "looks-local"
    link_folder(link, host["elsewhere"])

    with pytest.raises(PathOutsideRoots):
        resolver.resolve_input_directory_path("looks-local")
    with pytest.raises(PathOutsideRoots):
        resolver.resolve_input_directory_path(str(link))


class _FileField:
    """aiohttp's FileField as ``request.post()`` gives a file part."""
    name, filename = "directory", "a.png"


@pytest.mark.parametrize("value", [3, ["clips"], b"clips", _FileField(), "cl\0ips", "x" * 40000],
                         ids=["int", "list", "bytes", "file", "nul", "long"])
def test_a_value_that_is_no_path_is_refused(host, value) -> None:
    with pytest.raises(PathOutsideRoots, match="^directory: "):
        resolver.resolve_input_directory_path(value)


def test_an_external_preview_is_never_copied_through_a_link_out(host) -> None:
    (host["elsewhere"] / "secret.png").write_bytes(b"secret")
    link_folder(host["input"] / "looks-local", host["elsewhere"])

    with pytest.raises(PathOutsideRoots, match="^source: "):
        resolver.ensure_external_preview(str(host["input"] / "looks-local"), "secret.png")
    assert not (host["input"] / "_lf_external_previews").exists()
