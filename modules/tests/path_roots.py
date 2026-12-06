"""The suite's seams for the folders LF Nodes may touch: open a test's folder as ``lf_nodes_roots.txt`` opens one, and
link a folder the way a user's junction or symlink would."""
import os
import shutil
import tempfile
import weakref
from pathlib import Path

import folder_paths

from modules.utils.allowed_path import ROOTS_FILE

_OPENED_BASE = "lf_nodes_open_root_"


def open_root(monkeypatch, *folders: Path) -> Path:
    """
    Open ``folders`` for the test's length: ComfyUI's base folder is pointed at a fresh temp folder whose
    ``lf_nodes_roots.txt`` lists them. A second call in one test adds to the same file.

    Returns:
        The roots file written.
    """
    base = Path(getattr(folder_paths, "base_path", "") or "")
    if not base.name.startswith(_OPENED_BASE):
        base = Path(tempfile.mkdtemp(prefix=_OPENED_BASE))
        weakref.finalize(monkeypatch, shutil.rmtree, base, ignore_errors=True)
        monkeypatch.setattr(folder_paths, "base_path", str(base), raising=False)
    roots_file = base / ROOTS_FILE
    listed = roots_file.read_text(encoding="utf-8") if roots_file.exists() else ""
    roots_file.write_text(listed + "".join(f"{folder}\n" for folder in folders), encoding="utf-8")
    return roots_file


def link_folder(link: Path, target: Path) -> None:
    """Make ``link`` a folder link to ``target``: a symlink where the host allows one, else (Windows without the
    symlink privilege) a junction, which needs none, so a test of a link out of a root never skips."""
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
