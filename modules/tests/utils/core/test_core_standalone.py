"""The core's contract: each of its modules imports with the standard library and numpy alone.

Any Python can then import it from disk, without ComfyUI, torch or the rest of the node pack. Each module is imported
by its package path in a fresh interpreter, and every top-level module it loads beyond the interpreter's own start-up
is named.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

LF_NODES_ROOT = Path(__file__).resolve().parents[4]
CORE = LF_NODES_ROOT / "modules" / "utils" / "core"
# The package path itself: ``modules`` and ``modules.utils`` are imported on the way to the core.
ALLOWED = {"numpy", "modules"}

PROBE = """
import json, sys
before = {name.partition('.')[0] for name in sys.modules}
sys.path.insert(0, sys.argv[1])
import importlib
importlib.import_module(sys.argv[2])
after = {name.partition('.')[0] for name in sys.modules}
print(json.dumps(sorted(after - before - set(sys.stdlib_module_names))))
"""


def loaded_beside(module: str, root: Path = LF_NODES_ROOT) -> list[str]:
    """The top-level modules importing ``module`` from ``root`` loads in a fresh interpreter, beyond the standard
    library."""
    run = subprocess.run([sys.executable, "-I", "-c", PROBE, str(root), module], capture_output=True,
                         text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def core_modules() -> list[str]:
    return sorted(f"modules.utils.core.{path.stem}" for path in CORE.glob("*.py") if path.stem != "__init__")


def test_the_core_has_modules() -> None:
    assert "modules.utils.core.colour" in core_modules()


@pytest.mark.parametrize("module", core_modules())
def test_each_core_module_imports_with_numpy_alone(module: str) -> None:
    assert set(loaded_beside(module)) <= ALLOWED


def test_the_probe_names_a_module_past_numpy(tmp_path: Path) -> None:
    package = tmp_path / "package"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "heavy.py").write_text("import numpy\nimport pytest\n", encoding="utf-8")
    assert {"numpy", "package", "pytest"} <= set(loaded_beside("package.heavy", tmp_path))
