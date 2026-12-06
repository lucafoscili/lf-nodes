"""Open a test's folder to LF Nodes' path inputs, as ``lf_nodes_roots`` in extra_model_paths.yaml opens one."""
from pathlib import Path

import folder_paths

from modules.utils.helpers.comfy.allowed_path import EXTRA_ROOTS_KEY


def open_root(monkeypatch, *folders: Path) -> None:
    """Register ``folders`` as extra roots for the test's length; the host stub starts with none."""
    known = getattr(folder_paths, "folder_names_and_paths", None)
    if not isinstance(known, dict):
        monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    opened = list(folder_paths.folder_names_and_paths.get(EXTRA_ROOTS_KEY, ([], set()))[0])
    monkeypatch.setitem(folder_paths.folder_names_and_paths, EXTRA_ROOTS_KEY,
                        (opened + [str(folder) for folder in folders], set()))
