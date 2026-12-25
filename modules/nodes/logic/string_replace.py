from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import lf_schema, tell, ui_widget

# region LF_StringReplace
class LF_StringReplace(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_StringReplace", "String replace", CATEGORY,
            inputs=[
                io.String.Input("input_text", default="", tooltip="The text where replacements will occur."),
                io.String.Input("target", default="", tooltip="The substring to be replaced."),
                io.String.Input("replacement", default="", tooltip="The substring to replace the target with."),
                ui_widget(Input.LF_CODE),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Final modified text after replacements."),
                io.String.Output(display_name="string_list", tooltip="List of all modified text strings (if any).",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, input_text, target, replacement, **_) -> io.NodeOutput:
        input_text, target, replacement = map(normalize_list_to_value, (input_text, target, replacement))

        if not input_text or not target:
            log = f"**Error**: Input text or target is empty. Replacement cannot proceed."
            tell(cls, {"value": log})
            return io.NodeOutput("", [])

        replacement_count = input_text.count(target)
        modified_text = input_text.replace(target, replacement)

        log = f"""## Result:

  **Original Text**: {input_text}
  **Target Substring**: {target}
  **Replacement Substring**: {replacement}
  **Resulting Text**: {modified_text}
  **Replacements Made**: {replacement_count}
        """

        tell(cls, {"value": log})

        return io.NodeOutput(modified_text, [modified_text])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_StringReplace": LF_StringReplace,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_StringReplace": "String replace",
}
# endregion
