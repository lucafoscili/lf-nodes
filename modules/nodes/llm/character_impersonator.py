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
from ...utils.constants import HEADERS, Input, get_character_impersonator_system
from ...utils.helpers.api import build_openai_multimodal_content
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_CharacterImpersonator
class LF_CharacterImpersonator(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CharacterImpersonator", "LLM <-> Character", CATEGORY,
            inputs=[
                temperature_input(0.7),
                max_tokens_input(500),
                prompt_input(),
                seed_input(),
                character_bio_input(),
                url_input(),
                io.Image.Input("image", optional=True,
                               tooltip="An optional image that can be included in the generation process to influence "
                                       "the output based on visual cues."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="request_json", tooltip="Request payload for the character impersonation."),
                JSON.Output(display_name="response_json",
                            tooltip="Response from the character impersonation API."),
                io.String.Output(display_name="answer",
                                 tooltip="Final generated answer from the character impersonation."),
            ],
        )

    @classmethod
    def execute(cls, temperature, max_tokens, prompt, seed, character_bio, url, image=None, **_) -> io.NodeOutput:
        request = chat_request(
            normalize_list_to_value(temperature),
            normalize_list_to_value(max_tokens),
            normalize_list_to_value(seed),
            get_character_impersonator_system(normalize_list_to_value(character_bio)),
            build_openai_multimodal_content(normalize_input_image(image), normalize_list_to_value(prompt)),
        )

        response_data, message = send_chat(
            normalize_list_to_value(url), request, "Character impersonation", headers=HEADERS,
        )

        tell(cls, {"value": message})

        return io.NodeOutput(request, response_data, message)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_CharacterImpersonator": LF_CharacterImpersonator,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CharacterImpersonator": "LLM <-> Character",
}
# endregion
