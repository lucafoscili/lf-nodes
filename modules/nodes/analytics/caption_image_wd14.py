import torch

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_CaptionImageWD14
class LF_CaptionImageWD14(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CaptionImageWD14", "Caption Image (WD14, TAGGER)", CATEGORY,
            inputs=[
                io.Custom(Input.TAGGER).Input("tagger", tooltip="WD14 TAGGER object (ONNX or HF/timm)."),
                io.Image.Input("image", tooltip="Image tensor to caption."),
                io.Boolean.Input("show_probabilities", optional=True, default=False,
                                 tooltip="If true, include probabilities next to tags in the console-style caption."),
                io.String.Input("prefix", optional=True, default="", tooltip="Prefix to add to each caption."),
                io.String.Input("suffix", optional=True, default="", tooltip="Suffix to add to each caption."),
                ui_widget(Input.LF_COUNT_BAR_CHART),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Caption string or list of caption strings."),
                io.String.Output(display_name="string_list", tooltip="List of caption strings.", is_output_list=True),
                JSON.Output(display_name="json", tooltip="JSON object with additional metadata."),
                JSON.Output(display_name="json_list", tooltip="List of JSON objects with additional metadata.",
                            is_output_list=True),
                JSON.Output(display_name="chart_dataset", tooltip="Chart dataset for visualization."),
                JSON.Output(display_name="chip_dataset", tooltip="Chip dataset for visualization."),
            ],
        )

    @classmethod
    def execute(cls, tagger, image, show_probabilities=False, prefix="", suffix="", **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        tagger = normalize_list_to_value(tagger)
        show_probabilities = bool(normalize_list_to_value(show_probabilities))
        prefix = normalize_list_to_value(prefix)
        suffix = normalize_list_to_value(suffix)

        if tagger is None or not hasattr(tagger, "tag"):
            raise ValueError("Provided TAGGER input is not a valid WD14 tagger.")

        string_list: list[str] = []
        pairs_list: list[list[tuple[str, float]]] = []
        chart_nodes: list[dict] = []
        chip_nodes: list[dict] = []
        chart_dataset: dict = {
            "columns": [
                {"id": "Axis_0", "title": "Tag"},
            ],
            "nodes": chart_nodes,
        }
        chip_dataset: dict = {
            "nodes": chip_nodes,
        }

        for idx, img_tensor in enumerate(images):
            if isinstance(img_tensor, torch.Tensor):
                pairs = tagger.tag(img_tensor)
            else:
                pairs = tagger.tag(img_tensor)

            tags = [tag for tag, _ in pairs]

            for tag, conf in pairs:
                conf_rounded = round(float(conf), 3)
                chart_node = {
                    "cells": {
                        "Axis_0": {"value": tag},
                        "Series_0": {"value": conf_rounded},
                    },
                    "id": tag,
                }
                chip_node = {
                    "id": tag,
                    "title": "Confidence: {:.2f}".format(conf_rounded),
                    "value": tag,
                }

                chart_nodes.append(chart_node)
                chip_nodes.append(chip_node)

            pairs_list.append(pairs)

            caption_body = ", ".join(tags)
            if show_probabilities and pairs:
                caption_body = ", ".join(
                    f"{tag} ({conf:.2f})" for tag, conf in pairs
                )

            if prefix:
                caption_body = f"{prefix}, {caption_body}" if caption_body else prefix
            if suffix:
                caption_body = f"{caption_body}, {suffix}" if caption_body else suffix

            string_list.append(caption_body)

        tell(cls, {
            "datasets": {
                "chart": chart_dataset,
                "chip": chip_dataset,
            }
        })

        string_o = string_list[0] if len(string_list) == 1 else string_list
        pairs_o = pairs_list[0] if len(pairs_list) == 1 else pairs_list

        if len(string_list) > 1:
            tag_counts: dict[str, int] = {}
            for pairs in pairs_list:
                for tag, _ in pairs:
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1

            chart_nodes = []
            chip_nodes = []
            for tag, count in tag_counts.items():
                chart_node = {
                    "cells": {
                        "Axis_0": {"value": tag},
                        "Series_0": {"value": count},
                    },
                    "id": tag,
                }
                chart_nodes.append(chart_node)

                chip_node = {
                    "id": tag,
                    "title": "Count: {}".format(count),
                    "value": tag,
                }
                chip_nodes.append(chip_node)

            chart_dataset["columns"].append(
                {
                    "id": "Series_0",
                    "shape": "number",
                    "title": "Count",
                }
            )
            chart_dataset["nodes"] = chart_nodes
            chip_dataset["nodes"] = chip_nodes

        else:
            chart_dataset["columns"].append(
                {
                    "id": "Series_0",
                    "shape": "number",
                    "title": "Confidence",
                }
            )

        return io.NodeOutput(string_o, string_list, pairs_o, pairs_list, chart_dataset, chip_dataset)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_CaptionImageWD14": LF_CaptionImageWD14,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CaptionImageWD14": "Caption Image (WD14, TAGGER)",
}
# endregion
