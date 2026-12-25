import aiohttp
import json

from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ._proxy import proxy_headers, proxy_url, stamped, unused_reply
from ...utils.constants import Input
from ...utils.helpers.api import (
    build_openai_multimodal_content,
    clean_code_fences,
    create_ui_logger,
    parse_openai_json_output,
    parse_openai_response,
)
from ...utils.node import JSON, lf_schema, ui_widget

# region LF_OpenAIAPI
class LF_OpenAIAPI(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_OpenAIAPI", "OpenAI API (Chat)", CATEGORY,
            inputs=[
                io.String.Input("prompt", default="", tooltip="Text prompt to send to OpenAI."),
                io.String.Input("model", optional=True, default="gpt-4", tooltip="OpenAI model to call."),
                io.String.Input("system_message", optional=True, default="You are a helpful assistant.",
                                tooltip="System message to set context."),
                io.Float.Input("temperature", optional=True, default=0.7, min=0.0, max=2.0, step=0.1,
                               tooltip="Controls randomness (0.0-2.0)."),
                io.Int.Input("max_tokens", optional=True, default=1000, min=1, max=4096,
                             tooltip="Maximum tokens to generate."),
                io.Int.Input("timeout", optional=True, default=60, tooltip="Request timeout in seconds."),
                io.Image.Input("image", optional=True, tooltip="Optional reference image for multimodal models."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="text",
                                 tooltip="Primary text output extracted from OpenAI response."),
                io.String.Output(display_name="clean", tooltip="Cleaned text output with code fences removed."),
                JSON.Output(display_name="raw_json", tooltip="Full OpenAI JSON response as string."),
                JSON.Output(display_name="json",
                            tooltip="Parsed JSON string when the output is valid JSON, otherwise empty."),
                io.Image.Output(display_name="image", tooltip="Input image for multimodal models."),
            ],
        )

    @classmethod
    async def execute(cls, prompt="", model=None, system_message=None, temperature=0.7, max_tokens=1000, timeout=60,
                      image=None, _test_session=None, **_) -> io.NodeOutput:
        model = model or "gpt-4"
        system_message = system_message or "You are a helpful assistant."
        temperature = float(temperature)
        max_tokens = int(max_tokens)
        logger = create_ui_logger("openaiapi", cls.hidden.unique_id)

        logger.log("Sending request...")

        url = proxy_url("openai", logger)

        timeout_sec = int(timeout or 60)

        if not prompt:
            logger.log("Prompt must not be empty.")
            raise ValueError("Prompt must not be empty.")

        # Build user message content
        user_content = build_openai_multimodal_content(image, prompt)

        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_message},
                {"role": "user", "content": user_content}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens
        }

        headers = proxy_headers("openai")

        session_cm = _test_session if _test_session is not None else aiohttp.ClientSession()
        async with session_cm as session:
            async with session.post(url, headers=headers, json=payload, timeout=timeout_sec) as resp:
                text_status = await resp.text()
                try:
                    data = await resp.json()
                except Exception:
                    logger.log("Failed to parse JSON response.")
                    return io.NodeOutput(*unused_reply(text_status, text_status, resp.status, image))

        data = stamped(data, resp.status)

        extracted = parse_openai_response(data)
        raw_json = json.dumps(data, ensure_ascii=False)
        clean_text = clean_code_fences(extracted)
        json_text = parse_openai_json_output(data, clean_text)

        logger.log("Request completed successfully.")

        return io.NodeOutput(extracted, clean_text, raw_json, json_text, image)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_OpenAIAPI": LF_OpenAIAPI,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_OpenAIAPI": "OpenAI API (Chat)",
}
# endregion
