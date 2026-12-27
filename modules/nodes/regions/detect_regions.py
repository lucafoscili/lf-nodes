from __future__ import annotations

from pathlib import Path

from comfy_api.latest import io

from . import CATEGORY, REGION_META
from ...utils.constants import Input, SELECTION_STRATEGY_COMBO
from ...utils.helpers.comfy import allowed_path
from ...utils.helpers.detection import append_compare_entry, build_overlay, detect_regions, load_label_map, load_yolo_session, parse_class_filter, parse_class_labels, select_region
from ...utils.helpers.logic import normalize_input_image, normalize_json_input, normalize_list_to_value
from ...utils.node import lf_schema, show, ui_widget


def _detector_info(runtime_info: dict, model_label: str, model_path: Path, providers: list,
                   label_override_source: str | None) -> dict:
    """What the document says of the detector, ``runtime_info`` being what a run of it told, if there was one."""

    input_shape = runtime_info.get("input_shape")
    input_size = None
    if isinstance(input_shape, dict):
        height = input_shape.get("height")
        width = input_shape.get("width")
        if isinstance(height, int) and isinstance(width, int) and height == width:
            input_size = height

    return {
        "model_label": model_label,
        "model_path": str(model_path),
        "model_name": model_path.name,
        "providers": providers,
        "input_shape": input_shape,
        "input_size": input_size,
        "class_labels": runtime_info.get("class_labels"),
        "class_labels_source": runtime_info.get("label_source"),
        "mask_coefficient_count": runtime_info.get("mask_coefficient_count"),
        "mask_prototype_shape": runtime_info.get("mask_prototype_shape"),
        "label_override_source": label_override_source,
    }


def _region_meta(image_index: int, height: int | None, width: int | None, regions: list, selected: dict | None,
                 detector: dict, settings: dict) -> dict:
    """The region document of one image."""

    return {
        "image_index": image_index,
        "image_height": height,
        "image_width": width,
        "regions": regions,
        "selected_region": selected,
        "selected_index": selected.get("index") if selected else None,
        "detector": detector,
        "settings": dict(settings),
        "count": len(regions),
    }


