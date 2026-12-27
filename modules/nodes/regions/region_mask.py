import torch

from comfy_api.latest import io

from . import CATEGORY, REGION_META
from ...utils.constants import Input, MASK_SHAPE_COMBO
from ...utils.helpers.detection import build_region_mask
from ...utils.helpers.logic import (
    normalize_input_image,
    normalize_list_to_value,
    normalize_output_mask,
)
from ...utils.helpers.ui import cache_generated_preview, create_compare_node
from ...utils.node import lf_schema, show, ui_widget


def _is_region_metadata(value) -> bool:
    return isinstance(value, dict) and (
        "regions" in value or "selected_region" in value
    )


def _region_metadata_for_images(value, image_count: int) -> list:
    """Pair detector metadata with images, broadcasting only singleton inputs."""

    if isinstance(value, tuple):
        value = list(value)
    if isinstance(value, dict):
        return [value] * image_count
    if not isinstance(value, list) or not value:
        raise ValueError("region_meta must contain region metadata.")

    if len(value) == 1 and _is_region_metadata(value[0]):
        return [value[0]] * image_count
    if len(value) == image_count and all(_is_region_metadata(item) for item in value):
        return value

    raw_regions = value[0] if len(value) == 1 and isinstance(value[0], (list, tuple)) else value
    if (
        raw_regions
        and all(isinstance(item, dict) for item in raw_regions)
        and not any(_is_region_metadata(item) for item in raw_regions)
    ):
        metadata = {"regions": list(raw_regions), "selected_region": None}
        return [metadata] * image_count

    raise ValueError(
        "region_meta must be one metadata item to broadcast or one item per input image."
    )


def _select_target_region(region_meta, region_index: int):
    regions = region_meta.get("regions") or []
    selected_region = region_meta.get("selected_region")
    if region_index >= 0 and region_index < len(regions):
        return regions[region_index]
    if selected_region is not None:
        return selected_region
    if regions:
        return regions[0]
    raise ValueError("No region available to build a mask.")

# region LF_RegionMask
class LF_RegionMask(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_RegionMask", "Region Mask", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Image whose dimensions define the mask canvas."),
                REGION_META.Input("region_meta", tooltip="Region metadata dict/list produced by detection nodes."),
                io.Int.Input("region_index", optional=True, default=-1, min=-1, max=256,
                             tooltip="Index of the region to use; -1 selects the region flagged as selected."),
                io.Combo.Input("shape", options=MASK_SHAPE_COMBO, optional=True, default="rectangle",
                               tooltip="Mask shape to carve inside the bounding box."),
                io.Float.Input("padding", optional=True, default=0.05, min=0.0, max=1.0, step=0.01,
                               tooltip="Padding factor relative to region size."),
                io.Float.Input("padding_px", optional=True, default=0.0, min=0.0, max=1024.0, step=0.5,
                               tooltip="Additional padding in absolute pixels."),
                io.Float.Input("feather", optional=True, default=0.05, min=0.0, max=1.0, step=0.01,
                               tooltip="Feather amount; 0 keeps a hard edge."),
                io.Boolean.Input("invert", optional=True, default=False,
                                 tooltip="Invert the mask (highlight everything outside the region)."),
                ui_widget(Input.LF_COMPARE, tooltip="Optional compare widget preview (original vs mask)."),
            ],
            outputs=[
                io.Mask.Output(display_name="mask", tooltip="Region mask output."),
                io.Mask.Output(display_name="mask_list", tooltip="Region mask output as a list.", is_output_list=True),
                REGION_META.Output(display_name="region",
                                   tooltip="Metadata of the first region used to build the mask."),
                REGION_META.Output(display_name="region_list",
                                   tooltip="Metadata for every region used across the input batch.",
                                   is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, region_meta, region_index=-1, shape="rectangle", padding=0.0, padding_px=0.0,
                feather=0.0, invert=False, **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        if not images:
            raise ValueError("image must contain at least one image.")
        image_tensor = images[0]

        region_metadata = _region_metadata_for_images(region_meta, len(images))
        region_index = int(normalize_list_to_value(region_index))
        shape = normalize_list_to_value(shape) or "rectangle"
        # Left out, padding and feather are 0 here, though each widget's own default is 0.05.
        padding = float(normalize_list_to_value(padding))
        padding_px = float(normalize_list_to_value(padding_px))
        feather = float(normalize_list_to_value(feather))
        invert = bool(normalize_list_to_value(invert))

        nodes: list[dict] = []
        masks_4d: list[torch.Tensor] = []
        target_regions: list[dict] = []
        for index, (img, metadata) in enumerate(zip(images, region_metadata)):
            target_region = _select_target_region(metadata, region_index)

            mask_4d = build_region_mask(
                img,
                target_region,
                padding=padding,
                padding_px=padding_px,
                feather=feather,
                shape=shape,
                invert=invert,
            )
            masks_4d.append(mask_4d)

            mask_rgb = mask_4d.repeat(1, 1, 1, 3)
            source_preview = cache_generated_preview(img)
            mask_preview = cache_generated_preview(mask_rgb)
            nodes.append(
                create_compare_node(mask_preview.url, source_preview.url, index)
            )

            region_summary = dict(target_region)
            region_summary["mask_shape"] = shape
            region_summary["padding"] = padding
            region_summary["padding_px"] = padding_px
            region_summary["feather"] = feather
            region_summary["invert"] = invert
            target_regions.append(region_summary)

        mask_batch, mask_list = normalize_output_mask(masks_4d)

        if mask_batch:
            primary_mask = mask_batch[0]
        else:
            height = int(image_tensor.shape[1])
            width = int(image_tensor.shape[2])
            primary_mask = torch.zeros((1, height, width), device=image_tensor.device, dtype=torch.float32)
            mask_list = [primary_mask]

        return io.NodeOutput(primary_mask, mask_list, target_regions[0], target_regions,
                             ui=show(cls, {"dataset": {"nodes": nodes}}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_RegionMask": LF_RegionMask,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_RegionMask": "Region Mask",
}
# endregion
