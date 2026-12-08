import logging
import os
import re
from pathlib import Path
from typing import Iterable, Iterator, Optional, Union

__all__ = ["ROOTS_FILE", "USER_FOLDER", "PathOutsideRoots", "allowed_files", "allowed_path", "allowed_roots", "allowed_walk",
           "inside_roots", "is_safe_name", "model_folders", "opened_roots"]

PathText = Union[str, os.PathLike]

# region Roots
ROOTS_FILE = "lf_nodes_roots.txt"
"""The text file, in ComfyUI's base folder beside ``main.py``, that opens more folders to LF Nodes' path inputs:
one folder a line, absolute or relative to that folder; blank lines and ``#`` comments are skipped. It is read at
each call. The base folder itself is never a root and the file is never writable, so no node can open a folder."""

USER_FOLDER = "LF_Nodes"
"""LF Nodes' own folder in ComfyUI's user directory, the one part of it LF Nodes may write (constants re-exports it;
it lives here so this module stays free of the host's imports)."""

_NEVER_READ = frozenset({"custom_nodes"})
_SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+")
_log = logging.getLogger(__name__)


def _host():
    """ComfyUI's ``folder_paths``, looked up at each call rather than bound at import, so the module the host has
    in place is the one asked (a test's double included)."""
    import folder_paths

    return folder_paths


class PathOutsideRoots(ValueError):
    """A path a node or route was given lies outside every folder LF Nodes may touch, or is no path at all."""


_MAX_NAME = 255
_MAX_PATH = 4096
"""The longest name and path any system ComfyUI runs on can hold (NAME_MAX and Linux's PATH_MAX). Windows refuses
to resolve a longer one; POSIX resolves it without a word and fails only when it is opened, so both refuse it here."""


def _resolved(path: PathText) -> Optional[Path]:
    """``path`` resolved (links followed, ``..`` collapsed), or None when it cannot be (a NUL, too long)."""
    try:
        given = Path(path)
        if len(str(given)) > _MAX_PATH or any(len(part) > _MAX_NAME for part in given.parts):
            return None
        return given.resolve()
    except (OSError, ValueError, TypeError, RuntimeError):
        return None


def _inside(resolved: Path, roots: Iterable[Path]) -> bool:
    return any(resolved == root or resolved.is_relative_to(root) for root in roots)


def _unique(paths: Iterable[PathText]) -> list[Path]:
    unique: dict[str, Path] = {}
    for path in paths:
        resolved = _resolved(path)
        if resolved is not None:
            unique.setdefault(os.path.normcase(str(resolved)), resolved)
    return list(unique.values())


def _roots_file() -> Path:
    return Path(_host().base_path) / ROOTS_FILE


def opened_roots() -> list[Path]:
    """The folders :data:`ROOTS_FILE` opens, in its order, unresolved; none when there is no such file."""
    roots_file = _roots_file()
    try:
        text = roots_file.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    folders = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            folder = Path(line).expanduser()
            folders.append(folder if folder.is_absolute() else roots_file.parent / folder)
    return folders


def model_folders(*, skip: Iterable[str] = ()) -> list[Path]:
    """Every folder ComfyUI registers a model kind for (its own and ``extra_model_paths.yaml``'s), resolved, never
    ``custom_nodes`` nor a kind in ``skip``."""
    left_out = _NEVER_READ | set(skip)
    return _unique(path for name, (paths, _extensions) in _host().folder_names_and_paths.items()
                   if name not in left_out for path in paths)


def allowed_roots(*, write: bool = False) -> list[Path]:
    """
    The folders a user-supplied path may resolve into, resolved.

    Writes: ComfyUI's input, output and temp directories, LF Nodes' own folder in its user directory
    (``user/LF_Nodes``), and every folder :data:`ROOTS_FILE` opens. Reads also: the whole user directory, ComfyUI's
    models directory and every model folder it knows (:func:`model_folders`). Never ComfyUI's base folder.
    """
    folder_paths = _host()
    user = folder_paths.get_user_directory()
    roots: list[PathText] = [folder_paths.get_input_directory(), folder_paths.get_output_directory(),
                             folder_paths.get_temp_directory()]
    roots.append(os.path.join(user, USER_FOLDER) if write else user)
    roots += opened_roots()
    if not write:
        roots.append(folder_paths.models_dir)  # its folders ComfyUI registers no key for (onnx, intrinsic)
        roots += model_folders()
    return _unique(roots)


def inside_roots(path: PathText, *, write: bool = False, roots: Optional[Iterable[Path]] = None) -> bool:
    """Whether ``path`` resolves inside :func:`allowed_roots` (or the ``roots`` given, computed once by a caller
    that asks many times); False for a path that cannot be resolved."""
    resolved = _resolved(path)
    return resolved is not None and _inside(resolved, allowed_roots(write=write) if roots is None else roots)
# endregion

# region allowed_path
def _refuse(what: str, text: str, reason: str, *, log_detail: str) -> PathOutsideRoots:
    """The refusal for the caller, which a remote client may read, so it names only the input and its own text;
    the log line beside it, which the operator reads, names the server's folders."""
    _log.warning("LF Nodes refused %s %r: %s", what, text, log_detail)
    return PathOutsideRoots(f"{what}: '{text}' {reason}")


