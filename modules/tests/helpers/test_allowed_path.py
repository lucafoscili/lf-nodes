import os

import pytest

import folder_paths
from modules.utils.helpers.comfy.allowed_path import EXTRA_ROOTS_KEY, PathOutsideRoots, allowed_path, allowed_roots, is_safe_name


@pytest.fixture
def host(tmp_path, monkeypatch):
    dirs = {name: tmp_path / "comfy" / name for name in ("input", "output", "temp", "user")}
    for path in dirs.values():
        path.mkdir(parents=True)
    models, nodes, extra = tmp_path / "models" / "vae", tmp_path / "comfy" / "custom_nodes", tmp_path / "projects"
    for path in (models, nodes, extra):
        path.mkdir(parents=True)
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(dirs["input"]))
    monkeypatch.setattr(folder_paths, "get_output_directory", lambda: str(dirs["output"]))
    monkeypatch.setattr(folder_paths, "get_temp_directory", lambda: str(dirs["temp"]))
    monkeypatch.setattr(folder_paths, "get_user_directory", lambda: str(dirs["user"]))
    monkeypatch.setattr(folder_paths, "folder_names_and_paths",
                        {"vae": ([str(models)], {".safetensors"}), "custom_nodes": ([str(nodes)], set())},
                        raising=False)
    return dict(dirs, models=models, nodes=nodes, extra=extra, outside=tmp_path / "elsewhere")


def test_a_relative_path_reads_from_the_input_directory(host):
    assert allowed_path("clips/a.mp4") == (host["input"] / "clips" / "a.mp4").resolve()


def test_comfy_folders_are_allowed_and_model_folders_only_to_read(host):
    assert allowed_path(host["output"] / "x.png", write=True) == (host["output"] / "x.png").resolve()
    assert allowed_path(host["models"] / "a.safetensors") == (host["models"] / "a.safetensors").resolve()
    with pytest.raises(PathOutsideRoots, match="may write"):
        allowed_path(host["models"] / "a.safetensors", write=True)


@pytest.mark.parametrize("given", ["../../elsewhere/secret.txt", "clips/../../../elsewhere/secret.txt"])
def test_dot_dot_cannot_climb_out(host, given):
    with pytest.raises(PathOutsideRoots, match="extra_model_paths.yaml"):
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
    link = host["input"] / "out"
    try:
        os.symlink(host["outside"], link, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        import _winapi  # a junction needs no symlink privilege

        _winapi.CreateJunction(str(host["outside"]), str(link))
    with pytest.raises(PathOutsideRoots):
        allowed_path("out/a.txt")


def test_extra_model_paths_opens_more_folders_to_read_and_write(host, monkeypatch):
    with pytest.raises(PathOutsideRoots):
        allowed_path(host["extra"] / "take.wav", write=True)
    folder_paths.folder_names_and_paths[EXTRA_ROOTS_KEY] = ([str(host["extra"])], set())
    assert allowed_path(host["extra"] / "take.wav", write=True) == (host["extra"] / "take.wav").resolve()
    assert host["extra"].resolve() in allowed_roots(write=True)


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


def test_the_models_directory_is_read_whole(host, monkeypatch):
    models = host["models"].parent
    monkeypatch.setattr(folder_paths, "models_dir", str(models))
    assert allowed_path(models / "onnx" / "face.onnx") == (models / "onnx" / "face.onnx").resolve()
    with pytest.raises(PathOutsideRoots):
        allowed_path(models / "onnx" / "face.onnx", write=True)
