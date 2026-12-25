from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, INT_MAX
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value, randomize_from_history
from ...utils.helpers.ui import create_history_node
from ...utils.node import lf_schema, tell, ui_widget

# region LF_String
class LF_String(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_String", "String", CATEGORY,
            inputs=[
                io.String.Input("string", default="", tooltip="String value."),
                io.Boolean.Input("enable_history", default=True,
                                 tooltip="Enables history, saving the execution value and date of the widget."),
                io.Boolean.Input("randomize", default=False,
                                 tooltip="Randomly selects a previously used value (must be present in the history list)."),
                io.Int.Input("seed", default=42, max=INT_MAX,
                             tooltip="Seed to control the randomness when 'randomize' is active."),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="String value."),
                io.String.Output(display_name="string_list", tooltip="String value as a list.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, string, enable_history, randomize, seed, ui_widget=None, **_) -> io.NodeOutput:
        string, enable_history, randomize, seed = map(normalize_list_to_value, (string, enable_history, randomize, seed))
        history = normalize_json_input({} if ui_widget is None else ui_widget)
        nodes = history.get("nodes", [])

        if enable_history:
            create_history_node(string, nodes)

        if randomize:
            string = randomize_from_history(nodes, seed)

        tell(cls, {"dataset": {"nodes": nodes}})

        return io.NodeOutput(string, [string])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_String": LF_String,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_String": "String",
}
# endregion
