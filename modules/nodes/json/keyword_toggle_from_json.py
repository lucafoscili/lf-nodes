from comfy_api.latest import io

from . import CATEGORY
from ._documents import unwrap_object
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value, normalize_json_input
from ...utils.node import JSON, lf_schema, ui_widget

# region LF_KeywordToggleFromJSON
class LF_KeywordToggleFromJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_KeywordToggleFromJSON", "Keyword toggle from JSON", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="LF Widgets compatible JSON dataset."),
                io.String.Input("separator", default=", ", tooltip="Separator for keywords in the output prompt."),
                ui_widget(Input.LF_CHIP, "", optional=False),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="Filtered JSON object with selected keywords."),
                io.String.Output(display_name="keywords", tooltip="Concatenated keywords string."),
                io.String.Output(display_name="keywords_list", tooltip="List of selected keywords.",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, json_input, separator, ui_widget="", **_) -> io.NodeOutput:
        json_input = unwrap_object(normalize_json_input(json_input))
        separator = normalize_list_to_value(separator)
        selected_keywords = normalize_list_to_value(ui_widget).split(", ")

        filtered_json = {
            "nodes": [
                node for node in json_input["nodes"]
                if node["id"] in selected_keywords or node["value"] in selected_keywords
            ]
        }

        keyword_values = [node["value"] for node in filtered_json["nodes"]]
        keywords_output = separator.join(keyword_values)

        return io.NodeOutput(filtered_json, keywords_output, keyword_values)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_KeywordToggleFromJSON": LF_KeywordToggleFromJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_KeywordToggleFromJSON": "Keyword toggle from JSON",
}
# endregion
