"""Filesystem contract for core Comfy ``LoadImage`` references."""

from __future__ import annotations

import hashlib
import sys
import types
from pathlib import Path

import pytest

# Registry needs only ``json_safe`` for these filesystem contract tests. Keep
# collection independent from optional image-processing dependencies.
helpers_module = types.ModuleType("modules.utils.helpers")
helpers_module.__path__ = []  # type: ignore[attr-defined]
conversion_module = types.ModuleType("modules.utils.helpers.conversion")
conversion_module.json_safe = lambda value: value
sys.modules.setdefault("modules.utils.helpers", helpers_module)
sys.modules.setdefault("modules.utils.helpers.conversion", conversion_module)

from modules.utils.helpers.comfy.allowed_path import EXTRA_ROOTS_KEY, PathOutsideRoots
from modules.workflow_runner.services.registry import InputValidationError
from modules.workflow_runner.workflows import utils as workflow_utils
from modules.workflow_runner.workflows.utils import resolve_load_image_reference, resolve_upload_paths


@pytest.fixture
def comfy_image_directories(tmp_path, monkeypatch) -> dict[str, Path]:
    roots = {
        storage_type: tmp_path / "comfy" / storage_type
        for storage_type in ("input", "temp", "output")
    }
    for root in roots.values():
        root.mkdir(parents=True)
    monkeypatch.setattr(
        workflow_utils,
        "_comfy_image_directories",
        lambda: tuple(roots.items()),
    )
    import folder_paths

    for storage_type, root in roots.items():
        monkeypatch.setattr(folder_paths, f"get_{storage_type}_directory", lambda root=root: str(root))
    # The test's own folder is opened to LF Nodes, as a user lists a folder under lf_nodes_roots.
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {EXTRA_ROOTS_KEY: ([str(tmp_path)], set())}, raising=False)
    return roots


def test_an_unannotated_path_outside_the_roots_is_refused_naming_the_setting(
    tmp_path_factory, comfy_image_directories
) -> None:
    outside = tmp_path_factory.mktemp("elsewhere") / "secret.png"
    outside.write_bytes(b"secret")

    with pytest.raises(PathOutsideRoots, match=EXTRA_ROOTS_KEY):
        resolve_upload_paths({"source_path": str(outside)}, "source_path")


def test_a_load_image_source_outside_the_roots_is_refused_and_nothing_is_staged(
    tmp_path_factory, comfy_image_directories
) -> None:
    outside = tmp_path_factory.mktemp("elsewhere") / "secret.png"
    outside.write_bytes(b"secret")

    with pytest.raises(PathOutsideRoots):
        resolve_load_image_reference({"source_path": str(outside)}, "source_path")
    assert not (comfy_image_directories["input"] / "lf-workflow-runner").exists()


@pytest.mark.parametrize("storage_type", ["input", "temp", "output"])
def test_existing_comfy_file_is_reused_with_an_annotated_relative_reference(
    comfy_image_directories, storage_type
) -> None:
    source = comfy_image_directories[storage_type] / "nested" / "portrait.png"
    source.parent.mkdir()
    source.write_bytes(b"portrait")

    reference = resolve_load_image_reference({"source_path": str(source)}, "source_path")

    assert reference == f"nested/portrait.png [{storage_type}]"
    assert not (
        comfy_image_directories["input"]
        / "lf-workflow-runner"
        / "staged-images"
    ).exists()


def test_portable_input_upload_reference_resolves_only_inside_comfy_input(
    comfy_image_directories,
) -> None:
    source = comfy_image_directories["input"] / "portrait.png"
    source.write_bytes(b"portrait")

    resolved = resolve_upload_paths(
        {"source_path": "portrait.png [input]"},
        "source_path",
    )

    assert resolved == [str(source.resolve())]


def test_portable_input_upload_reference_rejects_parent_traversal(
    tmp_path,
    comfy_image_directories,
) -> None:
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")

    with pytest.raises(InputValidationError):
        resolve_upload_paths(
            {"source_path": "../../outside.png [input]"},
            "source_path",
        )


