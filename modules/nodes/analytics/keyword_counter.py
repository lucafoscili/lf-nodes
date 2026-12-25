from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_KeywordCounter
class LF_KeywordCounter(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_KeywordCounter", "Keyword counter", CATEGORY,
            inputs=[
                io.String.Input("prompt", tooltip="Prompt containing keywords to count."),
                io.String.Input("separator", default=", ",
                                tooltip="Character(s) used to separate keywords in the prompt."),
                ui_widget(Input.LF_COUNT_BAR_CHART),
            ],
            outputs=[
                JSON.Output(display_name="chart_dataset", tooltip="Chart dataset for visualization."),
                JSON.Output(display_name="chip_dataset", tooltip="Chip dataset for visualization."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, prompt, separator, **_) -> io.NodeOutput:
        prompt = normalize_list_to_value(prompt)
        separator = normalize_list_to_value(separator)

        keywords: list[str] = prompt.split(separator)
        keyword_count: dict = {}

        for keyword in keywords:
            keyword = keyword.strip().lower()
            if keyword:
                keyword_count[keyword] = keyword_count.get(keyword, 0) + 1

        chart_nodes: list[dict] = []
        chart_dataset: dict = {
            "columns": [
                {"id": "Axis_0", "title": "Keyword"},
                {"id": "Series_0", "shape": "number", "title": "Count"},
            ],
            "nodes": chart_nodes
        }

        for idx, (keyword, count) in enumerate(keyword_count.items()):
            node = {
                "cells": {
                    "Axis_0": {"value": keyword},
                    "Series_0": {"value": count},
                },
                "id": str(idx)
            }
            chart_nodes.append(node)

        chip_nodes: list[dict] = []
        chip_dataset: dict = {
            "nodes": chip_nodes
        }

        for keyword in keyword_count:
            node = {
                "id": keyword,
                "value": keyword
            }
            chip_nodes.append(node)

        tell(cls, {
            "datasets": {
                "chart": chart_dataset,
                "chip": chip_dataset,
            }
        })

        return io.NodeOutput(chart_dataset, chip_dataset)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_KeywordCounter": LF_KeywordCounter,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_KeywordCounter": "Keyword counter",
}
# endregion
