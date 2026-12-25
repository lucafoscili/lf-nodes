import aiohttp

from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ._proxy import proxy_headers, proxy_url, stamped
from ...utils.constants import Input
from ...utils.helpers.api import create_ui_logger
from ...utils.helpers.conversion.base64_to_tensor import base64_to_tensor
from ...utils.helpers.logic import normalize_output_image
from ...utils.node import lf_schema, ui_widget

_STYLE_PRESETS = [
    "", "enhance", "anime", "photographic", "digital-art", "comic-book", "fantasy-art", "line-art", "analog-film",
    "neon-punk", "isometric", "low-poly", "origami", "modeling-compound", "cinematic", "3d-model", "pixel-art",
    "tile-texture",
]

# region LF_StabilityAPI
class LF_StabilityAPI(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_StabilityAPI", "Stability AI (Image Gen)", CATEGORY,
            inputs=[
                io.String.Input("prompt", default="", multiline=True,
                                tooltip="Text prompt to generate image from."),
                io.String.Input("model", optional=True, default="stable-diffusion-xl-1024-v1-0",
                                tooltip="Stability AI model to use for generation."),
                io.String.Input("negative_prompt", optional=True, default="", multiline=True,
                                tooltip="Negative prompt to avoid in generation."),
                io.Int.Input("width", optional=True, default=512, min=64, max=2048, step=64,
                             tooltip="Width of generated image."),
                io.Int.Input("height", optional=True, default=512, min=64, max=2048, step=64,
                             tooltip="Height of generated image."),
                io.Int.Input("steps", optional=True, default=20, min=10, max=150, step=1,
                             tooltip="Number of diffusion steps."),
                io.Float.Input("cfg_scale", optional=True, default=7.0, min=0.0, max=35.0, step=0.1,
                               tooltip="Classifier-free guidance scale."),
                io.Int.Input("samples", optional=True, default=1, min=1, max=10, step=1,
                             tooltip="Number of images to generate."),
                io.Combo.Input("style_preset", optional=True, options=_STYLE_PRESETS,
                               tooltip="Style preset to use for generation."),
                io.Int.Input("timeout", optional=True, default=120, tooltip="Request timeout in seconds."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.Image.Output(display_name="images", tooltip="Generated images from Stability AI."),
                io.Image.Output(display_name="image_list", tooltip="Individual generated images in response order.",
                                is_output_list=True),
            ],
        )

    @classmethod
    async def execute(cls, prompt="", model=None, negative_prompt="", width=512, height=512, steps=20, cfg_scale=7.0,
                      samples=1, style_preset="", timeout=120, _test_session=None, **_) -> io.NodeOutput:
        model = model or "stable-diffusion-v1-6"
        width = int(width)
        height = int(height)
        steps = int(steps)
        cfg_scale = float(cfg_scale)
        samples = int(samples)
        logger = create_ui_logger("stabilityapi", cls.hidden.unique_id)

        logger.log("Sending generation request...")

        url = proxy_url("stability", logger)

        timeout_sec = int(timeout or 120)

        if not prompt:
            logger.log("Prompt must not be empty.")
            raise ValueError("Prompt must not be empty.")

        text_prompts = [{"text": prompt, "weight": 1}]
        if negative_prompt:
            text_prompts.append({"text": negative_prompt, "weight": -1})

        payload: dict[str, Any] = {
            "model": model,
            "text_prompts": text_prompts,
            "cfg_scale": cfg_scale,
            "height": height,
            "width": width,
            "samples": samples,
            "steps": steps
        }

        if style_preset:
            payload["style_preset"] = style_preset

        headers = proxy_headers("stability")

        session_cm = _test_session if _test_session is not None else aiohttp.ClientSession()
        async with session_cm as session:
            async with session.post(url, headers=headers, json=payload, timeout=timeout_sec) as resp:
                text_status = await resp.text()
                try:
                    data = await resp.json()
                except Exception:
                    logger.log("Failed to parse JSON response.")
                    raise ValueError(f"Failed to parse response: {text_status}")

        if resp.status != 200:
            logger.log(f"Error from Stability API: {resp.status} {text_status}")
            raise ValueError(f"Stability API error: {resp.status} - {text_status}")

        data = stamped(data, resp.status)

        # Parse generated images from response
        generated_images = []
        if "artifacts" in data:
            for artifact in data["artifacts"]:
                if "base64" in artifact:
                    try:
                        # Convert base64 to tensor
                        image_tensor = base64_to_tensor(artifact["base64"])
                        generated_images.append(image_tensor)
                    except Exception as e:
                        logger.log(f"Failed to decode image: {e}")
                        continue

        if not generated_images:
            logger.log("No images were generated.")
            raise ValueError("No images were generated from Stability AI.")

        logger.log(f"Successfully generated {len(generated_images)} image(s).")

        batch_groups, image_list = normalize_output_image(generated_images)
        return io.NodeOutput(batch_groups[0], image_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_StabilityAPI": LF_StabilityAPI,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_StabilityAPI": "Stability AI (Image Gen)",
}
# endregion
