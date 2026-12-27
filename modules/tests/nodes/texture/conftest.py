from __future__ import annotations

import pytest

from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.utils.helpers.ui import generated_preview


@pytest.fixture(autouse=True)
def preview_root(monkeypatch, tmp_path):
    root = tmp_path / "input"
    monkeypatch.setattr(generated_preview, "preview_cache_base", lambda: str(root))
    return root
