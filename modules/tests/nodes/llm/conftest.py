"""The LLM node tests send to stand-in hosts, opened for each test as lf_nodes_hosts.txt would open them, from a
ComfyUI server listening on 127.0.0.1:8188, whatever server double an earlier suite left in sys.modules (common_mocks'
MagicMock resolved a path-only URL to a host of mocks the guard refuses)."""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

from modules.utils.allowed_url import HOSTS_FILE

TEST_HOSTS = ("localhost.test", "test-proxy.com", "example.test", "stability.invalid")


@pytest.fixture(autouse=True)
def open_test_hosts(tmp_path_factory, monkeypatch):
    import folder_paths

    base = tmp_path_factory.mktemp("comfy_base")
    (base / HOSTS_FILE).write_text("".join(f"{host}\n" for host in TEST_HOSTS), encoding="utf-8")
    monkeypatch.setattr(folder_paths, "base_path", str(base), raising=False)


@pytest.fixture(autouse=True)
def comfy_server(monkeypatch):
    server = types.ModuleType("server")
    server.PromptServer = SimpleNamespace(instance=SimpleNamespace(address="127.0.0.1", port=8188))
    monkeypatch.setitem(sys.modules, "server", server)
    return server
