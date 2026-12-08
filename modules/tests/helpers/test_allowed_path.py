import logging
import os

import pytest

import folder_paths
from modules.tests.path_roots import link_folder, open_root
from modules.utils.allowed_path import (
    ROOTS_FILE,
    PathOutsideRoots,
    allowed_files,
    allowed_path,
    allowed_roots,
    inside_roots,
    is_safe_name,
)


@pytest.fixture
def host(tmp_path, monkeypatch):
    dirs = {name: tmp_path / "comfy" / name for name in ("input", "output", "temp", "user")}
    for path in dirs.values():
        path.mkdir(parents=True)
    models, nodes, extra = tmp_path / "models" / "vae", tmp_path / "comfy" / "custom_nodes", tmp_path / "projects"
    for path in (models, nodes, extra):
        path.mkdir(parents=True)
    monkeypatch.setattr(folder_paths, "base_path", str(tmp_path / "comfy"), raising=False)
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(dirs["input"]))
    monkeypatch.setattr(folder_paths, "get_output_directory", lambda: str(dirs["output"]))
    monkeypatch.setattr(folder_paths, "get_temp_directory", lambda: str(dirs["temp"]))
    monkeypatch.setattr(folder_paths, "get_user_directory", lambda: str(dirs["user"]))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths",
                        {"vae": ([str(models)], {".safetensors"}), "custom_nodes": ([str(nodes)], set())},
                        raising=False)
    return dict(dirs, base=tmp_path / "comfy", models=models, nodes=nodes, extra=extra,
                outside=tmp_path / "elsewhere")


def test_a_relative_path_reads_from_the_input_directory(host):
    assert allowed_path("clips/a.mp4") == (host["input"] / "clips" / "a.mp4").resolve()


def test_comfy_folders_are_allowed_and_model_folders_only_to_read(host):
    assert allowed_path(host["output"] / "x.png", write=True) == (host["output"] / "x.png").resolve()
    assert allowed_path(host["models"] / "a.safetensors") == (host["models"] / "a.safetensors").resolve()
    with pytest.raises(PathOutsideRoots, match="may write"):
        allowed_path(host["models"] / "a.safetensors", write=True)


@pytest.mark.parametrize("given", ["../../elsewhere/secret.txt", "clips/../../../elsewhere/secret.txt"])
def test_dot_dot_cannot_climb_out(host, given):
    with pytest.raises(PathOutsideRoots, match=ROOTS_FILE):
        allowed_path(given)


def test_absolute_paths_outside_and_custom_nodes_are_refused(host):
    for given in (host["outside"] / "a.txt", host["nodes"] / "pack" / "__init__.py"):
        with pytest.raises(PathOutsideRoots, match=r"source: '.*' is outside"):
            allowed_path(given, what="source")


def test_an_empty_path_is_refused_by_name(host):
    with pytest.raises(PathOutsideRoots, match="dir: no path was given"):
        allowed_path("  ", what="dir")


def test_a_symlink_out_of_a_root_is_refused(host):
    host["outside"].mkdir()
    link_folder(host["input"] / "out", host["outside"])
    with pytest.raises(PathOutsideRoots):
        allowed_path("out/a.txt")


# region The roots file
def test_the_roots_file_opens_more_folders_to_read_and_write(host, monkeypatch):
    with pytest.raises(PathOutsideRoots):
        allowed_path(host["extra"] / "take.wav", write=True)
    open_root(monkeypatch, host["extra"])
    assert allowed_path(host["extra"] / "take.wav", write=True) == (host["extra"] / "take.wav").resolve()
    assert host["extra"].resolve() in allowed_roots(write=True)


def test_the_roots_file_beside_main_py_is_read_at_each_call(host):
    roots_file = host["base"] / ROOTS_FILE
    (host["base"] / "renders").mkdir()
    assert host["extra"].resolve() not in allowed_roots()
    roots_file.write_text(f"# opened for the projects\n\n  {host['extra']}  \nrenders\n", encoding="utf-8")
    assert {host["extra"].resolve(), (host["base"] / "renders").resolve()} <= set(allowed_roots(write=True))
    roots_file.write_text("", encoding="utf-8")
    assert host["extra"].resolve() not in allowed_roots()


