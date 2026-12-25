import json
import torch

from comfy_api.latest import io
from dataclasses import replace

from . import CATEGORY
from ...utils.constants import (
    Input,
    OPTIONAL_VECTOR_MODE_COMBO,
    SIZE_MODE_COMBO,
    TRACE_PRESET_COMBO
)
from ...utils.helpers.conversion import (
    SVGTraceConfig,
    numpy_to_tensor,
    numpy_to_svg,
    tensor_to_numpy,
)
from ...utils.helpers.logic import (
    normalize_input_image,
    normalize_list_to_value,
    normalize_masks_for_images,
    normalize_output_image,
)
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.node import JSON, lf_schema, show, ui_widget

PRESET_CONFIGS: dict[str, SVGTraceConfig] = {
    "max_quality": SVGTraceConfig(
        num_colors=8,
        simplify_tol=0.01,
        vector_mode="fill",
        stroke_width=0.0,
        upsample_scale=6,
        mask_blur=1.0,
        mask_offset=0,
        mask_close_iters=2,
        mask_open_iters=0,
        smooth_passes=1,
        min_area_ratio=0.00002,
        pre_blur_sigma=0.15,
        bilateral_d=5,
        bilateral_sigma_color=20.0,
        bilateral_sigma_space=20.0,
        collinear_angle_tol=3.0,
        engine="vtracer",
        vtracer_mode="spline",
        vtracer_hierarchical="stacked",
        vtracer_filter_speckle=3,
        vtracer_color_precision=6,
        vtracer_layer_difference=10,
        vtracer_corner_threshold=80,
        vtracer_length_threshold=3.5,
        vtracer_max_iterations=12,
        vtracer_splice_threshold=50,
        vtracer_path_precision=3,
    ),
    "high_quality": SVGTraceConfig(
        num_colors=6,
        simplify_tol=0.014,
        vector_mode="fill",
        stroke_width=0.0,
        upsample_scale=5,
        mask_blur=0.9,
        mask_offset=0,
        mask_close_iters=2,
        mask_open_iters=0,
        smooth_passes=1,
        min_area_ratio=0.00002,
        pre_blur_sigma=0.18,
        bilateral_d=6,
        bilateral_sigma_color=30.0,
        bilateral_sigma_space=30.0,
        collinear_angle_tol=4.0,
        engine="vtracer",
        vtracer_mode="spline",
        vtracer_hierarchical="stacked",
        vtracer_filter_speckle=4,
        vtracer_color_precision=6,
        vtracer_layer_difference=12,
        vtracer_corner_threshold=85,
        vtracer_length_threshold=4.0,
        vtracer_max_iterations=12,
        vtracer_splice_threshold=55,
        vtracer_path_precision=3,
    ),
    "balanced": SVGTraceConfig(
        num_colors=5,
        simplify_tol=0.012,
        vector_mode="fill",
        stroke_width=0.0,
        upsample_scale=3,
        mask_blur=0.9,
        mask_offset=0,
        mask_close_iters=1,
        mask_open_iters=0,
        smooth_passes=1,
        min_area_ratio=0.00002,
        pre_blur_sigma=0.15,
        bilateral_d=5,
        bilateral_sigma_color=28.0,
        bilateral_sigma_space=28.0,
        collinear_angle_tol=4.0,
        engine="vtracer",
        vtracer_mode="spline",
        vtracer_hierarchical="stacked",
        vtracer_filter_speckle=5,
        vtracer_color_precision=6,
        vtracer_layer_difference=10,
        vtracer_corner_threshold=85,
        vtracer_length_threshold=4.0,
        vtracer_max_iterations=10,
        vtracer_splice_threshold=55,
        vtracer_path_precision=3,
    ),
    "max_speed": SVGTraceConfig(
        num_colors=4,
        simplify_tol=0.02,
        vector_mode="fill",
        stroke_width=0.0,
        upsample_scale=2,
        mask_blur=0.6,
        mask_offset=0,
        mask_close_iters=1,
        mask_open_iters=0,
        smooth_passes=1,
        min_area_ratio=0.00002,
        pre_blur_sigma=0.1,
        bilateral_d=0,
        bilateral_sigma_color=0.0,
        bilateral_sigma_space=0.0,
        collinear_angle_tol=5.0,
        engine="contour",
        vtracer_mode="spline",
        vtracer_hierarchical="stacked",
        vtracer_filter_speckle=3,
        vtracer_color_precision=6,
        vtracer_layer_difference=8,
        vtracer_corner_threshold=80,
        vtracer_length_threshold=3.5,
        vtracer_max_iterations=8,
        vtracer_splice_threshold=45,
        vtracer_path_precision=3,
    ),
    "custom": SVGTraceConfig(),
}


