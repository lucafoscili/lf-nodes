from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.api import request_local_chat_completion
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.node import JSON, lf_schema, show, ui_widget


_REASONING_OPTIONS = ("auto", "off", "on")


def _scalar(value: Any) -> Any:
    if isinstance(value, list) and not value:
        return None
    return normalize_list_to_value(value)


# region LF_LocalChatCompletions
class LF_LocalChatCompletions(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LocalChatCompletions", "Local chat completions", CATEGORY,
            is_input_list=True,
            inputs=[
                io.String.Input("prompt", default="", multiline=True,
                                tooltip="User prompt sent to the local chat-completions endpoint."),
                io.String.Input("url", default="http://127.0.0.1:1234/v1/chat/completions",
                                tooltip="Local OpenAI-compatible /v1/chat/completions or LM Studio native /api/v1/chat "
                                        "endpoint."),
                io.String.Input("system_message", optional=True, default="", multiline=True,
                                tooltip="Optional system instruction sent before the user prompt."),
                io.Image.Input("image", optional=True,
                               tooltip="Optional ordered reference images for a vision-capable model."),
                io.String.Input("model", optional=True, default="",
                                tooltip="Optional. Blank LM Studio native chat requests use the sole loaded LLM "
                                        "instance."),
                io.Float.Input("temperature", optional=True, default=0.2, min=0.0, max=2.0, step=0.1,
                               tooltip="Controls response randomness."),
                io.Int.Input("max_tokens", optional=True, default=4096, min=1,
                             tooltip="Response token budget, including any model reasoning."),
                io.Int.Input("timeout", optional=True, default=120, min=1, tooltip="Request timeout in seconds."),
                ui_widget(Input.LF_CODE, ""),
                io.Combo.Input("reasoning", optional=True, options=list(_REASONING_OPTIONS), default="auto",
                               tooltip="LM Studio native reasoning control. auto uses the model default; off/on require "
                                       "/api/v1/chat."),
            ],
            outputs=[
                io.String.Output(display_name="text", tooltip="Exact answer text returned by the local model."),
                JSON.Output(display_name="response_json", tooltip="Complete JSON response returned by the endpoint."),
            ],
        )

    @classmethod
    def execute(cls, prompt="", url="", system_message="", model="", temperature=0.2, max_tokens=4096,
                reasoning="auto", timeout=120, image=None, **_) -> io.NodeOutput:
        text, response_data = request_local_chat_completion(
            _scalar(prompt),
            _scalar(url),
            system_message=_scalar(system_message),
            images=normalize_input_image(image),
            model=_scalar(model),
            temperature=_scalar(temperature),
            max_tokens=_scalar(max_tokens),
            reasoning=_scalar(reasoning),
            timeout=_scalar(timeout),
        )
        return io.NodeOutput(text, response_data, ui=show(cls, {"value": text}))
# endregion


# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LocalChatCompletions": LF_LocalChatCompletions,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LocalChatCompletions": "Local chat completions",
}
# endregion
