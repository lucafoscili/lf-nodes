"""resolve_input_directory_path refuses an existing folder outside the folders LF Nodes may touch."""

from __future__ import annotations

import os

import pytest

import folder_paths
from modules.utils.helpers.comfy import resolve_input_directory as resolver
from modules.utils.helpers.comfy.allowed_path import EXTRA_ROOTS_KEY, PathOutsideRoots


@pytest.fixture
def host(tmp_path, monkeypatch):
    dirs = {name: tmp_path / "comfy" / name for name in ("input", "output", "temp", "user")}
    for path in dirs.values():
        path.mkdir(parents=True)
    for name, path in dirs.items():
        monkeypatch.setattr(folder_paths, f"get_{name}_directory", lambda path=path: str(path))
    monkeypatch.setattr(resolver, "get_comfy_dir", lambda kind: str(dirs[kind]))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return dict(dirs, elsewhere=elsewhere, tmp=tmp_path)


def test_an_existing_folder_outside_the_roots_is_refused_naming_the_setting(host) -> None:
    with pytest.raises(PathOutsideRoots, match=EXTRA_ROOTS_KEY):
        resolver.resolve_input_directory_path(str(host["elsewhere"]))


def test_a_folder_in_an_opened_root_is_external(host, monkeypatch) -> None:
    shots = host["tmp"] / "projects" / "shots"
    shots.mkdir(parents=True)
    monkeypatch.setitem(folder_paths.folder_names_and_paths, EXTRA_ROOTS_KEY, ([str(host["tmp"] / "projects")], set()))

    assert resolver.resolve_input_directory_path(str(shots)) == (os.path.abspath(shots), "", True)


def test_a_folder_inside_input_is_relative(host) -> None:
    (host["input"] / "clips").mkdir()

    resolved = resolver.resolve_input_directory_path("clips")

    assert resolved == (os.path.join(str(host["input"]), "clips"), "clips", False)


def test_a_linked_subfolder_leading_out_of_the_roots_is_refused(host) -> None:
    link = host["input"] / "looks-local"
    try:
        link.symlink_to(host["elsewhere"], target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable on this host: {exc}")

    with pytest.raises(PathOutsideRoots):
        resolver.resolve_input_directory_path("looks-local")
    with pytest.raises(PathOutsideRoots):
        resolver.resolve_input_directory_path(str(link))
