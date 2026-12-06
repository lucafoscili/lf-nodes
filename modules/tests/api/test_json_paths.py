"""get-json reads only files inside the folders LF Nodes may touch."""

from __future__ import annotations

import asyncio
import json

from modules.tests.api.route_host import FormRequest, host, route_module  # noqa: F401 (fixtures)
from modules.utils.allowed_path import EXTRA_ROOTS_KEY


def _get_json(route_module, file_path: str):
    return asyncio.run(route_module("json").get_json_data(FormRequest({"file_path": file_path})))


def test_a_json_file_outside_the_roots_is_refused_naming_the_setting(route_module, host) -> None:
    secret = host["elsewhere"] / "secret.json"
    secret.write_text(json.dumps({"secret": True}), encoding="utf-8")

    response = _get_json(route_module, str(secret))

    assert response.status == 403
    assert EXTRA_ROOTS_KEY in response.text
    assert "secret\": true" not in response.text


def test_a_json_file_inside_a_root_is_read(route_module, host) -> None:
    dataset = host["output"] / "dataset.json"
    dataset.write_text(json.dumps({"ok": 1}), encoding="utf-8")

    response = _get_json(route_module, str(dataset))

    assert response.status == 200
    assert json.loads(response.text)["data"] == {"ok": 1}
