"""The metadata routes write a model's .info only beside a model file inside the folders LF Nodes may read."""

from __future__ import annotations

import asyncio
import json

import pytest

from modules.tests.api.route_host import FormRequest, host, route_module  # noqa: F401 (fixtures)
from modules.utils.allowed_path import ROOTS_FILE

_METADATA = json.dumps({"nodes": [{"cells": {"lfImage": {"value": None}}}]})
_PIXEL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@pytest.fixture
def metadata(route_module, host, tmp_path, monkeypatch):
    import folder_paths

    loras = tmp_path / "models" / "loras"
    loras.mkdir(parents=True)
    monkeypatch.setitem(folder_paths.folder_names_and_paths, "loras", ([str(loras)], {".safetensors"}))
    return route_module("metadata"), loras


def _save(module, model_path: str):
    form = {"model_path": model_path, "metadata": _METADATA}
    return asyncio.run(module.save_model_info(FormRequest(form)))


def _cover(module, model_path: str):
    form = {"model_path": model_path, "base64_image": _PIXEL}
    return asyncio.run(module.update_metadata_cover(FormRequest(form)))


@pytest.mark.parametrize("write", [_save, _cover])
def test_a_model_path_outside_the_roots_writes_nothing(metadata, host, write) -> None:
    module, _loras = metadata
    model = host["elsewhere"] / "evil.safetensors"
    model.write_bytes(b"x")

    response = write(module, str(model))

    assert response.status == 403
    assert ROOTS_FILE in response.text
    assert not (host["elsewhere"] / "evil.info").exists()


@pytest.mark.parametrize("write", [_save, _cover])
def test_a_model_path_that_is_no_file_writes_nothing(metadata, write) -> None:
    module, loras = metadata

    response = write(module, str(loras / "missing.safetensors"))

    assert response.status == 404
    assert not (loras / "missing.info").exists()


@pytest.mark.parametrize("write", [_save, _cover])
def test_the_info_is_written_beside_a_model_in_a_model_folder(metadata, write) -> None:
    module, loras = metadata
    model = loras / "style.safetensors"
    model.write_bytes(b"x")

    response = write(module, str(model))

    assert response.status == 200
    assert (loras / "style.info").is_file()


@pytest.mark.parametrize("write", [_save, _cover])
@pytest.mark.parametrize("place", ["user", "models", "opened"])
def test_the_info_is_written_only_beside_a_model_in_a_registered_model_folder(metadata, host, tmp_path, monkeypatch,
                                                                              write, place) -> None:
    # Each place is one LF Nodes may read, but no model kind's folder: the user folder, the models folder's loose
    # files, a folder lf_nodes_roots.txt opens.
    import folder_paths

    from modules.tests.path_roots import open_root

    module, _loras = metadata
    folder = {"user": host["user"], "models": tmp_path / "comfy" / "models", "opened": tmp_path / "opened"}[place]
    folder.mkdir(exist_ok=True)
    open_root(monkeypatch, tmp_path / "opened")
    monkeypatch.setitem(folder_paths.folder_names_and_paths, "configs", ([str(host["user"])], {".yaml"}))
    model = folder / "comfy.settings.safetensors"
    model.write_bytes(b"x")

    response = write(module, str(model))

    assert response.status == 403
    assert not (folder / "comfy.settings.info").exists()



@pytest.mark.parametrize("cover", ["http://127.0.0.1:9/cover.png", "https://image.civitai.com/x/cover.jpeg", "file:///etc/passwd"])
def test_a_cover_given_as_an_address_is_refused_and_writes_nothing(metadata, cover) -> None:
    module, loras = metadata
    (loras / "style.safetensors").write_bytes(b"x")
    form = {"model_path": str(loras / "style.safetensors"),
            "metadata": json.dumps({"nodes": [{"cells": {"lfImage": {"value": cover}}}]})}

    response = asyncio.run(module.save_model_info(FormRequest(form)))

    assert response.status == 400
    assert "data URL" in response.text
    assert not (loras / "style.info").exists()


@pytest.mark.parametrize("write", ["save", "cover"])
def test_a_cover_is_stored_as_the_model_reader_reads_it(metadata, write) -> None:
    from modules.utils.helpers.api.process_model import _extract_cover_from_saved_info

    module, loras = metadata
    model = loras / "style.safetensors"
    model.write_bytes(b"x")
    if write == "save":
        form = {"model_path": str(model),
                "metadata": json.dumps({"nodes": [{"cells": {"lfImage": {"value": _PIXEL}}}]})}
        response = asyncio.run(module.save_model_info(FormRequest(form)))
    else:
        response = _cover(module, str(model))

    assert response.status == 200
    saved = json.loads((loras / "style.info").read_text())
    encoded, tensor = _extract_cover_from_saved_info(saved)
    assert encoded and tensor is not None


@pytest.mark.parametrize("cover", ["data:image/png;base64,not-base64!", "data:image/png;base64,aGVsbG8="])
def test_a_cover_that_is_no_image_is_refused_and_keeps_the_saved_info(metadata, cover) -> None:
    module, loras = metadata
    (loras / "style.safetensors").write_bytes(b"x")
    (loras / "style.info").write_text("kept")
    form = {"model_path": str(loras / "style.safetensors"), "forced_save": "true",
            "metadata": json.dumps({"nodes": [{"cells": {"lfImage": {"value": cover}}}]})}

    response = asyncio.run(module.save_model_info(FormRequest(form)))

    assert response.status == 400
    assert (loras / "style.info").read_text() == "kept"


def test_a_save_not_forced_keeps_the_saved_info(metadata) -> None:
    # The front end sends forced_save as the text "false" or "true".
    module, loras = metadata
    (loras / "style.safetensors").write_bytes(b"x")
    (loras / "style.info").write_text("kept")
    form = {"model_path": str(loras / "style.safetensors"), "forced_save": "false", "metadata": _METADATA}

    response = asyncio.run(module.save_model_info(FormRequest(form)))

    assert response.status == 200
    assert json.loads(response.text)["status"] == "warning"
    assert (loras / "style.info").read_text() == "kept"
