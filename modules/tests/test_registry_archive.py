"""The Comfy registry's archive holds what the pack runs, not its tests, scripts or sources.

``comfy node publish`` zips the git-tracked files minus the gitignore-style patterns in ``.comfyignore``
(comfy-cli's ``zip_files``). The registry scans every file it receives, and the tests, release scripts and
TypeScript sources it was sent counted against the pack ("policy-v0.10: path-traversal, too-many-findings",
5.0.0 to 5.3.0). Git's own gitignore matcher reads ``.comfyignore`` here, so the archive is computed the way it
will be built.
"""

import ast
import subprocess
from pathlib import Path, PurePosixPath


REPO_ROOT = Path(__file__).resolve().parents[2]

SHIPPED_ROOTS = ("__init__.py", "prestartup_script.py", "pyproject.toml", "requirements.txt", "LICENSE", "README.md",
                 "modules/", "web/deploy/", "example_workflows/")
NOT_SHIPPED_TOP = ("tests", "scripts", "docs", ".github", ".agents")
NOT_SHIPPED_WEB = ("web/src/", "web/workflow-runner/tests/", "web/workflow-runner/tsconfig.json")


def _git(*args: str) -> list[str]:
    result = subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, check=True)
    return [line for line in result.stdout.splitlines() if line]


def _archive() -> tuple[list[str], list[str]]:
    tracked = _git("ls-files")
    ignore = REPO_ROOT / ".comfyignore"
    assert ignore.is_file(), ".comfyignore is missing: the registry archive would carry every tracked file"
    left_out = set(_git("ls-files", "--cached", "--ignored", f"--exclude-from={ignore}"))
    return [path for path in tracked if path not in left_out], sorted(left_out)


def _not_runtime(path: str) -> bool:
    parts = PurePosixPath(path).parts
    name = parts[-1]
    if parts[0] in NOT_SHIPPED_TOP or "tests" in parts[:-1] or path.startswith(NOT_SHIPPED_WEB):
        return True
    if path.startswith("web/workflow-runner/") and name.endswith(".ts"):
        return True
    return (name.startswith("test_") and name.endswith(".py")) or name == "conftest.py" \
        or name.endswith((".test.ts", ".spec.ts"))


def test_the_archive_holds_no_tests_scripts_or_sources():
    archive, _ = _archive()
    assert [path for path in archive if _not_runtime(path)] == []


def test_the_archive_keeps_everything_the_pack_runs():
    archive, left_out = _archive()
    kept = set(archive)
    runtime = [path for path in _git("ls-files") if path.startswith(SHIPPED_ROOTS) and not _not_runtime(path)]
    assert runtime, "no runtime file found: SHIPPED_ROOTS no longer names the pack's layout"
    assert [path for path in runtime if path not in kept] == []
    assert "modules/workflow_runner/scripts/frontend_proxy.py" in kept  # a runtime 'scripts' folder inside modules
    assert left_out, ".comfyignore leaves nothing out"


def _literal_path(node: ast.AST) -> str | None:
    """The path a chain of literal segments names (``ROOT / "web" / "a" / "b.json"``, ``os.path.join(ROOT, "web",
    "b.json")``) or one literal holding a separator (``"web/b.json"``), its non-literal head dropped."""
    segments: list[str] = []
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) \
                and isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
            segments.insert(0, node.right.value)
            node = node.left
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            segments.insert(0, node.value)
    elif isinstance(node, ast.Call) and ast.unparse(node.func) == "os.path.join":
        for argument in reversed(node.args):
            if not (isinstance(argument, ast.Constant) and isinstance(argument.value, str)):
                break
            segments.insert(0, argument.value)
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        segments = [node.value]
    named = "/".join(segment.strip("/") for segment in segments).removeprefix("./")
    return named if "/" in named else None


def _files_the_python_reads(archive: list[str]) -> set[str]:
    """Every tracked file whose repository path the shipped Python spells out (the Runner's configuration, its
    login and not-found pages), found by a scan of its literal paths."""
    named: set[str] = set()
    for path in archive:
        if path.endswith(".py"):
            tree = ast.parse((REPO_ROOT / path).read_text(encoding="utf-8-sig"), filename=path)
            named.update(literal for node in ast.walk(tree) if (literal := _literal_path(node)))
    return {tracked for tracked in _git("ls-files")
            if any(tracked == name or tracked.endswith(f"/{name}") for name in named)}


def test_the_archive_keeps_every_file_the_python_reads():
    archive, _ = _archive()
    read = _files_the_python_reads(archive)
    assert any(path.startswith("web/") for path in read), \
        "the scan found no file under web/ the Python reads: it no longer sees how the Python names its files"
    assert sorted(path for path in read if path not in set(archive)) == []
