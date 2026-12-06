# region prompt_queue
__all__ = ["PromptQueueUnreadableError", "prompt_queue_activity"]


class PromptQueueUnreadableError(RuntimeError):
    """Raised when ComfyUI's prompt queue cannot be read, so nobody can tell whether a prompt runs."""


def prompt_queue_activity() -> tuple[int, int]:
    """
    Counts the prompts ComfyUI is running and those waiting in its queue.

    Returns:
        tuple[int, int]: (running, pending).

    Raises:
        PromptQueueUnreadableError: If the server has no prompt queue to read.
    """
    from server import PromptServer

    queue = getattr(getattr(PromptServer, "instance", None), "prompt_queue", None)
    read = getattr(queue, "get_current_queue_volatile", None)
    if not callable(read):
        raise PromptQueueUnreadableError(
            "ComfyUI's prompt queue cannot be read (PromptServer.instance.prompt_queue."
            "get_current_queue_volatile is missing), so nobody can tell whether a prompt runs."
        )
    running, pending = read()
    return len(running), len(pending)
# endregion
