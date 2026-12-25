"""What the LM Studio nodes share."""

from comfy_api.latest import io

LM_STUDIO_CHAT_URL = "http://127.0.0.1:1234/api/v1/chat"


def url_input(tooltip: str) -> io.Input:
    return io.String.Input("url", default=LM_STUDIO_CHAT_URL, tooltip=tooltip)


def timeout_input() -> io.Input:
    return io.Int.Input("timeout", optional=True, default=120, min=1)


class Residency:
    """A node whose work is to change which models LM Studio holds, so it runs every time."""

    @classmethod
    def fingerprint_inputs(cls, **_):
        # External model residency is not represented by Comfy's input cache.
        return float("nan")
