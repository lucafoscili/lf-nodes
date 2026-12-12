import json
import torch

from ...utils.allowed_url import endpoint_request
from ...utils.helpers.api.resolve_url import local_proxy_request_options, resolve_api_url

from . import CATEGORY
from ...utils.constants import FUNCTION, HEADERS, Input, INT_MAX, get_image_classifier_system
from ...utils.helpers.api import build_openai_multimodal_content, handle_response, require_response_text
from ...utils.helpers.comfy import safe_send_sync
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value

# region LF_ImageClassifier
class LF_ImageClassifier:
    @classmethod
    def INPUT_TYPES(self):
        return {
            "required": {
                "image" : (Input.IMAGE, {
                    "default": None,
                    "tooltip": "The image that the LLM will try to classify."
                }),
                "temperature" : (Input.FLOAT, {
                    "max": 1.901,
                    "min": 0.1,
                    "step": 0.1,
                    "round": 0.1,
                    "default": 0.7,
                    "tooltip": "Controls the randomness of the generated text. Higher values make the output more random."
                }),
                "max_tokens" : (Input.INTEGER, {
                    "max": 8000,
                    "min": 20,
                    "step": 10,
                    "default": 500,
                    "tooltip": "Response token budget, including reasoning on models that use it. Increase this if the model runs out before answering; use the prompt to request a shorter caption."
                }),
                "prompt": (Input.STRING, {
                    "multiline": True,
                    "default": "",
                    "tooltip": "The initial input or question that guides the generation process. Can be a single line or multiple lines of text."
                }),
                "seed": (Input.INTEGER, {
                    "default": 42,
                    "min": 0,
                    "max": INT_MAX,
                    "tooltip": "Determines the starting point for generating random numbers. Setting a specific seed ensures reproducibility of results."
                }),
                "url": (Input.STRING, {
                    "default": "http://localhost:5001/v1/chat/completions",
                    "tooltip": "URL of the local endpoint where the request is sent."
                }),
            },
            "optional": {
                "character_bio": (Input.STRING, {
                    "multiline": True,
                    "default": "",
                    "tooltip": "Biographical details of the character to be impersonated. Helps in shaping the tone and content of the generated text."
                }),
                "ui_widget" : (Input.LF_CODE, {
                    "default": ""
                })
            },
            "hidden": {
                "node_id": "UNIQUE_ID"
            }
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    OUTPUT_TOOLTIPS = (
        "Request payload for the image classification.",
        "Response from the image classification API.",
        "Final generated answer from the image classification."
    )
    RETURN_NAMES = ("request_json", "response_json", "message")
    RETURN_TYPES = (Input.JSON, Input.JSON, Input.STRING)

    def on_exec(self, **kwargs: dict):
        temperature: float = normalize_list_to_value(kwargs.get("temperature"))
        max_tokens: int = normalize_list_to_value(kwargs.get("max_tokens"))
        prompt: str = normalize_list_to_value(kwargs.get("prompt"))
        seed: int = normalize_list_to_value(kwargs.get("seed"))
        url: str = normalize_list_to_value(kwargs.get("url"))
        image: list[torch.Tensor] = normalize_input_image(kwargs.get("image"))
        character_bio: str = normalize_list_to_value(kwargs.get("character_bio", ""))

        system = get_image_classifier_system(character_bio)

        content = build_openai_multimodal_content(image, prompt)

        request = {
            "temperature": temperature,
            "max_tokens": max_tokens,
            "seed": seed,
            "messages": [
              {
                "role": "system",
                "content": system
              },
              {
                "role": "user",
                "content": content
              },
            ],
        }

        # Resolve relative/local proxy paths to absolute URL using helper
        resolved_url = resolve_api_url(url)

        response = endpoint_request(
            "post",
            resolved_url,
            data=json.dumps(request),
            **local_proxy_request_options(url, HEADERS),
        )
        status_code, method, message = handle_response(response, method="POST")
        if status_code != 200:
            raise ValueError(
                f"Image classification request failed with HTTP status {status_code} "
                f"({method}). Check the endpoint and its access configuration."
            )
        response_data = response.json()
        message = require_response_text(response_data, message)

        safe_send_sync("imageclassifier", {
            "value": message,
        }, kwargs.get("node_id"))

        return (request, response_data, message)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImageClassifier": LF_ImageClassifier,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImageClassifier": "LLM Image classifier",
}
# endregion
