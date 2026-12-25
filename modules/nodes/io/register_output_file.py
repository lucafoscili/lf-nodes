"""Register an existing output-root file in ComfyUI's durable history."""

from __future__ import annotations

import unicodedata
from pathlib import Path, PureWindowsPath
from typing import Any

import folder_paths
from comfy_api.latest import io

from . import CATEGORY, file_payload
from ...utils.constants import Input
from ...utils.node import lf_schema, tell, ui_widget


OUTPUT_FILE_RECEIPT_SCHEMA = "lf.output_file.receipt.v1"
_MAX_HISTORY_PATH_LENGTH = 1024


def _unwrap_path(value: Any) -> str:
    while isinstance(value, (list, tuple)):
        if len(value) != 1:
            raise ValueError("relative_path must identify exactly one output file.")
        value = value[0]
    if not isinstance(value, str) or not value:
        raise ValueError("relative_path must be a non-empty string.")
    return value


def _normalize_relative_path(value: Any) -> str:
    raw = _unwrap_path(value)
    if any(unicodedata.category(character) == "Cc" for character in raw):
        raise ValueError("relative_path cannot contain control characters.")

    portable = raw.replace("\\", "/")
    windows_path = PureWindowsPath(raw)
    if portable.startswith("/") or windows_path.is_absolute() or windows_path.drive:
        raise ValueError(
            "relative_path must be relative to the ComfyUI output directory."
        )

    raw_parts = portable.split("/")
    if any(
        part == ".." or (part.startswith("..") and not part[2:].strip(" ."))
        for part in raw_parts
    ):
        raise ValueError("relative_path cannot contain parent traversal.")

    parts = [part for part in raw_parts if part not in {"", "."}]
    if not parts:
        raise ValueError("relative_path must identify a file.")
    if any(":" in part for part in parts):
        raise ValueError("relative_path cannot contain a drive or alternate stream.")

    normalized = "/".join(parts)
    if len(normalized) > _MAX_HISTORY_PATH_LENGTH:
        raise ValueError("relative_path is too long for ComfyUI history.")
    return normalized


def _resolve_output_file(value: Any) -> tuple[str, int]:
    normalized = _normalize_relative_path(value)
    try:
        output_root = Path(folder_paths.get_output_directory()).resolve(strict=True)
    except (OSError, RuntimeError, TypeError):
        raise ValueError("The ComfyUI output directory is unavailable.") from None
    if not output_root.is_dir():
        raise ValueError("The ComfyUI output directory is unavailable.")

    candidate = output_root.joinpath(*normalized.split("/"))
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        raise ValueError("relative_path does not identify an existing output file.") from None

    try:
        canonical_relative = resolved.relative_to(output_root).as_posix()
    except ValueError:
        raise ValueError(
            "relative_path resolves outside the ComfyUI output directory."
        ) from None

    if not resolved.is_file():
        raise ValueError("relative_path must identify a regular output file.")
    try:
        byte_length = resolved.stat().st_size
    except OSError:
        raise ValueError("The output file could not be inspected.") from None
    return canonical_relative, byte_length


# region LF_RegisterOutputFile
class LF_RegisterOutputFile(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_RegisterOutputFile", "Register output file", CATEGORY,
            inputs=[
                io.String.Input("relative_path", default="", tooltip=(
                    "Existing file path relative to ComfyUI's output directory. "
                    "Use this after a third-party node writes a file without "
                    "publishing it to history.")),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                io.String.Output(display_name="relative_path",
                                 tooltip="Normalized path relative to the ComfyUI output directory."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, relative_path: str, **_) -> io.NodeOutput:
        normalized, byte_length = _resolve_output_file(relative_path)
        payload = file_payload(OUTPUT_FILE_RECEIPT_SCHEMA, normalized, byte_length, "file", "Output file registered.")
        tell(cls, {"dataset": payload["dataset"]})

        return io.NodeOutput(normalized, ui={"lf_output": [payload]})
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_RegisterOutputFile": LF_RegisterOutputFile,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_RegisterOutputFile": "Register output file",
}
# endregion