def test_external_image_is_content_addressed_and_atomically_staged_once(
    tmp_path, comfy_image_directories
) -> None:
    payload = b"stable source image bytes"
    source = tmp_path / "outside" / "Source.PNG"
    source.parent.mkdir()
    source.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    expected_relative = Path(
        "lf-workflow-runner", "staged-images", f"sha256-{digest}.png"
    )

    first_reference = resolve_load_image_reference(
        {"source_path": str(source)}, "source_path"
    )
    staged = comfy_image_directories["input"] / expected_relative
    first_mtime = staged.stat().st_mtime_ns
    second_reference = resolve_load_image_reference(
        {"source_path": str(source)}, "source_path"
    )

    assert first_reference == f"{expected_relative.as_posix()} [input]"
    assert second_reference == first_reference
    assert staged.read_bytes() == payload
    assert staged.stat().st_mtime_ns == first_mtime
    assert list(staged.parent.glob(".staging-*.tmp")) == []


def test_corrupt_existing_content_address_is_replaced_atomically(
    tmp_path, comfy_image_directories
) -> None:
    payload = b"authoritative bytes"
    source = tmp_path / "external.webp"
    source.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    staged = (
        comfy_image_directories["input"]
        / "lf-workflow-runner"
        / "staged-images"
        / f"sha256-{digest}.webp"
    )
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"corrupt")

    reference = resolve_load_image_reference(
        {"source_path": str(source)}, "source_path"
    )

    assert reference.endswith(f"sha256-{digest}.webp [input]")
    assert staged.read_bytes() == payload
    assert list(staged.parent.glob(".staging-*.tmp")) == []


def test_symlink_inside_comfy_root_is_not_misclassified_as_contained(
    tmp_path, comfy_image_directories
) -> None:
    external = tmp_path / "outside.jpg"
    external.write_bytes(b"outside")
    link = comfy_image_directories["input"] / "looks-local.jpg"
    try:
        link.symlink_to(external)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable on this host: {exc}")

    reference = resolve_load_image_reference(
        {"source_path": str(link)}, "source_path"
    )

    assert reference.startswith("lf-workflow-runner/staged-images/sha256-")
    assert reference.endswith(".jpg [input]")


@pytest.mark.parametrize("value", [None, ""])
def test_missing_or_empty_source_is_rejected(comfy_image_directories, value) -> None:
    with pytest.raises(InputValidationError):
        resolve_load_image_reference({"source_path": value}, "source_path")


def test_a_relative_source_is_read_from_comfy_input_never_the_working_directory(
    tmp_path, comfy_image_directories, monkeypatch
) -> None:
    (tmp_path / "relative.png").write_bytes(b"working directory")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(FileNotFoundError):
        resolve_load_image_reference({"source_path": Path("relative.png")}, "source_path")

    (comfy_image_directories["input"] / "relative.png").write_bytes(b"input")
    assert resolve_load_image_reference({"source_path": Path("relative.png")}, "source_path") == "relative.png [input]"


def test_directory_source_is_rejected(tmp_path, comfy_image_directories) -> None:
    source = tmp_path / "not-an-image"
    source.mkdir()

    with pytest.raises(ValueError, match="not a file"):
        resolve_load_image_reference({"source_path": str(source)}, "source_path")


def test_multiple_sources_are_rejected_instead_of_using_only_the_first(
    tmp_path, comfy_image_directories
) -> None:
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    first.write_bytes(b"first")
    second.write_bytes(b"second")

    with pytest.raises(InputValidationError):
        resolve_load_image_reference(
            {"source_path": [str(first), str(second)]},
            "source_path",
        )


def _staged_path(input_root: Path, payload: bytes, suffix: str = ".png") -> Path:
    digest = hashlib.sha256(payload).hexdigest()
    return input_root / "lf-workflow-runner" / "staged-images" / f"sha256-{digest}{suffix}"


