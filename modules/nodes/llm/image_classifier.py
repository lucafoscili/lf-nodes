from comfy_api.latest import io

from . import CATEGORY
from ._chat import (
    character_bio_input,
    chat_request,
    max_tokens_input,
    prompt_input,
    seed_input,
    send_chat,
    temperature_input,
    url_input,
)
from ...utils.constants import HEADERS, Input, get_image_classifier_system
from ...utils.helpers.api import build_openai_multimodal_content, require_response_text
from ...utils.helpers.api.resolve_url import local_proxy_request_options, resolve_api_url
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_ImageClassifier
class LF_ImageClassifier(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ImageClassifier", "LLM Image classifier", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="The image that the LLM will try to classify."),
                temperature_input(0.7),
                max_tokens_input(
                    500,
                    "Response token budget, including reasoning on models that use it. Increase this if the model runs "
                    "out before answering; use the prompt to request a shorter caption.",
                ),
                prompt_input(),
                seed_input(),
                url_input(),
                character_bio_input(optional=True),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="request_json", tooltip="Request payload for the image classification."),
                JSON.Output(display_name="response_json", tooltip="Response from the image classification API."),
                io.String.Output(display_name="message",
                                 tooltip="Final generated answer from the image classification."),
            ],
        )

    @classmethod
    def execute(cls, image, temperature, max_tokens, prompt, seed, url, character_bio="", **_) -> io.NodeOutput:
        url = normalize_list_to_value(url)
        request = chat_request(
            normalize_list_to_value(temperature),
            normalize_list_to_value(max_tokens),
            normalize_list_to_value(seed),
            get_image_classifier_system(normalize_list_to_value(character_bio)),
            build_openai_multimodal_content(normalize_input_image(image), normalize_list_to_value(prompt)),
        )

        # Resolve relative/local proxy paths to absolute URL using helper
        response_data, message = send_chat(
            resolve_api_url(url), request, "Image classification", **local_proxy_request_options(url, HEADERS),
        )
        message = require_response_text(response_data, message)

        tell(cls, {"value": message})

        return io.NodeOutput(request, response_data, message)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImageClassifier": LF_ImageClassifier,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImageClassifier": "LLM Image classifier",
}
# endregion
