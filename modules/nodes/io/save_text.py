from comfy_api.latest import io

from . import counter_input, file_payload, new_output_file, saver_schema
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import show

TEXT_FILE_RECEIPT_SCHEMA = "lf.text_file.receipt.v1"

# region LF_SaveText
class LF_SaveText(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return saver_schema(
            "LF_SaveText", "Save text",
            io.String.Input("text", tooltip="Plain text data to save (.txt)."),
            "text",
            counter_input(),
            widget=Input.LF_TREE,
            output=io.String.Output(display_name="text", tooltip="Saved text."),
        )

    @classmethod
    def execute(cls, text, filename_prefix, add_timestamp, add_counter, **_) -> io.NodeOutput:
        text, filename_prefix, add_timestamp, add_counter = map(
            normalize_list_to_value, (text, filename_prefix, add_timestamp, add_counter))

        path, name = new_output_file(
            "text", filename_prefix=filename_prefix, add_timestamp=add_timestamp, extension="txt",
            add_counter=add_counter)
        with open(path, "w", encoding="utf-8") as txt_file:
            txt_file.write(text)

        payload = file_payload(TEXT_FILE_RECEIPT_SCHEMA, name, path.stat().st_size, "code", "TXT saved successfully!")

        return io.NodeOutput(text, ui=show(cls, payload))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SaveText": LF_SaveText,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SaveText": "Save text",
}
# endregion
