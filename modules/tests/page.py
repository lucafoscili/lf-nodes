"""The page's side of a node run, for a test that says what a node sends and what it shows.

The stand-in sits where a node of either of ComfyUI's APIs ends up, at ``PromptServer``, so a test that uses it holds
whichever way the node is written.
"""

import importlib
import sys
from types import SimpleNamespace

import pytest

saving = importlib.import_module("modules.utils.helpers.torch.process_and_save_image")


@pytest.fixture
def heard(monkeypatch) -> list[tuple[str, dict]]:
    """Each event the page is sent, as ``(event, payload)``."""

    events: list[tuple[str, dict]] = []
    server = SimpleNamespace(client_id=None, send_sync=lambda event, payload: events.append((event, payload)))
    monkeypatch.setattr(sys.modules["server"].PromptServer, "instance", server)
    return events


@pytest.fixture
def previews(monkeypatch) -> list:
    """The pictures a filter saves for its compare widget, unwritten: the n-th is at ``preview-n``."""

    saved: list = []

    def save(picture) -> SimpleNamespace:
        saved.append(picture)
        return SimpleNamespace(url=f"preview-{len(saved)}")

    monkeypatch.setattr(saving, "cache_generated_preview", save)
    return saved


def compared(count: int) -> list[dict]:
    """The compare widget's rows for ``count`` pictures saved by :func:`previews`, each beside the one it came from."""

    return [{"cells": {"lfImage": {"shape": "image", "lfValue": f"preview-{2 * index + 1}", "value": ""},
                       "lfImage_after": {"shape": "image", "lfValue": f"preview-{2 * index + 2}", "value": ""}},
             "id": f"image_{index + 1}", "value": f"Comparison {index + 1}"} for index in range(count)]
