import ast
import hashlib
from pathlib import Path

import pytest
from PIL import Image

from modules.nodes.io import load_images


def test_published_schema_is_unchanged():
    node = load_images.LF_LoadImages
    tree = ast.parse(Path(load_images.__file__).read_text())
    cls = next(item for item in tree.body if isinstance(item, ast.ClassDef))
    inputs = next(item for item in cls.body if isinstance(item, ast.FunctionDef) and item.name == "INPUT_TYPES")
    assert hashlib.sha256(ast.dump(inputs, include_attributes=False).encode()).hexdigest() == "4f1c8a538ac82fd157b2f72c5fb6f8933c5d0423443127b49db0c6f19d9a2a74"
    assert node.RETURN_NAMES == ("image", "image_list", "name", "creation_date", "nr", "selected_image", "selected_index", "selected_name", "metadata")
    assert node.RETURN_TYPES == ("IMAGE", "IMAGE", "STRING", "STRING", "INT", "IMAGE", "INT", "STRING", "JSON")
    assert node.OUTPUT_IS_LIST == (False, True, True, True, False, False, False, False, False)


def test_file_identity_wins_over_stale_index_in_fresh_and_cached_listing(tmp_path, monkeypatch):
    Image.new("RGB", (2, 2), "red").save(tmp_path / "first.png")
    Image.new("RGB", (2, 2), "blue").save(tmp_path / "wanted.png")
    monkeypatch.setattr(load_images, "resolve_input_directory_path", lambda _: (str(tmp_path), "", False))
    monkeypatch.setattr(load_images, "get_comfy_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(load_images, "allowed_walk", lambda *_args, **_kwargs: [(str(tmp_path), ["first.png", "wanted.png"])])
    events = []
    monkeypatch.setattr(load_images, "safe_send_sync", lambda *args: events.append(args))
    node = load_images.LF_LoadImages()
    controls = dict(dir=str(tmp_path), subdir=False, strip_ext=True, load_cap=0, dummy_output=False, cache_images=True, copy_into_input_dir=False)
    identity = {"directory": str(tmp_path), "relative_path": "wanted.png"}
    for _ in range(2):
        result = node.on_exec(**controls, ui_widget={"index": 0, "file_identity": identity})
        assert result[6:8] == (1, "wanted")
        assert result[5][0, 0, 0].tolist() == [0.0, 0.0, 1.0]
        assert events[-1][1]["dataset"]["nodes"][1]["cells"]["lfImage"]["file_identity"] == identity
    assert node.on_exec(**controls, ui_widget={"index": 0})[7] == "first"
    assert node.on_exec(**controls, ui_widget={"name": "wanted"})[7] == "wanted"
    for invalid in (
        {"directory": str(tmp_path), "relative_path": "missing.png"},
        {"directory": str(tmp_path / "other"), "relative_path": "wanted.png"},
    ):
        with pytest.raises(ValueError, match="Selected image"):
            node.on_exec(**controls, ui_widget={"index": 0, "file_identity": invalid})


def test_a_folder_outside_the_roots_is_refused_naming_the_setting(tmp_path, monkeypatch):
    import folder_paths
    from modules.utils.helpers.comfy import resolve_input_directory as resolver
    from modules.utils.allowed_path import ROOTS_FILE, PathOutsideRoots

    comfy_input = tmp_path / "input"
    comfy_input.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    Image.new("RGB", (2, 2), "red").save(elsewhere / "secret.png")
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(comfy_input))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    monkeypatch.setattr(resolver, "get_comfy_dir", lambda _kind: str(comfy_input))
    controls = dict(subdir=False, strip_ext=True, load_cap=0, dummy_output=False, cache_images=False, copy_into_input_dir=False)

    with pytest.raises(PathOutsideRoots, match=ROOTS_FILE):
        load_images.LF_LoadImages().on_exec(dir=str(elsewhere), **controls)


def test_a_folder_linked_out_of_the_roots_is_never_loaded(tmp_path, monkeypatch):
    import folder_paths
    from modules.tests.path_roots import link_folder
    from modules.utils.helpers.comfy import resolve_input_directory as resolver

    comfy_input = tmp_path / "input"
    (comfy_input / "shots").mkdir(parents=True)
    Image.new("RGB", (2, 2), "red").save(comfy_input / "shots" / "mine.png")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    Image.new("RGB", (2, 2), "blue").save(elsewhere / "secret.png")
    link_folder(comfy_input / "shots" / "out", elsewhere)
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(comfy_input))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    monkeypatch.setattr(resolver, "get_comfy_dir", lambda _kind: str(comfy_input))
    monkeypatch.setattr(load_images, "get_comfy_dir", lambda _kind: str(comfy_input))
    monkeypatch.setattr(load_images, "safe_send_sync", lambda *_args: None)

    result = load_images.LF_LoadImages().on_exec(dir="shots", subdir=True, strip_ext=True, load_cap=0,
                                                dummy_output=False, cache_images=False, copy_into_input_dir=False)

    assert result[2] == ["mine"]