def test_a_model_paths_key_opens_no_folder(host, monkeypatch):
    # A key in extra_model_paths.yaml becomes a ComfyUI model type, which ComfyUI's own routes list and serve.
    monkeypatch.setitem(folder_paths.folder_names_and_paths, "lf_nodes_roots", ([str(host["extra"])], set()))
    with pytest.raises(PathOutsideRoots):
        allowed_path(host["extra"] / "take.wav", write=True)


def test_the_base_folder_is_never_a_root_and_the_roots_file_never_writable(host, monkeypatch):
    with pytest.raises(PathOutsideRoots):
        allowed_path(host["base"] / ROOTS_FILE, write=True)
    (host["base"] / ROOTS_FILE).write_text(".\n", encoding="utf-8")  # an operator opens the base folder itself
    assert allowed_path(host["base"] / "notes.txt", write=True)
    with pytest.raises(PathOutsideRoots, match="no node may write"):
        allowed_path(host["base"] / ROOTS_FILE, write=True)
# endregion


# region The refusal
def test_a_refusal_names_the_input_and_the_roots_file_never_the_servers_folders(host, caplog):
    host["outside"].mkdir()
    with caplog.at_level(logging.WARNING), pytest.raises(PathOutsideRoots) as refused:
        allowed_path(host["outside"] / "a.txt", what="dir")
    message = str(refused.value)
    assert message.startswith(f"dir: '{host['outside'] / 'a.txt'}' is outside")
    assert f"list its folder in {ROOTS_FILE} beside ComfyUI's main.py" in message
    for root in allowed_roots():
        assert str(root) not in message
    logged = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert len(logged) == 1 and str(host["input"].resolve()) in logged[0]


def test_a_within_refusal_names_no_folder(host, caplog):
    uploads = host["input"] / "uploads"
    with caplog.at_level(logging.WARNING), pytest.raises(PathOutsideRoots) as refused:
        allowed_path("../b.png", base=uploads, within=uploads, what="name")
    assert str(host["input"]) not in str(refused.value)
    assert any(str(uploads.resolve()) in record.getMessage() for record in caplog.records)
# endregion


# region Odd input
class _FileField:
    """aiohttp's FileField as ``request.post()`` gives a file part."""
    name, filename = "directory", "a.png"


@pytest.mark.parametrize("value", [3, ["a"], b"input/a.png", _FileField()], ids=["int", "list", "bytes", "file"])
def test_a_value_that_is_no_text_is_refused(host, value):
    with pytest.raises(PathOutsideRoots, match="^dir: a path must be text"):
        allowed_path(value, what="dir")


@pytest.mark.parametrize("value", ["a\0b.png", "x" * 40000, "C:/" + "a/" * 20000], ids=["nul", "long", "deep"])
def test_a_path_the_system_cannot_resolve_is_refused(host, value):
    with pytest.raises(PathOutsideRoots, match="^dir: "):
        allowed_path(value, what="dir")
    assert not inside_roots(value)


@pytest.mark.parametrize("value", ["x" * 256, "clips/" + "x" * 256 + "/a.png", "a/" * 2100],
                         ids=["name", "nested-name", "path"])
def test_a_name_or_path_no_system_can_hold_is_refused_everywhere(host, value):
    # POSIX resolves these without a word (publish run 47775905012: "long" and "deep" were not refused on Linux)
    with pytest.raises(PathOutsideRoots, match="is no path this system can resolve"):
        allowed_path(value, what="dir")
    assert not inside_roots(host["input"] / value)
# endregion


# region Write roots
def test_writes_stay_out_of_comfys_own_user_files_but_lf_nodes_folder(host):
    settings = host["user"] / "default" / "comfy.settings.json"
    assert allowed_path(settings) == settings.resolve()
    with pytest.raises(PathOutsideRoots, match="may write"):
        allowed_path(settings, write=True)
    own = host["user"] / "LF_Nodes" / "usage.json"
    assert allowed_path(own, write=True) == own.resolve()
# endregion


# region Walks
@pytest.fixture
def linked(host):
    """input/shots holds a.png, a junction or symlink ``out`` to a folder outside the roots and one ``back`` to
    input itself."""
    shots = host["input"] / "shots"
    (shots / "deep").mkdir(parents=True)
    (shots / "a.png").write_bytes(b"a")
    (shots / "deep" / "b.png").write_bytes(b"b")
    host["outside"].mkdir()
    (host["outside"] / "secret.png").write_bytes(b"secret")
    link_folder(shots / "out", host["outside"])
    link_folder(shots / "back", host["input"])
    return shots


