import json

from comfy_api.latest import io

from . import file_payload, new_output_file, saver_schema
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.node import JSON, tell

JSON_FILE_RECEIPT_SCHEMA = "lf.json_file.receipt.v1"

# region LF_SaveJSON
class LF_SaveJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return saver_schema(
            "LF_SaveJSON", "Save JSON",
            JSON.Input("json_data", tooltip="JSON data to save."),
            "JSON",
            widget=Input.LF_TREE,
            output=JSON.Output(display_name="json", tooltip="Saved JSON file path."),
        )

    @classmethod
    def execute(cls, json_data, filename_prefix, add_timestamp, **_) -> io.NodeOutput:
        json_data = normalize_json_input(json_data)
        filename_prefix, add_timestamp = map(normalize_list_to_value, (filename_prefix, add_timestamp))

        path, name = new_output_file(
            "JSON", filename_prefix=filename_prefix, add_timestamp=add_timestamp, extension="json")
        with open(path, "w", encoding="utf-8") as json_file:
            json.dump(json_data, json_file, ensure_ascii=False, indent=4)

        payload = file_payload(JSON_FILE_RECEIPT_SCHEMA, name, path.stat().st_size, "code", "JSON saved successfully!")
        tell(cls, {"dataset": payload["dataset"]})

        return io.NodeOutput(json_data, ui={"lf_output": [payload]})
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SaveJSON": LF_SaveJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SaveJSON": "Save JSON",
}
# endregion
