# region progress_steps
__all__ = ["ProgressSteps"]


class ProgressSteps:
    """A long run's steps as ComfyUI sees them: before each, its interrupt is heard (an interrupted run stops there,
    raising ComfyUI's own InterruptProcessingException), and after each, the node's progress bar moves one step.

    One instance is one bar of ``total`` steps; a run of several passes over its items (reading them, then measuring
    them) walks each pass through ``each`` on the same instance, its ``total`` counting every pass."""

    def __init__(self, total: int):
        from comfy import utils

        self._bar = utils.ProgressBar(int(total))

    def each(self, items):
        """Every one of ``items``, ComfyUI's interrupt heard before it and the bar stepped once the caller is done
        with it (when the caller asks for the next, or ends the loop)."""
        from comfy import model_management

        for item in items:
            model_management.throw_exception_if_processing_interrupted()
            yield item
            self._bar.update(1)


# endregion