def test_a_walk_prunes_a_folder_linked_out_of_the_roots(linked, caplog):
    with caplog.at_level(logging.WARNING):
        found = {path.relative_to(linked).as_posix() for path in allowed_files(linked, recursive=True)}
    assert found == {"a.png", "deep/b.png"}
    assert any("out" in record.getMessage() for record in caplog.records)


def test_a_flat_walk_lists_only_the_folders_own_files(linked):
    assert [path.name for path in allowed_files(linked, recursive=False)] == ["a.png"]


def test_a_walk_goes_in_name_order_whatever_the_system_lists(host, monkeypatch):
    frames = host["input"] / "frames"
    for folder in ("zeta", "Mid", "alpha"):
        (frames / folder).mkdir(parents=True)
        (frames / folder / "f.png").write_bytes(b"f")
    for name in ("c.png", "a.png", "B.png", "img_1.png", "imgA.png", "frame_0002.png", "frame_0001.png"):
        (frames / name).write_bytes(b"x")
    scandir = os.scandir

    class Reversed:
        """os.scandir listing each folder backwards, as an order-free filesystem may."""

        def __init__(self, path):
            with scandir(path) as iterator:
                self.entries = sorted(iterator, key=lambda entry: entry.name, reverse=True)

        def __enter__(self):
            return iter(self.entries)

        def __exit__(self, *_exc):
            return False

    monkeypatch.setattr(os, "scandir", Reversed)
    found = [path.relative_to(frames).as_posix() for path in allowed_files(frames, recursive=True)]
    assert found == ["a.png", "B.png", "c.png", "frame_0001.png", "frame_0002.png", "imgA.png", "img_1.png",
                     "alpha/f.png", "Mid/f.png", "zeta/f.png"]


def test_a_walk_of_a_folder_outside_the_roots_is_refused(linked, host):
    with pytest.raises(PathOutsideRoots):
        list(allowed_files(linked / "out", recursive=True))


def test_inside_roots_follows_links(linked, host):
    assert inside_roots(linked / "a.png")
    assert not inside_roots(linked / "out" / "secret.png")
    assert not inside_roots(host["models"] / "a.safetensors", write=True)


def test_a_file_symlink_out_of_a_root_is_not_walked(linked, host):
    try:
        os.symlink(host["outside"] / "secret.png", linked / "leak.png")
    except OSError as exc:
        pytest.skip(f"File symlinks need a privilege this host lacks (junctions link folders only): {exc}")
    assert "leak.png" not in [path.name for path in allowed_files(linked, recursive=False)]
# endregion


@pytest.mark.parametrize("value", ["usage", "manual_2", "a-b"])
def test_a_safe_name_is_one_plain_word(value):
    assert is_safe_name(value)


@pytest.mark.parametrize("value", ["", " ", "..", "a/b", "C:", "a.b", None, 3])
def test_a_name_with_a_separator_drive_dot_or_nothing_is_not_safe(value):
    assert not is_safe_name(value)


def test_within_keeps_a_path_inside_one_folder_of_the_roots(host):
    uploads = host["input"] / "uploads"
    assert allowed_path("a.png", base=uploads, within=uploads) == (uploads / "a.png").resolve()
    with pytest.raises(PathOutsideRoots, match="name: '../b.png' is outside"):
        allowed_path("../b.png", base=uploads, within=uploads, what="name")


def test_within_takes_several_folders(host):
    assert allowed_path(host["models"] / "a.safetensors", within=[host["output"], host["models"]])
    with pytest.raises(PathOutsideRoots):
        allowed_path(host["input"] / "a.safetensors", within=[host["output"], host["models"]])


def test_the_models_directory_is_read_whole(host, monkeypatch):
    models = host["models"].parent
    monkeypatch.setattr(folder_paths, "models_dir", str(models))
    assert allowed_path(models / "onnx" / "face.onnx") == (models / "onnx" / "face.onnx").resolve()
    with pytest.raises(PathOutsideRoots):
        allowed_path(models / "onnx" / "face.onnx", write=True)
