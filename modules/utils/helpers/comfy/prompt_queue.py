# region prompt_queue
__all__ = ["PromptQueueUnreadableError", "comfy_prompt_queue", "prompt_queue_activity"]


class PromptQueueUnreadableError(RuntimeError):
    """Raised when ComfyUI's prompt queue cannot be read, so nobody can tell whether a prompt runs."""


def comfy_prompt_queue(*methods: str):
    """
    ComfyUI's prompt queue (``PromptServer.instance.prompt_queue``), once it has each of ``methods``.

    Raises:
        PromptQueueUnreadableError: If the server has no prompt queue, or it lacks one of ``methods``.
    """
    from server import PromptServer

    queue = getattr(getattr(PromptServer, "instance", None), "prompt_queue", None)
    missing = [name for name in methods if not callable(getattr(queue, name, None))]
    if queue is None or missing:
        lacks = f"PromptServer.instance.prompt_queue.{missing[0]}" if missing else "PromptServer.instance.prompt_queue"
        raise PromptQueueUnreadableError(
            f"ComfyUI's prompt queue cannot be read ({lacks} is missing), so nobody can tell whether a prompt runs."
        )
    return queue


def prompt_queue_activity() -> tuple[int, int]:
    """
    Counts the prompts ComfyUI is running and those waiting in its queue.

    Returns:
        tuple[int, int]: (running, pending).

    Raises:
        PromptQueueUnreadableError: If the server has no prompt queue to read.
    """
    running, pending = comfy_prompt_queue("get_current_queue_volatile").get_current_queue_volatile()
    return len(running), len(pending)
# endregion
