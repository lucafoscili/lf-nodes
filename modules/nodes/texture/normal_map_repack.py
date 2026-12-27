"""Normal map check and repack: validate a tangent normal map, renormalise it, convert its green convention."""
from comfy_api.latest import io

from . import texture_output, texture_schema
from ...utils.helpers.torch.texture_maps import (
    NORMAL_DISC_SLACK, NORMAL_GREEN, NORMAL_LAYOUTS, NORMAL_UNIT_TOLERANCE, NORMAL_VANISHING_LENGTH, NORMAL_Z_MODES,
    normal_map_repack,
)
from ...utils.texture_nodes import PREVIEW_LIMIT, compare_entry, mask_preview, optional_masks, scalar, texture_images

SCHEMA = "lf.normal-map-repack.v1"


class LF_NormalMapRepack(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return texture_schema(
            "LF_NormalMapRepack", "Normal map check and repack",
            "Check that an image is a tangent normal map in the stated layout, renormalise it, flip green "
            "between OpenGL and DirectX, rebuild Z, and report what was found. Raises past the invalid limit.",
            io.Image.Input("image", tooltip="Tangent-space normal map(s), stored values (not colour-managed)."),
            io.Combo.Input("layout", options=list(NORMAL_LAYOUTS), default="xyz_rgb",
                           tooltip="xyz_rgb: X red, Y green, Z blue. xy_ag: X alpha, Y green, no Z (swizzled two-channel maps)."),
            io.Combo.Input("green_in", options=list(NORMAL_GREEN), default="opengl",
                           tooltip="The map's green convention: opengl (Y up the image) or directx (Y down)."),
            io.Combo.Input("green_out", options=list(NORMAL_GREEN), default="opengl",
                           tooltip="The convention to write; green is flipped when it differs from green_in."),
            io.Combo.Input("z_mode", options=list(NORMAL_Z_MODES), default="rebuild_z",
                           tooltip="rebuild_z: keep X,Y and rebuild Z on the forward hemisphere. normalize_xyz: scale the stored vector to unit length, keeping Z's sign."),
            io.Float.Input("max_invalid_share", default=0.01, min=0.0, max=1.0, step=0.005,
                           tooltip="Largest share of checked pixels that may be invalid; above it the node raises."),
            io.Mask.Input("mask", optional=True,
                          tooltip="Pixels to validate (above 0.5), such as UV coverage. Defaults to all; every pixel is repacked."),
            image_tooltip="Repacked normal map batch: unit vectors as RGB in green_out's convention (alpha kept for xyz_rgb).",
            receipt_tooltip="lf.normal-map-repack.v1: shares of invalid, out-of-disc, facing-away, vanishing and renormalised pixels.",
            list_tooltip="The same normal maps as an authoritative list.",
        )

    @classmethod
    def execute(cls, image, layout, green_in, green_out, z_mode, max_invalid_share, mask=None, **_) -> io.NodeOutput:
        images = texture_images(image, "image")
        count = len(images)
        masks = optional_masks(mask, count, "mask")
        settings = {name: scalar(value, name) for name, value in (
            ("layout", layout), ("green_in", green_in), ("green_out", green_out), ("z_mode", z_mode))}
        max_invalid_share = float(scalar(max_invalid_share, "max_invalid_share"))
        if not 0 <= max_invalid_share <= 1:
            raise ValueError("max_invalid_share must lie in 0..1.")
        results, rows, nodes = [], [], []
        for index, item in enumerate(images):
            repacked, row = normal_map_repack(item, masks[index], max_invalid_share=max_invalid_share, **settings)
            results.append(repacked)
            rows.append({"index": index, **row})
            if index < PREVIEW_LIMIT:
                title = (f"Image {index + 1} | invalid {row['invalid_share']:.2%} | renormalised "
                         f"{row['renormalized_share']:.2%} | mean length {row['stored_length']['mean']:.3f}"
                         f" | green {row['green_in']} -> {row['green_out']}")
                before = item if settings["layout"] == "xyz_rgb" else item[..., [3, 1, 2]]
                nodes.append(compare_entry(before, repacked, index, title,
                                           debug=mask_preview(masks[index]) if masks[index] is not None else None))
        receipt = {"schema": SCHEMA, "decode": "value * 2 - 1", "mask_membership": "value > 0.5",
                   "disc_slack": NORMAL_DISC_SLACK, "vanishing_length": NORMAL_VANISHING_LENGTH,
                   "unit_tolerance": NORMAL_UNIT_TOLERANCE, **settings, "max_invalid_share": max_invalid_share,
                   "image_count": count, "images": rows}
        return texture_output(cls, results, receipt, nodes)


NODE_CLASS_MAPPINGS = {"LF_NormalMapRepack": LF_NormalMapRepack}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_NormalMapRepack": "Normal map check and repack"}
