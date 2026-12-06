"""Update usage statistics writes only under ComfyUI's user/LF_Nodes folder."""
from __future__ import annotations

import json

import folder_paths
import pytest

from modules.nodes.analytics import update_usage_statistics as node_module
from modules.utils.helpers.comfy.allowed_path import PathOutsideRoots

DATASET = {"nodes": [{"id": "checkpoints", "children": [{"id": "model.safetensors"}]}]}


@pytest.fixture
def base(tmp_path, monkeypatch):
    user = tmp_path / "user"
    monkeypatch.setattr(folder_paths, "get_user_directory", lambda: str(user))
    monkeypatch.setattr(node_module, "get_comfy_dir", lambda kind: str(user / "LF_Nodes") if kind == "base" else None)
    monkeypatch.setattr(node_module, "safe_send_sync", lambda *_args, **_kwargs: None)
    return user / "LF_Nodes"


def _run(datasets_dir):
    return node_module.LF_UpdateUsageStatistics().on_exec(datasets_dir=datasets_dir, dataset=DATASET)


def test_usage_is_written_under_the_lf_nodes_user_folder(base):
    folder, _ = _run("Workflow_name")
    assert folder == str(base / "Workflow_name")
    written = [path for path in (base / "Workflow_name").iterdir()]
    assert len(written) == 1 and json.loads(written[0].read_text())["nodes"][0]["cells"]["counter"]["value"] == 1


@pytest.mark.parametrize("given", ["..", "../other", "../../escaped", "{outside}"])
def test_usage_cannot_be_written_outside_the_lf_nodes_user_folder(base, tmp_path, given):
    given = given.format(outside=tmp_path / "escaped")
    with pytest.raises(PathOutsideRoots, match=r"^datasets_dir: "):
        _run(given)
    assert not (tmp_path / "escaped").exists() and not (tmp_path / "user" / "other").exists()
