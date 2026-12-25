from comfy_api.latest import io

from . import CATEGORY, history_input, tell_history
from ...utils.constants import Input
from ...utils.helpers.detection import discover_ultralytics_models
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.node import lf_schema, ui_widget

# region LF_ONNXSelector
class LF_ONNXSelector(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        choices = sorted(discover_ultralytics_models()) or ["-- no models found --"]
        return lf_schema(
            "LF_ONNXSelector", "ONNX selector", CATEGORY,
            inputs=[
                io.Combo.Input("detector", options=choices, default=choices[0],
                               tooltip="ONNX model discovered in ComfyUI/models/onnx (e.g. yolo/your_model.onnx)."),
                history_input("Track selections in the history widget."),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                io.Custom(Input.ONNX_DETECTOR).Output(display_name="detector",
                                                      tooltip="Selected ONNX detector model label."),
                io.Custom(Input.ONNX_PATH).Output(display_name="model_path",
                                                  tooltip="File path of the selected ONNX detector model."),
            ],
        )

    @classmethod
    def execute(cls, detector, enable_history=True, ui_widget="{}", **_) -> io.NodeOutput:
        detector = normalize_list_to_value(detector)
        enable_history = bool(normalize_list_to_value(enable_history))
        ui_widget = normalize_json_input(ui_widget)

        models = discover_ultralytics_models()
        if not models:
            raise ValueError(
                "No ONNX models found. Drop detector files into ComfyUI/models/onnx."
            )

        if detector not in models:
            raise ValueError(f"Unknown ONNX model '{detector}'. Refresh the selector after adding models.")

        nodes = ui_widget.get("nodes", []) if isinstance(ui_widget, dict) else []
        tell_history(cls, detector, enable_history, nodes)

        return io.NodeOutput(detector, str(models[detector]))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ONNXSelector": LF_ONNXSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ONNXSelector": "ONNX selector",
}
# endregion
