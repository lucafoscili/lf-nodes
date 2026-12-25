from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.helpers.tagging import create_wd14_onnx_tagger
from ...utils.node import lf_schema, tell, ui_widget

# region LF_LoadWD14Onnx
class LF_LoadWD14Onnx(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoadWD14Onnx", "Load WD14 model (ONNX)", CATEGORY,
            inputs=[
                io.String.Input("model_id", default="SmilingWolf/wd-vit-large-tagger-v3",
                                tooltip="HuggingFace WD14 ONNX repo ID, or a local folder containing model.onnx and selected_tags.csv: relative to ComfyUI's input folder, or an absolute path inside ComfyUI's input, output, temp, user or model folders or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py."),
                io.Float.Input("min_probability", default=0.4, min=0.0, max=1.0, step=0.01,
                               tooltip="Minimum probability for a tag to be kept (TagGUI default: 0.4)."),
                io.Int.Input("max_tags", default=30, min=1, step=1,
                             tooltip="Maximum number of tags to return (TagGUI default: 30)."),
                io.String.Input("tags_to_exclude", default="",
                                tooltip="Tags to exclude (comma-separated, supports TagGUI-style escaped commas)."),
                ui_widget(Input.LF_CODE),
                # A socket, not a widget: a widget here would take an older workflow's saved ui_widget value.
                io.String.Input("device", optional=True, default="cpu", force_input=True,
                                tooltip="Where the model runs: cpu (when unconnected), or gpu:0, gpu:1, ... for a CUDA card, about 1.5 GB of its memory while the tagger is loaded. A card runs the same weights (config.json and model.safetensors beside model.onnx) through PyTorch, with the same answers."),
            ],
            outputs=[
                io.Custom(Input.TAGGER).Output(display_name="tagger",
                                               tooltip="WD14 ONNX tagger object (session + tag metadata and defaults)."),
            ],
        )

    @classmethod
    def execute(cls, model_id=None, min_probability=0.4, max_tags=30, tags_to_exclude="", device=None,
                **_) -> io.NodeOutput:
        model_id = normalize_list_to_value(model_id or "SmilingWolf/wd-vit-large-tagger-v3")
        min_probability = float(normalize_list_to_value(min_probability))
        max_tags = int(normalize_list_to_value(max_tags))
        tags_to_exclude = normalize_list_to_value(tags_to_exclude) or ""
        device = normalize_list_to_value(device) or "cpu"

        log_lines = [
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
            tell(cls, {"value": "".join(log_lines)})
            raise

        tell(cls, {"value": "".join(log_lines)})

        return io.NodeOutput(tagger)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadWD14Onnx": LF_LoadWD14Onnx,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadWD14Onnx": "Load WD14 model (ONNX)",
}
# endregion
