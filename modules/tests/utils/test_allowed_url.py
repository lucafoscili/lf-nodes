"""A node sends a workflow-given endpoint only to this machine or a host lf_nodes_hosts.txt opens, and never follows a
redirect (the Comfy registry flagged 5.4.0 for ssrf: a workflow could send ComfyUI's server to any address)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from modules.utils import allowed_url as module
from modules.utils.allowed_url import HOSTS_FILE, UrlOutsideHosts, allowed_url, endpoint_request


@pytest.fixture
def hosts(tmp_path, monkeypatch):
    """ComfyUI's base folder at ``tmp_path``; the test writes its lf_nodes_hosts.txt through the returned writer."""
    import folder_paths

    monkeypatch.setattr(folder_paths, "base_path", str(tmp_path), raising=False)
    return lambda text: (tmp_path / HOSTS_FILE).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("url", ["http://localhost:1234/v1/chat/completions", "http://127.0.0.1:5001/v1",
                                 "http://127.8.0.1/v1", "http://[::1]:1234/api/v1/chat", "https://LOCALHOST/v1"])
def test_this_machine_is_reached_without_a_hosts_file(hosts, url) -> None:
    assert allowed_url(url) == url


@pytest.mark.parametrize("url", ["http://192.168.1.20:1234/v1", "http://10.0.0.1/v1", "http://169.254.169.254/latest",
                                 "http://0.0.0.0:8188/prompt", "https://api.example.com/v1", "http://localhost.evil.com/",
                                 "http://2130706433/v1"])
def test_a_host_past_this_machine_is_refused_unless_listed(hosts, url) -> None:
    with pytest.raises(UrlOutsideHosts, match=HOSTS_FILE):
        allowed_url(url, what="url")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://localhost/x", "gopher://127.0.0.1:6379/_x",
                                 "http://user:secret@localhost/v1", "localhost:1234/v1", "", "   "])
def test_what_is_no_plain_http_url_is_refused(hosts, url) -> None:
    with pytest.raises(UrlOutsideHosts):
        allowed_url(url)


def test_a_listed_host_is_reached_on_its_port_or_any(hosts) -> None:
    hosts("# my LLM box\n\nllm.lan:1234\n[fd00::7]\nAPI.Example.com\nsecure.lan:443\n")

    assert allowed_url("http://llm.lan:1234/v1") == "http://llm.lan:1234/v1"
    assert allowed_url("http://[fd00::7]:9999/v1") == "http://[fd00::7]:9999/v1"
    assert allowed_url("https://api.example.com/v1") == "https://api.example.com/v1"
    assert allowed_url("https://secure.lan/v1") == "https://secure.lan/v1"
    with pytest.raises(UrlOutsideHosts):
        allowed_url("http://llm.lan:8080/v1")
    with pytest.raises(UrlOutsideHosts):
        allowed_url("http://secure.lan/v1")


@pytest.mark.parametrize("line", ["http://llm.lan/v1", "llm.lan:notaport", "user@llm.lan"])
def test_a_hosts_line_that_names_no_host_is_refused(hosts, line) -> None:
    hosts(f"{line}\n")

    with pytest.raises(UrlOutsideHosts, match="line 1"):
        allowed_url("http://llm.lan/v1")


def test_a_path_resolves_against_this_server_and_its_own_address_is_reached(hosts, monkeypatch) -> None:
    import server

    monkeypatch.setattr(server.PromptServer, "instance", SimpleNamespace(address="192.168.1.5", port=8188),
                        raising=False)

    assert allowed_url("/api/lf-nodes/proxy/kobold") == "http://192.168.1.5:8188/api/lf-nodes/proxy/kobold"
    assert allowed_url("http://192.168.1.5:8188/api/lf-nodes/proxy/kobold")
    with pytest.raises(UrlOutsideHosts):
        allowed_url("http://192.168.1.5:22/")


def test_an_endpoint_request_refuses_before_sending_and_never_follows_a_redirect(hosts, monkeypatch) -> None:
    import requests

    sent = []
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: sent.append((url, kwargs)) or "response")

    with pytest.raises(UrlOutsideHosts):
        endpoint_request("post", "http://169.254.169.254/latest", json={})
    assert sent == []

    assert endpoint_request("post", "http://localhost:1234/v1", json={}, allow_redirects=True) == "response"
    assert sent == [("http://localhost:1234/v1", {"json": {}, "allow_redirects": False})]
