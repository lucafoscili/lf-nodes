import random
import re

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, INT_MAX
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region _fill_template
def _fill_template(template: str, replacements: dict, use_regex: bool, unmatched_keys: list[str]) -> str:
    """``template`` with its placeholders filled from ``replacements``, each key they lack noted in ``unmatched_keys``."""

    filled_template = template
    if use_regex:
        pattern = r"\{([^}]+)\}"
        def replace_match(match):
            key = match.group(1)
            if key in replacements:
                return str(replacements[key])
            unmatched_keys.append(key)
            return match.group(0)
        filled_template = re.sub(pattern, replace_match, template)
    else:
        try:
            filled_template = template.format(**replacements)
        except KeyError as e:
            unmatched_keys.append(str(e).strip("'"))
    return filled_template
# endregion

# region LF_StringTemplate
class LF_StringTemplate(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_StringTemplate", "String template", CATEGORY,
            inputs=[
                io.String.Input("template", default="", multiline=True,
                                tooltip="The string template with placeholders matching the keys of the input dictionaries (e.g.: {name}, {style}, etc.)."),
                JSON.Input("replacements", extra_dict={"default": [{}]},
                           tooltip="A list of dictionaries for placeholders. Each dictionary is used for a separate result."),
                io.Int.Input("seed", optional=True, default=42, max=INT_MAX,
                             tooltip="Seed to control the randomness of the shuffling."),
                io.Boolean.Input("randomize", optional=True, default=False,
                                 tooltip="If true, randomly pick one dictionary from the replacements list."),
                io.Boolean.Input("use_regex_placeholders", optional=True, default=False,
                                 tooltip="Enable regex placeholders like {\\w+} for advanced templates."),
                ui_widget(Input.LF_CODE),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Final filled template string."),
                io.String.Output(display_name="string_list", tooltip="List of all filled template strings (if any).",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, template, replacements, seed=42, randomize=False, use_regex_placeholders=False,
                **_) -> io.NodeOutput:
        replacements_list: list[dict] | dict = normalize_json_input(replacements)
        template, randomize, seed, use_regex = map(normalize_list_to_value,
                                                   (template, randomize, seed, use_regex_placeholders))

        if not isinstance(replacements_list, list) or not all(isinstance(d, dict) for d in replacements_list):
            tell(cls, {"value": "**Error**: Replacements must be a list of dictionaries."})
            return io.NodeOutput("", [])

        unmatched_keys: list[str] = []
        filled_templates: list[str] = []

        try:
            if randomize:
                random.seed(seed)
                selected_dict = random.choice(replacements_list)
                filled_templates = [_fill_template(template, selected_dict, use_regex, unmatched_keys)]
            else:
                for replacements in replacements_list:
                    filled_templates.append(_fill_template(template, replacements, use_regex, unmatched_keys))

        except Exception as e:
            tell(cls, {"value": f"**Error**: {str(e)}"})
            return io.NodeOutput("", [])

        log = f"""## Result:

  **Template**: {template}
  **Replacements List**: {replacements_list}
  **Randomized**: {randomize}
  **Unmatched Keys**: {", ".join(unmatched_keys) if unmatched_keys else "None"}
  **Result**: {filled_templates}
        """

        tell(cls, {"value": log})

        return io.NodeOutput(filled_templates[0], filled_templates)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_StringTemplate": LF_StringTemplate,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_StringTemplate": "String template",
}
# endregion
