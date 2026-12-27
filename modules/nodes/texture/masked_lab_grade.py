"""Masked Lab grade: give a region the colour mean and spread of a reference region."""
from comfy_api.latest import io

from . import texture_output, texture_schema
from ...utils.helpers.torch.texture_maps import lab_grade
from ...utils.texture_nodes import (
    PREVIEW_LIMIT, compare_entry, mask_preview, paired_images, paired_masks, scalar, texture_images,
)

SCHEMA = "lf.masked-lab-grade.v1"
APPLY_TO = ["mask", "image"]


class LF_MaskedLabGrade(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return texture_schema(
            "LF_MaskedLabGrade", "Masked Lab grade",
            "Shift and scale a masked region's CIE Lab mean and spread to a reference region's, the spread "
            "change bounded. Matches a patch, a decal or a texture to the colour around it.",
            io.Image.Input("image", tooltip="Image(s) to grade (sRGB)."),
            io.Mask.Input("mask", tooltip="The region to measure and grade; values weight both. One mask for all images or one per image."),
            io.Image.Input("reference_image", tooltip="Image holding the colour to match: one for all images or one per image."),
            io.Mask.Input("reference_mask", tooltip="The reference region on reference_image; values weight the measurement."),
            io.Float.Input("min_stretch", default=0.25, min=0.01, max=4.0, step=0.05,
                           tooltip="Lowest factor applied to each Lab channel's spread (reference spread / image spread, clamped)."),
            io.Float.Input("max_stretch", default=1.0, min=0.01, max=4.0, step=0.05,
                           tooltip="Highest spread factor. 1.0 may narrow the spread but never widens it, so noise is not amplified."),
            io.Float.Input("amount", default=1.0, min=0.0, max=1.0, step=0.05,
                           tooltip="Share of the grade applied: 0 keeps the image, 1 matches the reference."),
            io.Combo.Input("apply_to", options=APPLY_TO, default="mask",
                           tooltip="mask: blend the grade by the mask's values; image: grade every pixel by the masked measurement."),
            image_tooltip="Graded image batch; pixels with zero weight and alpha are unchanged.",
            receipt_tooltip="lf.masked-lab-grade.v1: Lab mean and spread of the image, reference and result regions, and the stretch.",
            list_tooltip="The same graded images as an authoritative list.",
        )

    @classmethod
    def execute(cls, image, mask, reference_image, reference_mask, min_stretch, max_stretch, amount, apply_to,
                **_) -> io.NodeOutput:
        images = texture_images(image, "image")
        count = len(images)
        masks = paired_masks(mask, count, "mask")
        references = paired_images(reference_image, count, "reference_image")
        reference_masks = paired_masks(reference_mask, count, "reference_mask")
        settings = {name: float(scalar(value, name)) for name, value in (
            ("min_stretch", min_stretch), ("max_stretch", max_stretch), ("amount", amount))}
        apply_to = scalar(apply_to, "apply_to")
        if apply_to not in APPLY_TO:
            raise ValueError(f"apply_to must be one of {APPLY_TO}, not {apply_to!r}.")
        results, rows, nodes = [], [], []
        for index in range(count):
            graded, row = lab_grade(images[index], masks[index], references[index], reference_masks[index],
                                    apply_to=apply_to, **settings)
            results.append(graded)
            rows.append({"index": index, **row})
            if index < PREVIEW_LIMIT:
                delta = [after - before for before, after in zip(row["target"]["lab_mean"], row["result"]["lab_mean"])]
                title = (f"Image {index + 1} | Lab mean {_triple(row['target']['lab_mean'])} -> "
                         f"{_triple(row['result']['lab_mean'])} (reference {_triple(row['reference']['lab_mean'])}) "
                         f"| shift {_triple(delta, signed=True)} | stretch {_triple(row['stretch'])}")
                if row["clipped_pixels"]:
                    title += f" | {row['clipped_pixels']} px clipped to sRGB"
                nodes.append(compare_entry(images[index], graded, index, title, debug=mask_preview(masks[index])))
        receipt = {"schema": SCHEMA, "color_space": "CIE Lab, D65 2-degree white, decoded sRGB; alpha unchanged",
                   "method": "per channel (lab - mean) * stretch + reference mean, blended by weight * amount",
                   "apply_to": apply_to, **settings, "image_count": count, "images": rows}
        return texture_output(cls, results, receipt, nodes)


def _triple(values, signed=False):
    return "[" + ", ".join(f"{value:+.1f}" if signed else f"{value:.1f}" for value in values) + "]"


NODE_CLASS_MAPPINGS = {"LF_MaskedLabGrade": LF_MaskedLabGrade}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_MaskedLabGrade": "Masked Lab grade"}
