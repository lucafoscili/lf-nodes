import os
from pathlib import Path
from typing import Union

import folder_paths

__all__ = ["EXTRA_ROOTS_KEY", "PathOutsideRoots", "allowed_path", "allowed_roots"]

# region Roots
EXTRA_ROOTS_KEY = "lf_nodes_roots"
"""The ``extra_model_paths.yaml`` key that opens more folders to LF Nodes' path inputs, one folder a line:

    my_folders:
      base_path: D:/projects
      lf_nodes_roots: |
        recordings
        renders
"""

_NEVER_READ = frozenset({"custom_nodes"})


class PathOutsideRoots(ValueError):
    """A path a node or route was given lies outside every folder LF Nodes may touch."""


def allowed_roots(*, write: bool = False) -> list[Path]:
    """
    The folders a user-supplied path may resolve into.

    Reads and writes: ComfyUI's input, output, temp and user directories, and each folder registered under
    ``lf_nodes_roots`` in ``extra_model_paths.yaml``. Reads also: every model folder ComfyUI knows (its own and
    ``extra_model_paths.yaml``'s), never ``custom_nodes``.
    """
    roots = [folder_paths.get_input_directory(), folder_paths.get_output_directory(),
             folder_paths.get_temp_directory(), folder_paths.get_user_directory()]
    known = folder_paths.folder_names_and_paths
    roots += known[EXTRA_ROOTS_KEY][0] if EXTRA_ROOTS_KEY in known else []
    if not write:
        for name, (paths, _extensions) in known.items():
            if name not in _NEVER_READ and name != EXTRA_ROOTS_KEY:
                roots += paths
    unique: dict[str, Path] = {}
    for root in roots:
        resolved = Path(root).resolve()
        unique.setdefault(os.path.normcase(str(resolved)), resolved)
    return list(unique.values())
# endregion

# region allowed_path
def allowed_path(value: Union[str, os.PathLike[str]], *, write: bool = False, what: str = "path",
                 base: Union[str, os.PathLike[str], None] = None) -> Path:
    """
    Resolve a user-supplied path and keep it inside :func:`allowed_roots`.

    Args:
        value: The path as the node input or the request gave it; absolute, or relative to ``base``.
        write: True when the path is written or deleted, which narrows the roots (see :func:`allowed_roots`).
        what: The input's name, for the error.
        base: The folder a relative ``value`` is read from; ComfyUI's input directory when None.

    Returns:
        The resolved path (symlinks followed, ``..`` collapsed), which may not exist yet.

    Raises:
        PathOutsideRoots: The resolved path is outside every allowed root; its message names the roots and how to
            add one.
    """
    text = os.fspath(value).strip() if value is not None else ""
    if not text:
        raise PathOutsideRoots(f"{what}: no path was given")
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = Path(base if base is not None else folder_paths.get_input_directory()) / candidate
    resolved = candidate.resolve()
    roots = allowed_roots(write=write)
    if any(resolved == root or resolved.is_relative_to(root) for root in roots):
        return resolved
    raise PathOutsideRoots(
        f"{what}: '{text}' is outside the folders LF Nodes may {'write' if write else 'read'} "
        f"({', '.join(str(root) for root in roots)}); add its folder under '{EXTRA_ROOTS_KEY}' in "
        f"ComfyUI's extra_model_paths.yaml to allow it"
    )
# endregion
