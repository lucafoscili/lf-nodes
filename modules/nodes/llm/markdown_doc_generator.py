from comfy_api.latest import io

from . import CATEGORY
from ._chat import chat_request, max_tokens_input, seed_input, send_chat, temperature_input, url_input
from ...utils.constants import HEADERS, Input, get_doc_generator_system
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_MarkdownDocGenerator
class LF_MarkdownDocGenerator(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_MarkdownDocGenerator", "Markdown doc. generator", CATEGORY,
            inputs=[
                io.String.Input("prompt", default="", multiline=True, tooltip="The source file to document."),
                temperature_input(0.5),
                max_tokens_input(2000),
                seed_input(),
                url_input("URL of the local endpoint for the LLM."),
                io.String.Input("extra_context", optional=True, default="", multiline=True,
                                tooltip="Additional context to guide the LLM (out of scope constants and helpers "
                                        "definitions)."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="request_json", tooltip="Request payload for the markdown generation."),
                JSON.Output(display_name="response_json", tooltip="Response from the markdown generation API."),
                io.String.Output(display_name="markdown", tooltip="Generated markdown content."),
                io.String.Output(display_name="markdown_list", tooltip="Generated markdown content as a list.",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, prompt, temperature, max_tokens, seed, url, extra_context="", **_) -> io.NodeOutput:
        request = chat_request(
            normalize_list_to_value(temperature),
            normalize_list_to_value(max_tokens),
            normalize_list_to_value(seed),
            get_doc_generator_system(normalize_list_to_value(extra_context)),
            normalize_list_to_value(prompt),
        )

        response_data, message = send_chat(
            normalize_list_to_value(url), request, "Documentation generation", headers=HEADERS,
        )

        tell(cls, {"value": message})

        return io.NodeOutput(request, response_data, message, [message])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_MarkdownDocGenerator": LF_MarkdownDocGenerator
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_MarkdownDocGenerator": "Markdown doc. generator"
}
# endregion
