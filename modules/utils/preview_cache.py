"""Where LF Nodes' preview cache is. Its links say ``type=input`` for good, since saved workflows and history hold them;
its files are under ComfyUI's output folder, which nothing walks, while a walk of input is part of every start and node
list (``prestartup_script.py`` moves an older cache there)."""

import os
from typing import Any

__all__ = ["PREVIEW_CACHE_SUBDIR", "is_preview_link", "preview_cache_base", "preview_cache_folder"]


PREVIEW_CACHE_SUBDIR = "_lf_external_previews"
"""Owned here, where the Runner reads it without the host; constants re-exports it."""


def _host():
    """ComfyUI's ``folder_paths``, looked up at each call, so a test's double is the one asked."""
    import folder_paths

    return folder_paths


def preview_cache_base() -> str:
    """The ComfyUI folder the cache is in: input while a cache is still there, else output."""
    host = _host()
    older = host.get_input_directory()
    return older if os.path.isdir(os.path.join(older, PREVIEW_CACHE_SUBDIR)) else host.get_output_directory()


def preview_cache_folder() -> str:
    return os.path.join(preview_cache_base(), PREVIEW_CACHE_SUBDIR)


def is_preview_link(storage_type: Any, subfolder: Any) -> bool:
    """Whether a link's ``type`` and ``subfolder`` lead into the cache, so its file is under :func:`preview_cache_base`
    and not under the folder its type names."""
    if storage_type != "input" or not isinstance(subfolder, str):
        return False
    parts = subfolder.replace("\\", "/").strip("/").split("/")
    return parts[0] == PREVIEW_CACHE_SUBDIR and ".." not in parts
