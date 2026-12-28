import aiohttp
import json

from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ._proxy import proxy_headers, proxy_url, stamped, unused_reply
from ...utils.constants import Input
from ...utils.helpers.api import (
    clean_code_fences,
    create_ui_logger,
    parse_gemini_image,
    parse_gemini_json_output,
    parse_gemini_response,
)
from ...utils.helpers.conversion.tensor_to_base64 import tensor_to_base64
from ...utils.node import JSON, lf_schema, ui_widget

# region LF_GeminiAPI
class LF_GeminiAPI(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_GeminiAPI", "Gemini API (Google)", CATEGORY,
            inputs=[
                io.String.Input("prompt", default="", tooltip="Text prompt to send to Gemini."),
                io.String.Input("model", optional=True, default="gemini-2.5-image", tooltip="Gemini model to call."),
                io.Int.Input("timeout", optional=True, default=60, tooltip="Request timeout in seconds."),
                io.Image.Input("image", optional=True, tooltip="Optional reference image for multimodal models."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="text",
                                 tooltip="The answer's text (may include code fences). Empty when the reply holds none."),
                io.String.Output(display_name="clean",
                                 tooltip="Cleaned text output with code fences removed (plain SVG or text)."),
                JSON.Output(display_name="raw_json", tooltip="Full Gemini JSON response as string."),
                JSON.Output(display_name="json",
                            tooltip="Parsed JSON string when the output is valid JSON, otherwise empty."),
                io.Image.Output(display_name="image",
                                tooltip="Generated or processed image from multimodal models."),
            ],
        )

    @classmethod
    async def execute(cls, prompt="", model=None, timeout=60, image=None, _test_session=None, **_) -> io.NodeOutput:
        model = model or "gemini-2.5-flash-image"
        logger = create_ui_logger("geminiapi", cls.hidden.unique_id)

        logger.log("Sending request...")

        url = proxy_url("gemini", logger)

        timeout_sec = int(timeout or 60)

        if not prompt:
            logger.log("Prompt must not be empty.")
            raise ValueError("Prompt must not be empty.")

        parts = [{"text": prompt}]

        if image is not None:
            base64_data = tensor_to_base64(image)
            if isinstance(base64_data, list):
                base64_data = base64_data[0]

            parts.append({
                "inline_data": {
                    "mime_type": "image/jpeg",  # Assume JPEG for now
                    "data": base64_data
                }
            })

        payload: dict[str, Any] = {
            "contents": [
                {
                    "parts": parts
                }
            ],
            "model": model
        }

        headers = proxy_headers("gemini")

        session_cm = _test_session if _test_session is not None else aiohttp.ClientSession()
        async with session_cm as session:
            async with session.post(url, headers=headers, json=payload, timeout=timeout_sec) as resp:
                text_status = await resp.text()
                try:
                    data = await resp.json()
                except Exception:
                    logger.log("Failed to parse JSON response.")
                    return io.NodeOutput(*unused_reply(text_status, text_status, resp.status, image))

        logger.log(f"Received response with status {resp.status}.")
        if resp.status != 200:
            logger.log(f"Error from Gemini API: {resp.status} {text_status}")
            return io.NodeOutput(*unused_reply(text_status, data, resp.status, image))

        data = stamped(data, resp.status)

        extracted = parse_gemini_response(data)
        raw_json = json.dumps(data, ensure_ascii=False)
        clean_text = clean_code_fences(extracted)
        json_text = parse_gemini_json_output(data, clean_text)

        output_image = parse_gemini_image(data)
        answered = bool(extracted) or output_image is not None
        if output_image is None:
            output_image = image  # Fallback to input image

        logger.log("Request completed successfully." if answered
                   else "The reply holds no text and no picture. raw_json has all of it.")

        return io.NodeOutput(extracted, clean_text, raw_json, json_text, output_image)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_GeminiAPI": LF_GeminiAPI,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_GeminiAPI": "Gemini API (Google)",
}
# endregion
