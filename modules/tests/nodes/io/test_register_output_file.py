from __future__ import annotations

import json
from pathlib import Path

import pytest


from modules.nodes.io import register_output_file
from modules.tests.page import heard  # noqa: F401  (a fixture)
from modules.tests.run_node import run_node


def test_registers_nested_file_with_portable_history_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    heard: list,
) -> None:
    output_root = tmp_path / "output"
    artifact = output_root / "renders" / "clip.webm"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"generic artifact")
    monkeypatch.setattr(
        register_output_file.folder_paths,
        "get_output_directory",
        lambda: str(output_root),
    )

    response = run_node(
        register_output_file.LF_RegisterOutputFile,
        relative_path=r"renders\clip.webm",
        node_id="node-12",
    )

    assert response["result"] == ("renders/clip.webm",)
    lf_output = response["ui"]["lf_output"][0]
    assert lf_output["file_names"] == ["renders/clip.webm"]
    assert lf_output["receipt"] == {
        "schema": "lf.output_file.receipt.v1",
        "file_name": "renders/clip.webm",
        "storage_type": "output",
        "byte_length": len(b"generic artifact"),
    }
    assert lf_output["dataset"]["nodes"][0]["children"][0]["value"] == (
        "renders/clip.webm"
    )
    assert heard == [("lf-registeroutputfile", {"dataset": lf_output["dataset"], "node": "node-12"})]
    assert str(output_root.resolve()) not in json.dumps(response)


@pytest.mark.parametrize(
    "relative_path, message",
    [
        ("../outside.bin", "parent traversal"),
        ("nested/../artifact.bin", "parent traversal"),
        ("bad\nname.bin", "control characters"),
        ("C:\\outside.bin", "must be relative"),
        ("/outside.bin", "must be relative"),
        ("folder/file:name.bin", "alternate stream"),
        ("", "non-empty string"),
        (["one.bin", "two.bin"], "exactly one"),
    ],
)
def test_rejects_nonportable_or_ambiguous_paths(relative_path, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        run_node(
            register_output_file.LF_RegisterOutputFile,
            relative_path=relative_path,
        )


def test_rejects_missing_paths_and_directories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    directory = output_root / "directory"
    directory.mkdir(parents=True)
    monkeypatch.setattr(
        register_output_file.folder_paths,
        "get_output_directory",
        lambda: str(output_root),
    )

    with pytest.raises(ValueError, match="existing output file"):
        run_node(
            register_output_file.LF_RegisterOutputFile,
            relative_path="missing.bin",
        )
    with pytest.raises(ValueError, match="regular output file"):
        run_node(
            register_output_file.LF_RegisterOutputFile,
            relative_path="directory",
        )


def test_rejects_symlink_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    output_root.mkdir()
    external = tmp_path / "external.bin"
    external.write_bytes(b"outside")
    link = output_root / "escape.bin"
    try:
        link.symlink_to(external)
    except OSError as error:
        pytest.skip(f"File symlinks are unavailable: {error}")
    monkeypatch.setattr(
        register_output_file.folder_paths,
        "get_output_directory",
        lambda: str(output_root),
    )

    with pytest.raises(ValueError, match="resolves outside"):
        run_node(
            register_output_file.LF_RegisterOutputFile,
            relative_path="escape.bin",
        )


def test_resolved_path_escape_fails_closed_without_symlink_privileges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    output_root.mkdir()
    candidate = output_root / "escape.bin"
    external = tmp_path / "external.bin"
    external.write_bytes(b"outside")
    original_resolve = Path.resolve

    def resolve(path: Path, strict: bool = False) -> Path:
        if path == candidate:
            return external
        return original_resolve(path, strict=strict)

    monkeypatch.setattr(
        register_output_file.folder_paths,
        "get_output_directory",
        lambda: str(output_root),
    )
    monkeypatch.setattr(Path, "resolve", resolve)

    with pytest.raises(ValueError, match="resolves outside"):
        run_node(
            register_output_file.LF_RegisterOutputFile,
            relative_path="escape.bin",
        )


def test_internal_symlink_is_canonicalized_to_its_managed_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_root = tmp_path / "output"
    target = output_root / "real" / "artifact.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"inside")
    link = output_root / "alias.bin"
    try:
        link.symlink_to(target)
    except OSError as error:
        pytest.skip(f"File symlinks are unavailable: {error}")
    monkeypatch.setattr(
        register_output_file.folder_paths,
        "get_output_directory",
        lambda: str(output_root),
    )

    response = run_node(
        register_output_file.LF_RegisterOutputFile,
        relative_path="alias.bin",
    )

    assert response["result"] == ("real/artifact.bin",)


def test_public_contract_is_generic_and_uses_tree_widget() -> None:
    inputs = register_output_file.LF_RegisterOutputFile.INPUT_TYPES()

    assert set(inputs["required"]) == {"relative_path"}
    assert inputs["optional"]["ui_widget"][0] == "LF_TREE"
    assert inputs["hidden"]["unique_id"] == ("UNIQUE_ID",)
    assert tuple(register_output_file.LF_RegisterOutputFile.RETURN_TYPES) == ("STRING",)
    assert register_output_file.NODE_CLASS_MAPPINGS == {
        "LF_RegisterOutputFile": register_output_file.LF_RegisterOutputFile,
    }
