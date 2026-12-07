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
# The packages on the way to the core, which a core module may load besides numpy and its siblings
PATH_TO_CORE = {"modules", "modules.utils", "modules.utils.core"}

# numpy is imported before the count starts, so what numpy itself loads (Linux wheels' cython_runtime and
# _cython_3_0_8, which the Windows wheel does not) is never charged to a core module.
PROBE = """
import json, sys
import numpy
before = set(sys.modules)
sys.path.insert(0, sys.argv[1])
import importlib
importlib.import_module(sys.argv[2])
print(json.dumps(sorted(name for name in set(sys.modules) - before
                        if name.partition('.')[0] not in sys.stdlib_module_names)))
"""


def loaded_beside(module: str, root: Path = LF_NODES_ROOT) -> list[str]:
    """The modules importing ``module`` from ``root`` loads in a fresh interpreter, beyond the standard library."""
    run = subprocess.run([sys.executable, "-I", "-c", PROBE, str(root), module], capture_output=True,
                         text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def beyond_the_core(names: list[str]) -> list[str]:
    """The loaded modules a core module may not need: anything but numpy, the core and the packages on its way."""
    return [name for name in names if name.partition(".")[0] != "numpy" and name not in PATH_TO_CORE
            and not name.startswith("modules.utils.core.")]


def core_modules() -> list[str]:
    return sorted(f"modules.utils.core.{path.stem}" for path in CORE.glob("*.py") if path.stem != "__init__")


def test_the_core_has_modules() -> None:
    assert "modules.utils.core.colour" in core_modules()


@pytest.mark.parametrize("module", core_modules())
def test_each_core_module_imports_with_numpy_and_its_siblings_alone(module: str) -> None:
    assert beyond_the_core(loaded_beside(module)) == []


def test_the_probe_names_a_module_past_numpy_or_outside_the_core(tmp_path: Path) -> None:
    core = tmp_path / "modules" / "utils" / "core"
    core.mkdir(parents=True)
    for folder in (core.parents[1], core.parent, core):
        (folder / "__init__.py").write_text("", encoding="utf-8")
    (core / "fine.py").write_text("import numpy\nfrom . import sibling\n", encoding="utf-8")
    (core / "sibling.py").write_text("", encoding="utf-8")
    (core / "heavy.py").write_text("import pytest\n", encoding="utf-8")
    (core / "reaching.py").write_text("from .. import elsewhere\n", encoding="utf-8")
    (core.parent / "elsewhere.py").write_text("", encoding="utf-8")
    assert beyond_the_core(loaded_beside("modules.utils.core.fine", tmp_path)) == []
    assert "pytest" in beyond_the_core(loaded_beside("modules.utils.core.heavy", tmp_path))
    assert beyond_the_core(loaded_beside("modules.utils.core.reaching", tmp_path)) == ["modules.utils.elsewhere"]
