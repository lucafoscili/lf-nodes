"""The analytics routes read and clear only LF Nodes' own analytics folder."""

from __future__ import annotations

import asyncio
import json

import pytest

from modules.tests.api.route_host import FormRequest, host, route_module  # noqa: F401 (fixtures)


@pytest.fixture
def analytics(route_module, host):
    module = route_module("analytics")
    base = host["user"] / "LF_Nodes"
    (base / "usage").mkdir(parents=True)
    (base / "usage" / "checkpoints_usage.json").write_text(json.dumps({"a": 1}), encoding="utf-8")
    return module, base


def _call(handler, form: dict[str, str]):
    return asyncio.run(handler(FormRequest(form)))


def test_get_analytics_reads_a_folder_under_the_analytics_base(analytics) -> None:
    module, _base = analytics

    response = _call(module.get_usage_analytics, {"directory": "usage", "type": "usage"})

    assert response.status == 200
    assert json.loads(response.text)["data"] == {"checkpoints_usage.json": {"a": 1}}


@pytest.mark.parametrize("where", ["climb", "absolute_root", "absolute_outside"])
def test_get_analytics_refuses_a_folder_that_leaves_the_analytics_base(analytics, host, where) -> None:
    module, _base = analytics
    for folder in (host["elsewhere"], host["input"]):
        (folder / "leak_usage.json").write_text(json.dumps({"leak": True}), encoding="utf-8")
    directory = {
        "climb": "../../input",
        "absolute_root": str(host["input"]),
        "absolute_outside": str(host["elsewhere"]),
    }[where]

    response = _call(module.get_usage_analytics, {"directory": directory, "type": "usage"})

    assert response.status == 403
    assert "leak" not in response.text


@pytest.mark.parametrize("analytics_type", ["", "   ", "../usage", "a/b"])
def test_clear_analytics_refuses_an_empty_or_unsafe_type_and_deletes_nothing(analytics, analytics_type) -> None:
    module, base = analytics

    response = _call(module.clear_usage_analytics, {"type": analytics_type})

    assert response.status == 400
    assert (base / "usage" / "checkpoints_usage.json").is_file()
