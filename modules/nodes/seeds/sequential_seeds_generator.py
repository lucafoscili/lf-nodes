from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, INT_MAX
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.helpers.ui import create_history_node
from ...utils.node import lf_schema, show, ui_widget

# region LF_SequentialSeedsGenerator
class LF_SequentialSeedsGenerator(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SequentialSeedsGenerator", "Generate sequential seeds", CATEGORY,
            inputs=[
                io.Int.Input("seed", default=0, max=INT_MAX,
                             tooltip="Seed value from which the other seeds will be progressively increased."),
                io.Boolean.Input("enable_history", default=True,
                                 tooltip="Enables history, saving the random seeds at execution time."),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[io.Int.Output(display_name="seed", tooltip="Sequential seed derived from the starting seed.")
                     for _ in range(20)],
        )

    @classmethod
    def execute(cls, seed, enable_history, ui_widget="", **_) -> io.NodeOutput:
        seed, enable_history = map(normalize_list_to_value, (seed, enable_history))
        seeds = [seed + offset for offset in range(20)]
        nodes: list[dict] = normalize_json_input(ui_widget).get("nodes", [])

        if enable_history:
            create_history_node(str(seed), nodes)

        return io.NodeOutput(*seeds, ui=show(cls, {"dataset": {"nodes": nodes}}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SequentialSeedsGenerator": LF_SequentialSeedsGenerator,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SequentialSeedsGenerator": "Generate sequential seeds",
}
# endregion
