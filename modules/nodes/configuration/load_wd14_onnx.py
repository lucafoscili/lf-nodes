from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import safe_send_sync
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.helpers.tagging import create_wd14_onnx_tagger

# region LF_LoadWD14Onnx
class LF_LoadWD14Onnx:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model_id": (
                    Input.STRING,
                    {
                        "default": "SmilingWolf/wd-vit-large-tagger-v3",
                        "tooltip": "HuggingFace WD14 ONNX repo ID, or a local folder containing model.onnx and selected_tags.csv: relative to ComfyUI's input folder, or an absolute path inside ComfyUI's input, output, temp, user or model folders or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py.",
                    },
                ),
                "min_probability": (
                    Input.FLOAT,
                    {
                        "default": 0.4,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": "Minimum probability for a tag to be kept (TagGUI default: 0.4).",
                    },
                ),
                "max_tags": (
                    Input.INTEGER,
                    {
                        "default": 30,
                        "min": 1,
                        "step": 1,
                        "tooltip": "Maximum number of tags to return (TagGUI default: 30).",
                    },
                ),
                "tags_to_exclude": (
                    Input.STRING,
                    {
                        "default": "",
                        "tooltip": "Tags to exclude (comma-separated, supports TagGUI-style escaped commas).",
                    },
                ),
            },
            "optional": {
                "ui_widget": (
                    Input.LF_CODE,
                    {
                        "default": {},
                    },
                ),
                # A socket, not a widget: a widget here would take an older workflow's saved ui_widget value.
                "device": (
                    Input.STRING,
                    {
                        "default": "cpu",
                        "forceInput": True,
                        "tooltip": "Where the model runs: cpu (when unconnected), or gpu:0, gpu:1, ... for a CUDA card, about 1.5 GB of its memory while the tagger is loaded. A card runs the same weights (config.json and model.safetensors beside model.onnx) through PyTorch, with the same answers.",
                    },
                ),
            },
            "hidden": {
                "node_id": "UNIQUE_ID",
            },
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    OUTPUT_TOOLTIPS = (
        "WD14 ONNX tagger object (session + tag metadata and defaults).",
    )
    RETURN_NAMES = ("tagger",)
    RETURN_TYPES = (Input.TAGGER,)

    def on_exec(self, **kwargs: dict):
        node_id: str = kwargs.get("node_id")
        model_id: str = normalize_list_to_value(
            kwargs.get("model_id") or "SmilingWolf/wd-vit-large-tagger-v3"
        )
        min_probability = float(
            normalize_list_to_value(kwargs.get("min_probability", 0.4))
        )
        max_tags = int(normalize_list_to_value(kwargs.get("max_tags", 30)))
        tags_to_exclude = normalize_list_to_value(
            kwargs.get("tags_to_exclude", "")
        ) or ""

        device: str = normalize_list_to_value(kwargs.get("device")) or "cpu"

        log_lines: list[str] = [
            "## Load WD14 ONNX\n\n",
            f"- Model: **{model_id}** on {device}\n",
        ]

        try:
            tagger = create_wd14_onnx_tagger(
                model_id=model_id,
                min_probability=min_probability,
                max_tags=max_tags,
                tags_to_exclude=tags_to_exclude,
                device=device,
            )
            log_lines.append("- ✅ ONNX model and tags loaded.\n")
        except Exception as exc:
            log_lines.append(f"- ❌ Failed to load WD14 ONNX model: {exc}\n")
            safe_send_sync(
                "loadwd14onnx",
                {
                    "value": "".join(log_lines),
                },
                node_id,
            )
            raise

        safe_send_sync(
            "loadwd14onnx",
            {
                "value": "".join(log_lines),
            },
            node_id,
        )

        return (tagger,)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadWD14Onnx": LF_LoadWD14Onnx,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadWD14Onnx": "Load WD14 model (ONNX)",
}
# endregion
