from comfy_api.latest import io

from . import (
    CATEGORY,
    choice_input,
    filter_input,
    history_input,
    history_nodes,
    narrowed,
    picked,
    randomize_input,
    seed_input,
    tell_history,
)
from ...utils.constants import Input, SCHEDULERS
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_SchedulerSelector
class LF_SchedulerSelector(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SchedulerSelector", "Scheduler selector", CATEGORY,
            inputs=[
                choice_input("scheduler", SCHEDULERS, "Scheduler used to generate the image."),
                history_input(),
                randomize_input("Selects a scheduler randomly."),
                filter_input("When randomization is active, this field can be used to filter scheduler names. Supports wildcards (*)."),
                seed_input(),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                choice_output("combo", SCHEDULERS, tooltip="Combo list of schedulers."),
                io.String.Output(display_name="string", tooltip="Selected scheduler item as a string."),
            ],
        )

    @classmethod
    def execute(cls, scheduler, enable_history, randomize, filter, seed, ui_widget="{}", **_) -> io.NodeOutput:
        scheduler, enable_history, randomize, filter, seed = map(
            normalize_list_to_value, (scheduler, enable_history, randomize, filter, seed))
        nodes = history_nodes(ui_widget)

        if randomize:
            scheduler = picked(narrowed(SCHEDULERS, filter), seed)

        tell_history(cls, scheduler, enable_history, nodes)

        return io.NodeOutput(scheduler, scheduler)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SchedulerSelector": LF_SchedulerSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SchedulerSelector": "Scheduler selector",
}
# endregion