# region LF_DetectRegions
class LF_DetectRegions(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_DetectRegions", "Detect Regions (YOLO)", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Image tensor or batch to analyse."),
                io.Custom(Input.ONNX_PATH).Input(
                    "model_path",
                    tooltip="Path to a YOLO ONNX model (use LF_ONNXSelector; files live under ComfyUI/models/onnx): inside ComfyUI's model, input, output, temp or user folders, or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py.",
                    extra_dict={"default": ""}),
                io.Custom(Input.ONNX_DETECTOR).Input(
                    "model_label", optional=True,
                    tooltip="Optional label reported in metadata; defaults to the filename.",
                    extra_dict={"default": ""}),
                io.Float.Input("confidence_threshold", optional=True, default=0.25, min=0.0, max=1.0, step=0.01,
                               tooltip="Discard detections below this confidence score."),
                io.Float.Input("iou_threshold", optional=True, default=0.45, min=0.0, max=1.0, step=0.01,
                               tooltip="Intersection-over-Union threshold for non-maximum suppression."),
                io.Int.Input("max_regions", optional=True, default=5, min=1, max=100,
                             tooltip="Maximum number of regions to keep per image after NMS."),
                io.String.Input("class_filter", optional=True, default="",
                                tooltip="Optional comma-separated list of class names or IDs to keep."),
                io.String.Input("class_labels", optional=True, default="",
                                tooltip="Optional class label override (comma, newline or JSON)."),
                io.String.Input("preferred_label", optional=True, default="",
                                tooltip="First region whose label matches this string will be selected."),
                io.Combo.Input("selection_strategy", options=SELECTION_STRATEGY_COMBO, optional=True,
                               default="confidence", tooltip="Fallback strategy when auto-selecting a region."),
                io.Int.Input("select_index", optional=True, default=-1, min=-1, max=256,
                             tooltip="Manually select the Nth region (after filtering). -1 chooses automatically."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                REGION_META.Output(display_name="region_meta", tooltip="Detected region metadata."),
                REGION_META.Output(display_name="region_meta_list", tooltip="List of all detected region metadata.",
                                   is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, model_path, model_label="", confidence_threshold=0.25, iou_threshold=0.45, max_regions=5,
                class_filter="", class_labels="", preferred_label="", selection_strategy="confidence",
                select_index=-1, ui_widget=None, **_) -> io.NodeOutput:
        images = normalize_input_image(image)

        model_path = normalize_list_to_value(model_path)
        if not model_path:
            raise ValueError("Provide a YOLO ONNX model path (use LF_ONNXSelector).")

        model_path = allowed_path(Path(str(model_path)).expanduser(), what="model_path")
        if not model_path.is_file():
            raise FileNotFoundError(
                f"YOLO detector model not found at '{model_path}'. Place the ONNX file under ComfyUI/models/onnx."
            )
        model_label = normalize_list_to_value(model_label) or model_path.name

        confidence_threshold = float(normalize_list_to_value(confidence_threshold))
        iou_threshold = float(normalize_list_to_value(iou_threshold))
        max_regions = int(normalize_list_to_value(max_regions))
        max_regions = max(1, min(max_regions, 512))

        raw_filter = normalize_list_to_value(class_filter) or ""
        class_whitelist = parse_class_filter(str(raw_filter))

        manual_label_override = parse_class_labels(normalize_list_to_value(class_labels) or "")
        sidecar_labels = load_label_map(model_path) if not manual_label_override else None
        label_override = manual_label_override or sidecar_labels
        label_override_source = "manual" if manual_label_override else ("sidecar" if sidecar_labels else None)

        preferred_label_clean = (normalize_list_to_value(preferred_label) or "").strip()
        preferred_label = preferred_label_clean.lower() or None

        selection_strategy = str(normalize_list_to_value(selection_strategy) or "confidence").lower()
        if selection_strategy not in ("confidence", "area"):
            selection_strategy = "confidence"

        select_index = int(normalize_list_to_value(select_index))

        # The one node here that works on what its widget holds: its rows are added to the ones it has.
        held = normalize_json_input(normalize_list_to_value(ui_widget))
        nodes: list[dict] = held.get("nodes", []) if isinstance(held, dict) else []

        session = load_yolo_session(model_path=model_path)
        providers = session.get_providers()
        settings = {
            "confidence_threshold": confidence_threshold,
            "iou_threshold": iou_threshold,
            "max_regions": max_regions,
            "class_filter": class_whitelist,
            "class_filter_raw": raw_filter or None,
            "class_labels_override": manual_label_override,
            "preferred_label": preferred_label_clean,
            "selection_strategy": selection_strategy,
            "select_index": select_index,
        }

        region_meta_list: list[dict] = []

        for index, image in enumerate(images):
            detections, runtime_info = detect_regions(
                image,
                session=session,
                confidence_threshold=confidence_threshold,
                iou_threshold=iou_threshold,
                max_detections=max_regions,
                class_whitelist=class_whitelist,
                class_labels=label_override,
            )

            enriched: list[dict] = []
            for order, detection in enumerate(detections):
                region = dict(detection)
                region_id = f"region_{index}_{order}"
                region["detector_id"] = detection.get("id")
                region["id"] = region_id
                region["image_index"] = index
                enriched.append(region)

            selected = select_region(enriched, select_index, selection_strategy, preferred_label)
            selected_copy = dict(selected) if selected else None

            for region in enriched:
                region["is_selected"] = bool(selected and region["id"] == selected["id"])

            if selected_copy is not None:
                selected_copy["is_selected"] = True

            overlay = build_overlay(image, enriched)
            append_compare_entry(image, overlay, nodes, index)

            detector = _detector_info(runtime_info or {}, model_label, model_path, providers, label_override_source)
            region_meta_list.append(_region_meta(
                index, int(image.shape[1]), int(image.shape[2]), enriched, selected_copy, detector, settings))

        if region_meta_list:
            region_meta = region_meta_list[0]
        else:
            detector = _detector_info({}, model_label, model_path, providers, label_override_source)
            region_meta = _region_meta(0, None, None, [], None, detector, settings)

        return io.NodeOutput(region_meta, region_meta_list, ui=show(cls, {"dataset": {"nodes": nodes}}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DetectRegions": LF_DetectRegions,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DetectRegions": "Detect Regions (YOLO)",
}
# endregion
