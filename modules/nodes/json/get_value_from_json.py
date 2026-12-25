from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value, normalize_json_input
from ...utils.node import JSON, lf_schema, tell, ui_widget


def _parse_list_index(key):
    if isinstance(key, int):
        return key

    if isinstance(key, str):
        stripped = key.strip()
        if stripped != "":
            try:
                return int(stripped)
            except ValueError:
                return None

    return None


def _get_list_item(items, item_index):
    if not isinstance(items, list) or len(items) == 0:
        return None

    try:
        return items[item_index]
    except IndexError:
        return items[-1]


# region LF_GetValueFromJSON
class LF_GetValueFromJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_GetValueFromJSON", "Get Value from JSON", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="JSON object or list."),
                io.String.Input("key", default="",
                                tooltip="Object key to select, or an integer index when the input is a JSON list."),
                io.Int.Input("index", default=0,
                             tooltip="When the input is a list of JSON objects, selects the occurrence used for object-key lookup."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="Extracted value as a JSON object."),
                io.String.Output(display_name="string", tooltip="Extracted value as a string."),
                io.Custom(Input.NUMBER).Output(display_name="number", tooltip="Extracted value as a number."),
                io.Int.Output(display_name="int", tooltip="Extracted value as an integer."),
                io.Float.Output(display_name="float", tooltip="Extracted value as a float."),
                io.Boolean.Output(display_name="boolean", tooltip="Extracted value as a boolean."),
            ],
        )

    @classmethod
    def execute(cls, json_input, key, index, **_) -> io.NodeOutput:
        key = normalize_list_to_value(key)
        index = normalize_list_to_value(index)
        json_input = normalize_json_input(json_input)

        if isinstance(json_input, dict):
            value = json_input.get(key, None)
        elif isinstance(json_input, list):
            selected_item = _get_list_item(json_input, index)
            list_key_index = _parse_list_index(key)

            if isinstance(selected_item, dict) and key in selected_item:
                value = selected_item.get(key, None)
            elif list_key_index is not None:
                value = _get_list_item(json_input, list_key_index)
            else:
                if isinstance(selected_item, dict):
                    value = selected_item.get(key, None)
                else:
                    value = selected_item if key == "" else None
        else:
            value = None

        json_output = None
        string_output = None
        number_output = None
        int_output = None
        float_output = None
        boolean_output = None

        if value is not None:
            if isinstance(value, dict) or isinstance(value, list):
                json_output = value
            else:
                json_output = {"value": value}

            string_output = str(value)

            if isinstance(value, str):
                try:
                    numeric_value = float(value)
                    number_output = numeric_value
                    float_output = numeric_value
                    int_output = round(numeric_value) if numeric_value.is_integer() else None
                    boolean_output = numeric_value > 0
                except ValueError:
                    pass
            elif isinstance(value, (int, float)):
                number_output = value
                float_output = float(value)
                int_output = round(value) if isinstance(value, float) else value
                boolean_output = value > 0
            elif isinstance(value, bool):
                boolean_output = value
            else:
                number_output = None
                int_output = None
                float_output = None

        tell(cls, {"value": f"## Selected key\n{key}\n\n## Content:\n{string_output}"})

        return io.NodeOutput(json_output, string_output, number_output, int_output, float_output, boolean_output)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_GetValueFromJSON": LF_GetValueFromJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_GetValueFromJSON": "Get Value from JSON",
}
# endregion
