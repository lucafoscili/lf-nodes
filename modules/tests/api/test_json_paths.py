"""get-json reads only files inside the folders LF Nodes may touch."""

from __future__ import annotations

import asyncio
import json

from modules.tests.api.route_host import FormRequest, host, route_module  # noqa: F401 (fixtures)
from modules.utils.allowed_path import ROOTS_FILE


def _get_json(route_module, file_path: str):
    return asyncio.run(route_module("json").get_json_data(FormRequest({"file_path": file_path})))


def test_a_json_file_outside_the_roots_is_refused_naming_the_setting(route_module, host) -> None:
    secret = host["elsewhere"] / "secret.json"
    secret.write_text(json.dumps({"secret": True}), encoding="utf-8")

    response = _get_json(route_module, str(secret))

    assert response.status == 403
    assert ROOTS_FILE in response.text
    assert "secret\": true" not in response.text


def test_a_json_file_inside_a_root_is_read(route_module, host) -> None:
    dataset = host["output"] / "dataset.json"
    dataset.write_text(json.dumps({"ok": 1}), encoding="utf-8")

    response = _get_json(route_module, str(dataset))

    assert response.status == 200
    assert json.loads(response.text)["data"] == {"ok": 1}


class _FileField:
    """aiohttp's FileField as ``request.post()`` gives a file part."""
    name, filename = "file_path", "a.json"


def test_a_file_path_that_is_no_path_is_refused_not_failed(route_module, host) -> None:
    for file_path in (_FileField(), "data\0.json", "x" * 40000):
        response = asyncio.run(route_module("json").get_json_data(FormRequest({"file_path": file_path})))

        assert response.status == 403