def test_a_replace_denied_while_another_run_holds_the_same_bytes_counts_as_staged(
    tmp_path, comfy_image_directories, monkeypatch
) -> None:
    """Two runs staging one picture at once on Windows: the second's replace is denied
    (WinError 5) while the first's copy, the same bytes, is open; it is staged already."""
    payload = b"one picture, two runs"
    source = tmp_path / "shot.png"
    source.write_bytes(payload)
    staged = _staged_path(comfy_image_directories["input"], payload)
    real_replace = workflow_utils.os.replace
    held = []

    def replace_as_the_other_run_holds_its_copy(source_path, target_path):
        Path(target_path).write_bytes(payload)  # the other run staged it first...
        held.append(Path(target_path).open("rb"))  # ...and reads it now
        try:
            real_replace(source_path, target_path)  # denied on Windows
        except PermissionError:
            raise
        raise PermissionError(13, "Permission denied", str(target_path))  # as Windows says it elsewhere

    monkeypatch.setattr(workflow_utils.os, "replace", replace_as_the_other_run_holds_its_copy)
    try:
        reference = resolve_load_image_reference({"source_path": str(source)}, "source_path")
    finally:
        for handle in held:
            handle.close()

    assert reference == f"{staged.relative_to(comfy_image_directories['input']).as_posix()} [input]"
    assert staged.read_bytes() == payload
    assert list(staged.parent.glob(".staging-*.tmp")) == []


def test_a_replace_denied_for_an_instant_is_tried_again(
    tmp_path, comfy_image_directories, monkeypatch
) -> None:
    payload = b"a copy being swapped"
    source = tmp_path / "shot.png"
    source.write_bytes(payload)
    staged = _staged_path(comfy_image_directories["input"], payload)
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"corrupt")
    real_replace = workflow_utils.os.replace
    denials = []

    def denied_twice(source_path, target_path):
        if len(denials) < 2:
            denials.append(target_path)
            raise PermissionError(13, "Permission denied", str(target_path))
        real_replace(source_path, target_path)

    monkeypatch.setattr(workflow_utils.os, "replace", denied_twice)
    monkeypatch.setattr(workflow_utils.time, "sleep", lambda seconds: None)

    reference = resolve_load_image_reference({"source_path": str(source)}, "source_path")

    assert reference.endswith(f"{staged.name} [input]") and len(denials) == 2
    assert staged.read_bytes() == payload
    assert list(staged.parent.glob(".staging-*.tmp")) == []


def test_a_staged_copy_unreadable_for_an_instant_is_staged_again_not_refused(
    tmp_path, comfy_image_directories, monkeypatch
) -> None:
    """Reading the staged copy while another run replaces it is denied (Errno 13)."""
    payload = b"a copy pending its replace"
    source = tmp_path / "shot.png"
    source.write_bytes(payload)
    staged = _staged_path(comfy_image_directories["input"], payload)
    staged.parent.mkdir(parents=True)
    staged.write_bytes(payload)
    real_hash = workflow_utils._hash_file
    reads = []

    def denied_once(path):
        reads.append(path)
        if len(reads) == 1:
            raise PermissionError(13, "Permission denied", str(path))
        return real_hash(path)

    monkeypatch.setattr(workflow_utils, "_hash_file", denied_once)
    monkeypatch.setattr(workflow_utils.time, "sleep", lambda seconds: None)

    reference = resolve_load_image_reference({"source_path": str(source)}, "source_path")

    assert reference.endswith(f"{staged.name} [input]")
    assert staged.read_bytes() == payload
    assert list(staged.parent.glob(".staging-*.tmp")) == []


def test_a_replace_windows_keeps_denying_is_refused_naming_the_copy_and_the_tries(
    tmp_path, comfy_image_directories, monkeypatch
) -> None:
    payload = b"held open for good"
    source = tmp_path / "shot.png"
    source.write_bytes(payload)
    staged = _staged_path(comfy_image_directories["input"], payload)
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"different bytes")

    def always_denied(source_path, target_path):
        raise PermissionError(13, "Permission denied", str(target_path))

    monkeypatch.setattr(workflow_utils.os, "replace", always_denied)
    monkeypatch.setattr(workflow_utils.time, "sleep", lambda seconds: None)

    with pytest.raises(PermissionError) as refused:
        resolve_load_image_reference({"source_path": str(source)}, "source_path")

    said = str(refused.value)
    assert staged.name in said and "times" in said and "holds it open" in said
    assert staged.read_bytes() == b"different bytes"
    assert list(staged.parent.glob(".staging-*.tmp")) == []
