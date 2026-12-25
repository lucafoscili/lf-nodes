from comfy_api.latest import io

from . import history_output, history_schema

# region LF_String
class LF_String(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return history_schema(
            "LF_String", "String",
            io.String.Input("string", default="", tooltip="String value."),
            outputs=[
                io.String.Output(display_name="string", tooltip="String value."),
                io.String.Output(display_name="string_list", tooltip="String value as a list.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, string, enable_history, randomize, seed, ui_widget=None, **_) -> io.NodeOutput:
        return history_output(cls, string, enable_history, randomize, seed, {} if ui_widget is None else ui_widget)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_String": LF_String,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_String": "String",
}
# endregion
