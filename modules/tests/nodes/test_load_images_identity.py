import pytest
from PIL import Image

from modules.nodes.io import load_images
from modules.tests.page import heard  # noqa: F401  (a fixture)
from modules.tests.run_node import run_node


def test_published_schema_is_unchanged():
    node = load_images.LF_LoadImages
    published = [
        (place, name, kind, {key: value for key, value in options.items()
                             if key not in ("multiline", "multiselect") or value})
        for place in ("required", "optional")
        for name, (kind, options) in node.INPUT_TYPES()[place].items()
    ]
    assert published == [
        ("required", "dir", "STRING", {"default": "", "tooltip": "Path to the directory containing the images to load."}),
        ("required", "subdir", "BOOLEAN", {
            "default": False, "tooltip": "Indicates whether to also load images from subdirectories."}),
        ("required", "strip_ext", "BOOLEAN", {
            "default": True, "tooltip": "Whether to remove file extensions from filenames."}),
        ("required", "load_cap", "INT", {
            "default": 0,
            "tooltip": "Maximum number of images to load before stopping. Set 0 for an unlimited amount."}),
        ("required", "dummy_output", "BOOLEAN", {
            "default": False,
            "tooltip": "Flag indicating whether to output a dummy image tensor and string when the list is empty."}),
        ("required", "cache_images", "BOOLEAN", {
            "default": True,
            "tooltip": "When enabled the node reuses its last load for the same settings while the folder's image "
                       "files are unchanged, skipping decoding them again."}),
        ("required", "copy_into_input_dir", "BOOLEAN", {
            "default": False,
            "tooltip": "Create sanitized copies inside ComfyUI's input folder for reuse/export. Previews now work "
                       "without this, but keep it on if you want dedicated duplicates."}),
        ("optional", "ui_widget", "LF_MASONRY", {"default": {}}),
    ]
    assert tuple(node.RETURN_NAMES) == ("image", "image_list", "name", "creation_date", "nr", "selected_image",
                                        "selected_index", "selected_name", "metadata")
    assert tuple(node.RETURN_TYPES) == ("IMAGE", "IMAGE", "STRING", "STRING", "INT", "IMAGE", "INT", "STRING", "JSON")
    assert tuple(node.OUTPUT_IS_LIST) == (False, True, True, True, False, False, False, False, False)


def test_file_identity_wins_over_stale_index_in_fresh_and_cached_listing(tmp_path, monkeypatch, heard):
    Image.new("RGB", (2, 2), "red").save(tmp_path / "first.png")
    Image.new("RGB", (2, 2), "blue").save(tmp_path / "wanted.png")
    monkeypatch.setattr(load_images, "resolve_input_directory_path", lambda _: (str(tmp_path), "", False))
    monkeypatch.setattr(load_images, "get_comfy_dir", lambda _: str(tmp_path))
    monkeypatch.setattr(load_images, "allowed_walk", lambda *_args, **_kwargs: [(str(tmp_path), ["first.png", "wanted.png"])])
    node = load_images.LF_LoadImages
    held = node()  # Core's object for the node: the second listing comes from its cache
    controls = dict(dir=str(tmp_path), subdir=False, strip_ext=True, load_cap=0, dummy_output=False, cache_images=True, copy_into_input_dir=False)
    identity = {"directory": str(tmp_path), "relative_path": "wanted.png"}
    for _ in range(2):
        result = run_node(node, **controls, ui_widget={"index": 0, "file_identity": identity})
        assert result[6:8] == (1, "wanted")
        assert result[5][0, 0, 0].tolist() == [0.0, 0.0, 1.0]
        assert heard[-1][1]["dataset"]["nodes"][1]["cells"]["lfImage"]["file_identity"] == identity
    assert len(held.cached_images) == 1
    assert run_node(node, **controls, ui_widget={"index": 0})[7] == "first"
    assert run_node(node, **controls, ui_widget={"name": "wanted"})[7] == "wanted"
    for invalid in (
        {"directory": str(tmp_path), "relative_path": "missing.png"},
        {"directory": str(tmp_path / "other"), "relative_path": "wanted.png"},
    ):
        with pytest.raises(ValueError, match="Selected image"):
            run_node(node, **controls, ui_widget={"index": 0, "file_identity": invalid})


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
        run_node(load_images.LF_LoadImages, dir=str(elsewhere), **controls)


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

    result = run_node(load_images.LF_LoadImages, dir="shots", subdir=True, strip_ext=True, load_cap=0,
                      dummy_output=False, cache_images=False, copy_into_input_dir=False)

    assert result[2] == ["mine"]
