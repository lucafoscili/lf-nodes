import re

from folder_paths import get_full_path
from pathlib import Path

import comfy.sd
import comfy.utils

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.api import process_model
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.helpers.ui import prepare_model_dataset
from ...utils.node import lf_schema, tell, ui_widget

_TAG = r"\<[0-9a-zA-Z\:\_\-\.\s\/\(\)\\\\]+\>"


def _lora_weights(tag_parts: list[str]) -> tuple:
    """The file a ``lora`` tag names and its model and CLIP weights, or three times None where a weight is no number."""

    name = tag_parts[1]
    try:
        model_weight = float(tag_parts[2]) if len(tag_parts) > 2 else 1.0
        clip_weight = float(tag_parts[3]) if len(tag_parts) > 3 else model_weight
    except ValueError:
        return None, None, None

    lora_name = next((file for file in get_comfy_list("loras")
                      if Path(file).name.startswith(name) or file.startswith(name)), None)

    return lora_name, model_weight, clip_weight


def _failed_chip(value) -> dict:
    return {"icon": "x",
            "description": "Failed to load this LoRA.",
            "id": value,
            "value": value}


# region LF_LoadLoraTags
class LF_LoadLoraTags(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoadLoraTags", "Load LoRA tags", CATEGORY,
            inputs=[
                io.Boolean.Input("get_civitai_info", default=True,
                                 tooltip="Attempts to retrieve more info about the models from CivitAI."),
                io.Model.Input("model", tooltip="The main model to apply the LoRA to."),
                io.Clip.Input("clip", tooltip="The CLIP model to modify."),
                io.String.Input("tags", default="",
                                tooltip="Text containing LoRA tags, e.g., <lora:example:1.0>"),
                ui_widget(Input.LF_CARDS_WITH_CHIP, ""),
            ],
            outputs=[
                io.Model.Output(display_name="model", tooltip="Model with LoRA weights applied."),
                io.Clip.Output(display_name="clip", tooltip="CLIP model with LoRA weights applied."),
            ],
        )

    @classmethod
    def execute(cls, get_civitai_info, model, clip, tags, **_) -> io.NodeOutput:
        get_civitai_info, model, clip, tags = map(
            normalize_list_to_value, (get_civitai_info, model, clip, tags))

        found_tags = re.findall(_TAG, tags)
        if not found_tags:
            tell(cls, {"apiFlags": [False]})
            return io.NodeOutput(model, clip)

        api_flags: list[bool] = []
        chips: list[dict] = []
        datasets: list[dict] = []
        hashes: list[str] = []
        lora_paths: list[str] = []
        lora_status: dict = {}

        for tag in found_tags:
            tag_parts = tag[1:-1].split(":")
            if tag_parts[0] != 'lora' or len(tag_parts) < 2:
                chips.append(_failed_chip(tag_parts))
                continue

            lora_name, model_weight, clip_weight = _lora_weights(tag_parts)
            if not lora_name:
                chips.append(_failed_chip(tag_parts[1]))
                lora_status[tag_parts[1]] = False
                continue

            if lora_name in lora_status:
                print(f"LoRA '{lora_name}' is already loaded, skipping.")
                continue

            lora = comfy.utils.load_torch_file(get_full_path("loras", lora_name), safe_load=True)
            model, clip = comfy.sd.load_lora_for_models(model, clip, lora, model_weight, clip_weight)

            lora_status[lora_name] = True

            lora_data = process_model("lora", lora_name, "loras")
            name = lora_data["model_name"]
            model_hash = lora_data["model_hash"]
            path = lora_data["model_path"]
            cover = lora_data["model_base64"]
            saved_info = lora_data["saved_info"]

            hashes.append(model_hash)
            lora_paths.append(path)

            if saved_info:
                datasets.append(saved_info)
                api_flags.append(False)
            else:
                datasets.append(prepare_model_dataset(name, model_hash, cover, path))
                api_flags.append(get_civitai_info)

        if not chips:
            chips.append({"icon": "check",
                          "description": "Each LoRA has been loaded successfully!",
                          "id": "0",
                          "value": "LoRA loaded successfully!"})

        tell(cls, {
            "datasets": datasets,
            "hashes": hashes,
            "apiFlags": api_flags,
            "paths": lora_paths,
            "chip": {"nodes": chips}
        })

        return io.NodeOutput(model, clip)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadLoraTags": LF_LoadLoraTags,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadLoraTags": "Load LoRA tags",
}
# endregion
