"""LF Load Images sees a folder whose files changed: its fingerprint and its own scan cache follow the folder."""
import os

import pytest
from PIL import Image

from modules.nodes.io import load_images
from modules.tests.run_node import run_node

CONTROLS = dict(subdir=False, strip_ext=True, load_cap=0, dummy_output=False, copy_into_input_dir=False)


@pytest.fixture
def frames(tmp_path, monkeypatch):
    import folder_paths
    from modules.utils.helpers.comfy import resolve_input_directory as resolver

    comfy_input = tmp_path / "input"
    folder = comfy_input / "frames"
    folder.mkdir(parents=True)
    Image.new("RGB", (2, 2), "red").save(folder / "frame_0001.png")
    Image.new("RGB", (2, 2), "blue").save(folder / "frame_0002.png")
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(comfy_input))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    monkeypatch.setattr(resolver, "get_comfy_dir", lambda _kind: str(comfy_input))
    monkeypatch.setattr(load_images, "get_comfy_dir", lambda _kind: str(comfy_input))
    return folder


def _rerender(path, colour):
    """Write ``path`` again as a later render would, its time moved on past any filesystem's resolution."""
    stamp = path.stat().st_mtime_ns
    Image.new("RGB", (2, 2), colour).save(path)
    os.utime(path, ns=(stamp + 2_000_000_000, stamp + 2_000_000_000))


def test_the_fingerprint_follows_the_folders_files(frames):
    def version():
        return load_images.LF_LoadImages.fingerprint_inputs(dir="frames", cache_images=True, **CONTROLS)

    first = version()
    assert version() == first
    _rerender(frames / "frame_0001.png", "lime")
    rerendered = version()
    assert rerendered != first
    Image.new("RGB", (2, 2), "white").save(frames / "frame_0003.png")
    added = version()
    assert added != rerendered
    (frames / "frame_0003.png").unlink()
    assert version() != added
    (frames / "notes.txt").write_text("not an image")
    assert version() == load_images.LF_LoadImages.fingerprint_inputs(dir="frames", cache_images=True, **CONTROLS)


def test_a_cached_scan_is_dropped_when_a_frame_is_rerendered(frames):
    node = load_images.LF_LoadImages()  # Core's object for the node: the cache lasts as long as it
    first = run_node(load_images.LF_LoadImages, dir="frames", cache_images=True, **CONTROLS)
    assert first[2] == ["frame_0001", "frame_0002"]
    assert first[1][0][0, 0, 0].tolist() == [1.0, 0.0, 0.0]
    _rerender(frames / "frame_0001.png", "lime")
    again = run_node(load_images.LF_LoadImages, dir="frames", cache_images=True, **CONTROLS)
    assert again[1][0][0, 0, 0].tolist() == [0.0, 1.0, 0.0]


def test_a_wired_folder_leaves_the_rerun_to_its_source(frames, monkeypatch):
    def no_walk(*_args, **_kwargs):
        raise AssertionError("a wired folder is not known when ComfyUI asks for the fingerprint")

    monkeypatch.setattr(load_images, "allowed_walk", no_walk)
    wired = dict(CONTROLS, subdir=None)
    assert load_images.LF_LoadImages.fingerprint_inputs(dir=None, cache_images=True, **wired) == \
        load_images.LF_LoadImages.fingerprint_inputs(dir=None, cache_images=None, **wired)


@pytest.mark.parametrize("subdir", [True, None], ids=["subdir", "wired-subdir"])
def test_a_rerender_in_a_subfolder_is_seen(frames, subdir):
    (frames / "late").mkdir()
    Image.new("RGB", (2, 2), "red").save(frames / "late" / "frame_0001.png")
    controls = dict(CONTROLS, subdir=subdir)
    first = load_images.LF_LoadImages.fingerprint_inputs(dir="frames", cache_images=True, **controls)
    _rerender(frames / "late" / "frame_0001.png", "lime")
    assert load_images.LF_LoadImages.fingerprint_inputs(dir="frames", cache_images=True, **controls) != first


def test_an_unchanged_folder_is_served_from_the_cache(frames, monkeypatch):
    opened = []
    real_open = load_images.Image.open
    monkeypatch.setattr(load_images.Image, "open", lambda *args, **kwargs: opened.append(args) or real_open(*args, **kwargs))
    node = load_images.LF_LoadImages()  # Core's object for the node: the cache lasts as long as it
    run_node(load_images.LF_LoadImages, dir="frames", cache_images=True, **CONTROLS)
    assert len(opened) == 2
    assert run_node(load_images.LF_LoadImages, dir="frames", cache_images=True, **CONTROLS)[2] == ["frame_0001", "frame_0002"]
    assert len(opened) == 2


def test_the_cache_goes_with_the_nodes_object(frames, monkeypatch):
    opened = []
    real_open = load_images.Image.open
    monkeypatch.setattr(load_images.Image, "open", lambda *args, **kwargs: opened.append(args) or real_open(*args, **kwargs))

    def load(node_id="1"):
        run_node(load_images.LF_LoadImages, node_id=node_id, dir="frames", cache_images=True, **CONTROLS)
        return len(opened)

    node = load_images.LF_LoadImages()
    assert load() == 2
    assert load() == 2
    other = load_images.LF_LoadImages()
    assert load("2") == 4, "another node loads for itself"
    assert load() == 4
    del node  # it left the graph
    assert load() == 6
    node = load_images.LF_LoadImages()  # and came back
    assert load() == 8
    assert load("2") == 8
    del node, other


def test_copies_into_input_leave_the_frames_and_their_version_alone(frames, monkeypatch):
    import importlib

    resolve_filepath = importlib.import_module("modules.utils.helpers.comfy.resolve_filepath")

    def save_path(filename_prefix, output_dir, **_kwargs):
        """ComfyUI's own: the prefix's folder under ``output_dir``, its name the file's."""
        subfolder, name = os.path.split(filename_prefix)
        return os.path.join(output_dir, subfolder), name, 1, subfolder, filename_prefix

    monkeypatch.setattr(resolve_filepath, "get_save_image_path", save_path)
    sources = {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in frames.iterdir()}
    node = load_images.LF_LoadImages()  # Core's object for the node: the cache lasts as long as it
    controls = dict(CONTROLS, copy_into_input_dir=True)
    versions = []
    for _ in range(3):
        run_node(load_images.LF_LoadImages, dir="frames", cache_images=True, **controls)
        versions.append(load_images.LF_LoadImages.fingerprint_inputs(dir="frames", cache_images=True, **controls))
    assert versions[0] == versions[1] == versions[2]
    assert {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in frames.iterdir()} == sources
