"""Every request LF Nodes sends to an address a workflow or a request names goes through endpoint_request, which keeps
it on this machine or a host lf_nodes_hosts.txt opens (the Comfy registry flagged 5.4.0 for ssrf). A module that
imports a network client is the guard or is listed below with where its address comes from, so a new outbound call
is read before it ships, however it names its client."""

from __future__ import annotations

import ast
from pathlib import Path

_MODULES = Path(__file__).resolve().parents[1]

FIXED_DESTINATIONS = {
    "utils/allowed_url.py": "the guard itself",
    "nodes/llm/gemini_api.py": "this server's LF proxy, or GEMINI_PROXY_URL from the operator's environment",
    "nodes/llm/openai_api.py": "this server's LF proxy, or OPENAI_PROXY_URL from the operator's environment",
    "nodes/llm/stability_api.py": "this server's LF proxy, or STABILITY_PROXY_URL from the operator's environment",
    "nodes/io/youtube_reference.py": "yt-dlp on the canonical youtube.com URL parse_youtube_video_url rebuilds",
    "nodes/io/ace_step_remix.py": "LF_ACESTEP_API_URL from the operator's environment, results held to its host",
    "nodes/configuration/load_wd14_model.py": "Hugging Face's hub",
    "utils/helpers/speech/models.py": "Hugging Face's hub",
    "utils/helpers/tagging/build_id2label.py": "Hugging Face's hub",
    "utils/helpers/tagging/wd14_onnx.py": "Hugging Face's hub",
}
"""Modules that send requests themselves, each with where its address comes from."""

WORKFLOW_RUNNER = "workflow_runner/"
"""The Workflow Runner sends to the ComfyUI its settings name and, through the LF proxy routes on ComfyUI's server,
to upstreams fixed per service in proxy_service.SERVICES (KoboldCpp's base from the operator's environment)."""

_CLIENTS = {"requests", "httpx", "urllib3", "aiohttp", "yt_dlp", "urllib.request", "http.client", "socket",
            "huggingface_hub"}
_SERVER_ONLY = {("aiohttp", "web")}
"""Names a module may import from a client package without sending: aiohttp's web is the server side."""


def _clients(tree: ast.AST) -> list[str]:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names
                      if alias.name in _CLIENTS or alias.name.split(".")[0] in _CLIENTS]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if node.module in {"urllib", "http"}:
                found += [f"{node.module}.{a.name}" for a in node.names if f"{node.module}.{a.name}" in _CLIENTS]
            elif node.module in _CLIENTS or node.module.split(".")[0] in _CLIENTS:
                found += [f"{node.module}.{a.name}" for a in node.names if (node.module, a.name) not in _SERVER_ONLY]
    return found


def _census() -> dict[str, list[str]]:
    census = {}
    for path in sorted(_MODULES.rglob("*.py")):
        relative = path.relative_to(_MODULES).as_posix()
        if relative.startswith("tests/") or "/tests/" in relative or relative.startswith(WORKFLOW_RUNNER):
            continue
        found = _clients(ast.parse(path.read_text(encoding="utf-8-sig")))
        if found:
            census[relative] = found
    return census


def test_every_module_that_imports_a_network_client_is_the_guard_or_a_fixed_destination() -> None:
    census = _census()

    assert {name: found for name, found in census.items() if name not in FIXED_DESTINATIONS} == {}


def test_every_fixed_destination_still_sends() -> None:
    assert sorted(set(FIXED_DESTINATIONS) - set(_census())) == []


def test_the_census_sees_a_client_however_it_is_named() -> None:
    sources = ["import requests as r", "from requests import post", "import urllib.request", "from urllib import request",
               "from aiohttp import ClientSession", "import http.client", "from huggingface_hub import hf_hub_download"]

    assert [bool(_clients(ast.parse(source))) for source in sources] == [True] * len(sources)
    assert _clients(ast.parse("from aiohttp import web\nfrom urllib.parse import urlsplit")) == []