def allowed_path(value: PathText, *, write: bool = False, what: str = "path",
                 base: Optional[PathText] = None,
                 within: Union[PathText, Iterable[PathText], None] = None) -> Path:
    """
    Resolve a user-supplied path and keep it inside :func:`allowed_roots`.

    Args:
        value: The path as the node input or the request gave it; absolute, or relative to ``base``.
        write: True when the path is written or deleted, which narrows the roots (see :func:`allowed_roots`).
        what: The input's name, for the error.
        base: The folder a relative ``value`` is read from; ComfyUI's input directory when None.
        within: A folder, or several, the path must also stay inside (an upload folder, the model folders),
            checked after the roots.

    Returns:
        The resolved path (symlinks followed, ``..`` collapsed), which may not exist yet.

    Raises:
        PathOutsideRoots: The value is no path (not text, a NUL, unresolvable) or resolves outside every allowed
            root. Its message names the input, the text given and how to open a folder, never the server's
            folders; one warning line in the log names those.
    """
    raw = os.fspath(value) if isinstance(value, (str, os.PathLike)) else value
    if not isinstance(raw, str):
        raise PathOutsideRoots(f"{what}: a path must be text, not {type(value).__name__}")
    text = raw.strip()
    if not text:
        raise PathOutsideRoots(f"{what}: no path was given")
    if "\0" in text:
        raise PathOutsideRoots(f"{what}: a path holds no NUL character")
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = Path(base if base is not None else _host().get_input_directory()) / candidate
    resolved = _resolved(candidate)
    if resolved is None:
        raise _refuse(what, text, "is no path this system can resolve", log_detail="it cannot be resolved")
    roots = allowed_roots(write=write)
    verb = "write" if write else "read"
    if write and resolved == _resolved(_roots_file()):
        raise _refuse(what, text, f"is {ROOTS_FILE}, which no node may write", log_detail=str(resolved))
    if not _inside(resolved, roots):
        raise _refuse(
            what, text,
            f"is outside the folders LF Nodes may {verb}; list its folder in {ROOTS_FILE} beside ComfyUI's main.py "
            f"to allow it",
            log_detail=f"{resolved} is outside the folders it may {verb} ({', '.join(str(root) for root in roots)})",
        )
    if within is not None:
        folders = _unique([within] if isinstance(within, (str, os.PathLike)) else within)
        if not _inside(resolved, folders):
            raise _refuse(what, text, "is outside the folder it must stay in",
                          log_detail=f"{resolved} is outside {', '.join(str(folder) for folder in folders)}")
    return resolved
# endregion

# region Walks
def allowed_walk(folder: PathText, *, recursive: bool, write: bool = False) -> Iterator[tuple[str, list[str]]]:
    """
    Walk ``folder`` top-down as ``os.walk`` does, never leaving :func:`allowed_roots`, in name order on every system.

    ``os.scandir`` lists a folder in the filesystem's own order (by name on NTFS, by none on most Linux
    filesystems), so each folder's files and subfolders are sorted by name as NTFS lists them, compared in upper
    case and ties broken by the name itself: a folder of frames reads in the same order everywhere.

    A subfolder whose resolved path leaves the roots (a junction or a symlink out) is pruned, a file whose resolved
    path does is skipped, each said in one warning line; a folder reached twice through links is walked once.

    Yields:
        Each folder walked, as reached under ``folder`` (not resolved), and the names of its files inside the roots.

    Raises:
        PathOutsideRoots: ``folder`` itself resolves outside the roots.
    """
    roots = allowed_roots(write=write)
    allowed_path(folder, write=write, what="folder")
    seen: set[str] = set()
    pending = [os.fspath(folder)]
    while pending:
        directory = pending.pop()
        resolved = _resolved(directory)
        if resolved is None or not _inside(resolved, roots):
            _log.warning("LF Nodes skipped folder %s: it leads outside the folders it may read (%s)", directory,
                         resolved)
            continue
        key = os.path.normcase(str(resolved))
        if key in seen:
            continue
        seen.add(key)
        try:
            with os.scandir(directory) as iterator:
                entries = list(iterator)
        except OSError:
            continue  # as os.walk: a folder that cannot be listed holds nothing to read
        files, subfolders = [], []
        for entry in entries:
            try:
                is_dir, is_file = entry.is_dir(), entry.is_file()
            except OSError:
                continue
            if is_dir:
                subfolders.append(entry.path)
            elif is_file:
                if inside_roots(entry.path, roots=roots):
                    files.append(entry.name)
                else:
                    _log.warning("LF Nodes skipped file %s: it leads outside the folders it may read", entry.path)
        files.sort(key=_name_order)
        yield directory, files
        if recursive:
            subfolders.sort(key=lambda path: _name_order(os.path.basename(path)))
            pending.extend(reversed(subfolders))


def _name_order(name: str) -> tuple[str, str]:
    """The order :func:`allowed_walk` keeps: NTFS's, by name compared in upper case (so ``_`` after the letters),
    the name itself breaking a tie."""
    return name.upper(), name


def allowed_files(folder: PathText, *, recursive: bool, write: bool = False) -> Iterator[Path]:
    """Every file :func:`allowed_walk` finds in ``folder``, as reached under it."""
    for directory, names in allowed_walk(folder, recursive=recursive, write=write):
        for name in names:
            yield Path(directory) / name
# endregion

# region is_safe_name
def is_safe_name(value: object) -> bool:
    """Whether ``value`` is one name a route may put into a file or folder name: letters, digits, ``_`` and ``-``
    only, so never a separator, a drive, ``..`` or empty."""
    return isinstance(value, str) and _SAFE_NAME.fullmatch(value) is not None
# endregion