# region LF_ImageToSVG
class LF_ImageToSVG(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ImageToSVG", "Image to SVG", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Input image tensor to vectorize"),
                io.Combo.Input("preset", options=TRACE_PRESET_COMBO, default="max_quality",
                               tooltip="Choose a quality/speed profile. Max quality favours fidelity, max speed favours performance."),
                io.Mask.Input("mask", optional=True,
                              tooltip="Optional transparency mask (white/1 keeps pixels, black/0 becomes transparent). Broadcasts to all images if a single mask is provided."),
                JSON.Input("advanced_config", optional=True, extra_dict={"default": {}},
                           tooltip="Optional overrides for preset values (keys map to SVGTraceConfig fields)."),
                io.Combo.Input("render_mode", options=OPTIONAL_VECTOR_MODE_COMBO, default="preset", optional=True,
                               tooltip="Override preset stroke/fill behaviour."),
                io.String.Input("fill_color", default="", optional=True,
                                tooltip="Override fill colour (hex or CSS). Leave blank to use preset colours."),
                io.String.Input("stroke_color", default="", optional=True,
                                tooltip="Override stroke colour (hex or CSS). Leave blank to use preset colours."),
                io.String.Input("background_color", default="", optional=True,
                                tooltip="Background colour for the SVG canvas. Leave blank for transparent."),
                io.Float.Input("stroke_width", default=0.0, min=0.0, max=10.0, step=0.1, optional=True,
                               tooltip="Stroke width when stroke rendering is enabled. Leave at 0 to keep preset."),
                io.Combo.Input("size_mode", options=SIZE_MODE_COMBO, default="preset", optional=True,
                               tooltip="Responsive outputs use width/height 100%%, fixed uses pixel dimensions."),
                io.String.Input("viewbox", default="", optional=True,
                                tooltip="Optional viewBox override in the format: 'minX minY width height' (e.g. '0 0 24 24'). Leave blank to keep the original image dimensions."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.String.Output(display_name="svg", tooltip="Generated SVG string."),
                io.String.Output(display_name="svg_list", tooltip="List of generated SVG strings.", is_output_list=True),
                io.Image.Output(display_name="image", tooltip="Original image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of original image tensors.", is_output_list=True),
                io.String.Output(display_name="palette", tooltip="Palette used for the SVG."),
                io.String.Output(display_name="palette_list", tooltip="List of palettes used for the SVG.",
                                 is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, preset, mask=None, advanced_config=None, render_mode=None, fill_color=None,
                stroke_color=None, background_color=None, stroke_width=None, size_mode=None, viewbox=None,
                **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        preset = (normalize_list_to_value(preset) or "max_quality").lower()
        advanced_cfg = normalize_list_to_value(advanced_config) or {}

        if isinstance(advanced_cfg, str):
            try:
                parsed = json.loads(advanced_cfg)
                advanced_cfg = parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                advanced_cfg = {}
        elif not isinstance(advanced_cfg, dict):
            advanced_cfg = {}

        base_config = PRESET_CONFIGS.get(preset, PRESET_CONFIGS["max_quality"])
        config = replace(base_config)

        for key, value in advanced_cfg.items():
            if value is None or not hasattr(config, key):
                continue
            setattr(config, key, value)

        render_mode = normalize_list_to_value(render_mode)
        if isinstance(render_mode, str) and render_mode and render_mode.lower() != "preset":
            config.vector_mode = render_mode.lower()

        fill_color = normalize_list_to_value(fill_color)
        if isinstance(fill_color, str):
            fill_color = fill_color.strip()
            config.fill_color_override = fill_color or config.fill_color_override

        stroke_color = normalize_list_to_value(stroke_color)
        if isinstance(stroke_color, str):
            stroke_color = stroke_color.strip()
            config.stroke_color_override = stroke_color or config.stroke_color_override

        background_color = normalize_list_to_value(background_color)
        if isinstance(background_color, str):
            background_color = background_color.strip()
            config.background_color = background_color or config.background_color

        stroke_width_override = normalize_list_to_value(stroke_width)
        if isinstance(stroke_width_override, (int, float)) and stroke_width_override > 0:
            config.stroke_width = float(stroke_width_override)

        size_mode = normalize_list_to_value(size_mode)
        if isinstance(size_mode, str) and size_mode and size_mode.lower() != "preset":
            config.size_mode = size_mode.lower()

        viewbox_override = normalize_list_to_value(viewbox)
        if isinstance(viewbox_override, str):
            viewbox_override = viewbox_override.strip()
            if viewbox_override:
                config.viewbox_override = viewbox_override

        nodes: list[dict] = []

        previews: list[torch.Tensor] = []
        svgs: list[str] = []
        palettes: list[list[str]] = []

        if image:
            if mask is not None:
                masks_per_image = normalize_masks_for_images(mask, len(image))
                if len(masks_per_image) == 1 and len(image) > 1:
                    masks_per_image = masks_per_image * len(image)
            else:
                masks_per_image = [None] * len(image)
        else:
            masks_per_image = []

        for index, img in enumerate(image):
            arr = tensor_to_numpy(img)
            mask_value = masks_per_image[index] if index < len(masks_per_image) else None
            svg_str, proc, palette = numpy_to_svg(arr, config, mask=mask_value)
            preview = numpy_to_tensor(proc)

            previews.append(preview)
            svgs.append(svg_str)
            palettes.append(palette)
            nodes.append(
                create_cached_compare_node(
                    img,
                    preview,
                    index=index,
                )
            )

        ui = show(cls, {"dataset": {"nodes": nodes}})

        image_batch, image_list = normalize_output_image(previews)

        return io.NodeOutput(svgs[0], svgs, image_batch[0], image_list, palettes[0], palettes, ui=ui)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImageToSVG": LF_ImageToSVG,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImageToSVG": "Image to SVG",
}
# endregion
