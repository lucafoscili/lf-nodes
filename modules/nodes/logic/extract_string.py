from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.conversion import convert_to_boolean, convert_to_float, convert_to_int, convert_to_json
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_ExtractString
class LF_ExtractString(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ExtractString", "Extract string", CATEGORY,
            inputs=[
                io.String.Input("text", default="", multiline=True,
                                tooltip="The string from which the output will be extracted."),
                io.String.Input("starting_delimiter", default="{", tooltip="The delimiter where extraction starts."),
                io.String.Input("ending_delimiter", default="}", tooltip="The delimiter where extraction ends."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="result_as_json", tooltip="Final extracted result as JSON."),
                io.String.Output(display_name="extracted_text", tooltip="Final extracted result as text."),
                io.Int.Output(display_name="result_as_int", tooltip="Final extracted result as integer."),
                io.Float.Output(display_name="result_as_float", tooltip="Final extracted result as float."),
                io.Boolean.Output(display_name="result_as_boolean", tooltip="Final extracted result as boolean."),
            ],
        )

    @classmethod
    def execute(cls, text, starting_delimiter, ending_delimiter, **_) -> io.NodeOutput:
        def extract_nested(text, start_delim, end_delim):
            start_idx = text.rfind(start_delim)
            if start_idx == -1:
                return ""
            end_idx = text.find(end_delim, start_idx + len(start_delim))
            if end_idx == -1:
                return ""
            return text[start_idx + len(start_delim):end_idx]

        text, starting_delimiter, ending_delimiter = map(normalize_list_to_value,
                                                         (text, starting_delimiter, ending_delimiter))

        extracted_text = extract_nested(text, starting_delimiter, ending_delimiter)

        result_as_json: dict = convert_to_json(extracted_text)
        result_as_int: int = convert_to_int(extracted_text)
        result_as_float: float = convert_to_float(extracted_text)
        result_as_boolean: bool = convert_to_boolean(extracted_text)

        tell(cls, {"value": extracted_text or "...No matches..."})

        return io.NodeOutput(result_as_json, extracted_text, result_as_int, result_as_float, result_as_boolean)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ExtractString": LF_ExtractString,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ExtractString": "Extract string",
}
# endregion
