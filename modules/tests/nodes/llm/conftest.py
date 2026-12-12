"""The LLM node tests send to stand-in hosts, opened for each test as lf_nodes_hosts.txt would open them."""

from __future__ import annotations

import pytest

from modules.utils.allowed_url import HOSTS_FILE

TEST_HOSTS = ("localhost.test", "test-proxy.com", "example.test", "stability.invalid")


@pytest.fixture(autouse=True)
def open_test_hosts(tmp_path_factory, monkeypatch):
    import folder_paths

    base = tmp_path_factory.mktemp("comfy_base")
    (base / HOSTS_FILE).write_text("".join(f"{host}\n" for host in TEST_HOSTS), encoding="utf-8")
    monkeypatch.setattr(folder_paths, "base_path", str(base), raising=False)
