import re

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import lf_schema, tell, ui_widget

# region LF_RegexReplace
class LF_RegexReplace(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_RegexReplace", "Regex replace", CATEGORY,
            inputs=[
                io.String.Input("input_text", default="", tooltip="The text where the regex replacements will occur."),
                io.String.Input("pattern", default="", tooltip="The regex pattern to match."),
                io.String.Input("replacement", default="", tooltip="The substring to replace the regex matches with."),
                io.String.Input("flags", optional=True, default="0",
                                tooltip="Regex flags to use. Comma-separated list: IGNORECASE, MULTILINE, DOTALL, etc."),
                ui_widget(Input.LF_CODE),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Final modified text after regex replacement."),
                io.String.Output(display_name="string_list", tooltip="List of all modified texts (if any).",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, input_text, pattern, replacement, flags="0", **_) -> io.NodeOutput:
        input_text, pattern, replacement, flags_raw = map(normalize_list_to_value,
                                                          (input_text, pattern, replacement, flags))

        flag_mapping = {
            "IGNORECASE": re.IGNORECASE,
            "MULTILINE": re.MULTILINE,
            "DOTALL": re.DOTALL,
            "VERBOSE": re.VERBOSE,
        }
        regex_flags = 0
        if flags_raw:
            for flag in flags_raw.split(","):
                flag = flag.strip().upper()
                if flag in flag_mapping:
                    regex_flags |= flag_mapping[flag]

        if not input_text or not pattern:
            log = f"**Error**: Input text or pattern is empty. Replacement cannot proceed."
            tell(cls, {"value": log})
            return io.NodeOutput("", [])

        replacement_count = 0
        modified_text = input_text
        try:
            modified_text, replacement_count = re.subn(pattern, replacement, input_text, flags=regex_flags)
        except re.error as e:
            log = f"""## Regex Error:

  **Invalid Pattern**: {pattern}
  **Error Message**: {str(e)}
            """
            tell(cls, {"value": log})
            return io.NodeOutput("", [])

        log = f"""## Result:

  **Original Text**: {input_text}
  **Regex Pattern**: {pattern}
  **Replacement Substring**: {replacement}
  **Regex Flags**: {flags_raw}
  **Resulting Text**: {modified_text}
  **Replacements Made**: {replacement_count}
        """

        tell(cls, {"value": log})

        return io.NodeOutput(modified_text, [modified_text])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_RegexReplace": LF_RegexReplace,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_RegexReplace": "Regex replace",
}
# endregion
