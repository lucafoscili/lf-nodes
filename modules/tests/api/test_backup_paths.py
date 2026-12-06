"""new-backup names its folder from a backup type that is one safe name, never a path."""

from __future__ import annotations

import asyncio

import pytest

from modules.tests.api.route_host import FormRequest, host, route_module  # noqa: F401 (fixtures)


@pytest.fixture
def backup(route_module, host, monkeypatch):
    module = route_module("backup")
    monkeypatch.setattr(module, "get_comfy_list", lambda _kind: [])
    return module, host["user"] / "LF_Nodes" / "Backups"


def _new_backup(module, backup_type: str):
    return asyncio.run(module.backup_usage_analytics(FormRequest({"backup_type": backup_type})))


@pytest.mark.parametrize("backup_type", ["../../../elsewhere/x", "C:", "a/b", "a\\b", "", " "])
def test_a_backup_type_that_is_not_one_safe_name_is_refused(backup, host, backup_type) -> None:
    module, backups = backup

    response = _new_backup(module, backup_type)

    assert response.status == 400
    assert list(host["elsewhere"].iterdir()) == []
    assert not backups.exists() or list(backups.iterdir()) == []


def test_a_safe_backup_type_names_its_folder(backup) -> None:
    module, backups = backup

    response = _new_backup(module, "manual")

    assert response.status == 200
    assert [folder.name.split("_")[0] for folder in backups.iterdir()] == ["manual"]
