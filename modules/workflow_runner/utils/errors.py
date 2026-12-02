import traceback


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


def failure_text(exc: BaseException) -> str:
    """``exc``'s whole traceback as text, for a log message that must stand alone.

    A handler that writes only ``record.getMessage()`` (ComfyUI-Manager's file log, ``user/comfyui.log``) drops the
    traceback ``logging.exception`` attaches as ``exc_info``; one carried in the message survives every handler.
    """
    return "".join(traceback.format_exception(exc)).rstrip()
