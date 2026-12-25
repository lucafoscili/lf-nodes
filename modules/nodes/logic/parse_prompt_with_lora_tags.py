import re

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, LORA_TAG_REGEX
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.helpers.prompt import cleanse_lora_tag
from ...utils.node import lf_schema, tell, ui_widget

# region LF_ParsePromptWithLoraTags
class LF_ParsePromptWithLoraTags(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ParsePromptWithLoraTags", "Parse Prompt with LoRA tags", CATEGORY,
            inputs=[
                io.String.Input("text", multiline=True,
                                tooltip="The input text containing LoRa tags. These tags will be processed and replaced with extracted keywords."),
                io.String.Input("separator", default="SEP",
                                tooltip="Character(s) used to separate keywords within the name of a single LoRa file. Helps in extracting individual keywords."),
                io.Float.Input("weight", default=0.5,
                               tooltip="A weight value associated with LoRa tags, which may influence processing or output significance."),
                io.String.Input("weight_placeholder", default="wwWEIGHTww",
                                tooltip="A placeholder within LoRa tags that gets replaced with the actual weight value during processing."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="prompt", tooltip="Final prompt text after LoRA tag processing."),
                io.String.Output(display_name="loras", tooltip="Final LoRA tags extracted from the prompt."),
            ],
        )

    @classmethod
    def execute(cls, text, separator, weight, weight_placeholder, **_) -> io.NodeOutput:
        text, separator, weight, weight_placeholder = map(normalize_list_to_value,
                                                          (text, separator, weight, weight_placeholder))

        loras = re.findall(LORA_TAG_REGEX, text)

        lora_keyword_map = {}
        for lora in loras:
            lora_keyword_map[lora] = cleanse_lora_tag(lora, separator)

        for lora_tag, keywords in lora_keyword_map.items():
            text = text.replace(lora_tag, keywords)

        loras_weighted = [lora.replace(weight_placeholder, str(weight)) for lora in loras]
        loras_string = "".join(loras_weighted)

        log_entries = [f"## Breakdown\n"]
        log_entries.append(f"**Original Text**: {text}")
        log_entries.append(f"**Separator Used**: '{separator}'")
        log_entries.append(f"**Weight Placeholder**: '{weight_placeholder}', Weight Value: {weight}")

        log_entries.append("\n### Extracted LoRA Tags:\n")
        for lora_tag in loras:
            log_entries.append(f"- **LoRA Tag**: {lora_tag}")

        log_entries.append("\n### Keyword Mapping:\n")
        for lora_tag, keywords in lora_keyword_map.items():
            log_entries.append(f"- **Original Tag**: {lora_tag}")
            log_entries.append(f"  - **Cleansed Keywords**: {keywords}")

        log_entries.append("\n### Final Prompt Substitution:\n")
        log_entries.append(f"**Modified Text**: {text}")

        log = "\n".join(log_entries)

        tell(cls, {"value": log})

        return io.NodeOutput(text, loras_string)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ParsePromptWithLoraTags": LF_ParsePromptWithLoraTags,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ParsePromptWithLoraTags": "Parse Prompt with LoRA tags",
}
# endregion
