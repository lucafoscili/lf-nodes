from comfy_api.latest import io

from . import file_payload, new_output_file, saver_schema
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import show

MARKDOWN_FILE_RECEIPT_SCHEMA = "lf.markdown_file.receipt.v1"

# region LF_SaveMarkdown
class LF_SaveMarkdown(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return saver_schema(
            "LF_SaveMarkdown", "Save Markdown",
            io.String.Input("markdown_text", default="", multiline=True, tooltip="Markdown data to save."),
            "Markdown",
            widget=Input.LF_TREE,
            output=io.String.Output(display_name="string", tooltip="Saved Markdown text."),
        )

    @classmethod
    def execute(cls, markdown_text, filename_prefix, add_timestamp, **_) -> io.NodeOutput:
        markdown_text, filename_prefix, add_timestamp = map(
            normalize_list_to_value, (markdown_text, filename_prefix, add_timestamp))

        path, name = new_output_file(
            "Markdown", filename_prefix=filename_prefix, add_timestamp=add_timestamp, extension="md")
        with open(path, "w", encoding="utf-8") as md_file:
            md_file.write(markdown_text)

        payload = file_payload(MARKDOWN_FILE_RECEIPT_SCHEMA, name, path.stat().st_size, "article",
                               "Markdown saved successfully!")

        return io.NodeOutput(markdown_text, ui=show(cls, payload))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SaveMarkdown": LF_SaveMarkdown,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SaveMarkdown": "Save Markdown",
}
# endregion
