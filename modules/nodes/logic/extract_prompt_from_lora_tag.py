import re

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, LORA_TAG_REGEX
from ...utils.helpers.logic import normalize_input_list, normalize_list_to_value
from ...utils.helpers.prompt import count_words_in_comma_separated_string, cleanse_lora_tag
from ...utils.node import lf_schema, tell, ui_widget

# region LF_ExtractPromptFromLoraTag
class LF_ExtractPromptFromLoraTag(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ExtractPromptFromLoraTag", "Extract prompt from LoRA tag", CATEGORY,
            inputs=[
                io.String.Input("tag", multiline=True, tooltip="The LoRA tag to be converted."),
                io.String.Input("separator", default="SEP",
                                tooltip="String separating each keyword in a LoRA filename."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="keywords", tooltip="All extracted keywords joined in source order."),
                io.Int.Output(display_name="keywords_count", tooltip="Total number of keywords extracted."),
                io.String.Output(display_name="keywords_list",
                                 tooltip="Cleaned keyword string for each LoRA tag in source order.",
                                 is_output_list=True),
                io.Int.Output(display_name="keywords_count_list",
                              tooltip="Keyword count for each LoRA tag in source order.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, tag, separator, **_) -> io.NodeOutput:
        tag_list: list[str] = normalize_input_list(tag)
        separator = normalize_list_to_value(separator)

        clean_loras: list[str] = []
        keyword_counts: list[int] = []
        log_entries: list[str] = []

        for tag_entry in tag_list:
            tags_in_entry = re.findall(LORA_TAG_REGEX, tag_entry)

            for t in tags_in_entry:
                clean_lora = cleanse_lora_tag(t, separator)
                keywords_count = count_words_in_comma_separated_string(clean_lora)
                clean_loras.append(clean_lora)
                keyword_counts.append(keywords_count)

                log_entries.append(f"""
### LoRA Tag Entry:

- **Original Tag**: {t}
- **Cleaned LoRA Tag**: {clean_lora}
- **Number of Keywords**: {keywords_count}
- **Keywords Extracted**: {clean_lora.split(', ') if clean_lora else '*No keywords extracted*'}
                """)

        log = f"""## Breakdown

### Input Details:

- **Original Tags**: {tag_list}
- **Separator Used**: '{separator}'

{''.join(log_entries)}
        """

        tell(cls, {"value": log})

        keywords = ", ".join(clean_loras)
        keywords_count = sum(keyword_counts)

        return io.NodeOutput(keywords, keywords_count, clean_loras, keyword_counts)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ExtractPromptFromLoraTag": LF_ExtractPromptFromLoraTag,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ExtractPromptFromLoraTag": "Extract prompt from LoRA tag",
}
# endregion
