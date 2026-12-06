import re
import traceback

# An absolute path inside a message: a drive (``F:\`` or ``F:/``), a UNC share (``\\host\``) or a POSIX root with at
# least one folder below it (``/home/x``). A URL's ``//host/a`` is never one: no word, ``:`` or ``/`` may come first.
# It runs to the next quote, whitespace or character no path holds; doubled backslashes (a ``repr``'s) are separators.
_ABSOLUTE_PATH = re.compile(
    r"""(?:(?<![\w])[A-Za-z]:[\\/]|(?<![\w\\])\\\\(?=\w)|(?<![\w:/.\\])/(?=[^\s/'"<>|]+/))[^\s'"<>|*?]*"""
)


class WorkflowRunnerError(Exception):
    pass

class ValidationError(WorkflowRunnerError):
    pass

class NotFoundError(WorkflowRunnerError):
    pass

class ServiceError(WorkflowRunnerError):
    pass


def failure_place(exc: BaseException) -> str:
    """Where ``exc`` was raised: ``file:line in function`` of its innermost frame, or ``""`` without a traceback.

    An ``OSError`` raised by a read or a write carries no file name of its own (Windows' C runtime denies one as a
    bare ``[Errno 13] Permission denied``), so its place is what tells which file it was.
    """
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return ""
    frame = frames[-1]
    return f"{frame.filename}:{frame.lineno} in {frame.name}"


def without_server_paths(text: str) -> str:
    """``text`` with each absolute path cut to its last name: what an API caller may read of the server's files.

    The whole path stays the log's (``failure_text``, ``failure_place``); a remote caller learns the file's name and
    never the server's folders.
    """

    def last_name(match: re.Match[str]) -> str:
        parts = [part for part in re.split(r"[\\/]+", match.group(0)) if part]
        return parts[-1] if parts else ""

    return _ABSOLUTE_PATH.sub(last_name, text)


def public_reason(exc: BaseException) -> str:
    """Why ``exc`` failed, for an API caller: ``Type: message`` with no absolute path of the server's in it."""
    return f"{type(exc).__name__}: {without_server_paths(str(exc))}"


def failure_text(exc: BaseException) -> str:
    """``exc``'s whole traceback as text, for a log message that must stand alone.

    A handler that writes only ``record.getMessage()`` (ComfyUI-Manager's file log, ``user/comfyui.log``) drops the
    traceback ``logging.exception`` attaches as ``exc_info``; one carried in the message survives every handler.
    """
    return "".join(traceback.format_exception(exc)).rstrip()
