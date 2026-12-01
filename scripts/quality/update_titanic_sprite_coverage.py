#!/usr/bin/env python3
"""Append the sprite nodes' CPU specimen to the canonical Titanic workflow.

Run from any directory: python -I scripts/quality/update_titanic_sprite_coverage.py
Use --check to inspect reproducibility without writing. The maintainer's user
workflow is never read or written. Existing canonical nodes/links keep their IDs.

The specimen draws a plain-background loop in Core nodes alone: four frames of a
key-green ground with a red figure laid on it, and the figure's matte beside it,
as a background remover leaves a cutout. Clean loop cutout clears the ground,
PixelOE pixelize makes the cleaned figure a sprite, and Palette map maps the
sprite onto a two-colour strip. No model is loaded.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import titanic_append as titanic  # noqa: E402

START_NODE = 708
START_LINK = 1373
GROUP_ID = 33
ORDER = 468
FRAME, FRAMES = 128, 4
FIGURE_WIDTH, FIGURE_HEIGHT, FIGURE_X, FIGURE_Y = 48, 80, 40, 32
GROUND, FIGURE, DARK = 0x00B140, 0xC03030, 0x202020

CASE = {
    "id": "cpu.sprite-loop",
    "title": "Clean loop cutout, PixelOE pixelize and Palette map on a drawn key-ground loop",
    "resourceClass": "cpu",
    "targets": [715, 716, 720],
    "timeoutSeconds": 300,
    "execution": {"requiredNodeIds": [715, 716, 720], "forbiddenCachedNodeIds": [715, 716, 720]},
    "expect": {
        "715": {"minimumPreviewCount": 1, "minimumLivePreviewCount": 1, "previewStorageType": "input",
                "requiredNamedValues": {"schema": "lf.clean_loop_cutout.receipt.v1", "frameCount": FRAMES}},
        "716": {"minimumPreviewCount": 1, "minimumLivePreviewCount": 1, "previewStorageType": "input",
                "requiredNamedValues": {"schema": "lf.pixeloe_pixelize.receipt.v1", "targetHeight": 20}},
        "720": {"minimumPreviewCount": 1, "minimumLivePreviewCount": 1, "previewStorageType": "input",
                "requiredNamedValues": {"schema": "lf.palette_map.receipt.v1", "paletteColours": 2}},
    },
}

IMAGES = (("image", "IMAGE", False), ("image_list", "IMAGE", True))


def add_specimen(workflow):
    specimen = titanic.Specimen("Sprite", START_NODE, START_LINK, ORDER)
    node = specimen.node

    empty = [("width", "INT"), ("height", "INT"), ("batch_size", "INT"), ("color", "INT")]
    composite = [("destination", "IMAGE"), ("source", "IMAGE"), ("x", "INT"), ("y", "INT"),
                 ("resize_source", "BOOLEAN"), ("mask", "MASK")]
    solid = [("value", "FLOAT"), ("width", "INT"), ("height", "INT")]
    image, mask = [("IMAGE", "IMAGE", False)], [("MASK", "MASK", False)]
    x0, y0 = 23000, -4700
    node(708, "EmptyImage", x0, y0, empty, image,
         {"width": FRAME, "height": FRAME, "batch_size": FRAMES, "color": GROUND}, "Key-green ground, four frames")
    node(709, "EmptyImage", x0, y0 + 360, empty, image,
         {"width": FIGURE_WIDTH, "height": FIGURE_HEIGHT, "batch_size": 1, "color": FIGURE}, "Red figure")
    node(710, "ImageCompositeMasked", x0 + 400, y0, composite, image,
         {"x": FIGURE_X, "y": FIGURE_Y, "resize_source": False}, "The figure on the ground")
    node(711, "SolidMask", x0, y0 + 720, solid, mask, {"value": 1, "width": FRAME, "height": FRAME})
    node(712, "SolidMask", x0, y0 + 1080, solid, mask, {"value": 0, "width": FIGURE_WIDTH, "height": FIGURE_HEIGHT})
    node(713, "MaskComposite", x0 + 400, y0 + 720,
         [("destination", "MASK"), ("source", "MASK"), ("x", "INT"), ("y", "INT"), ("operation", "COMBO")], mask,
         {"x": FIGURE_X, "y": FIGURE_Y, "operation": "multiply"}, "The figure's matte, inverted as Core joins it")
    node(714, "JoinImageWithAlpha", x0 + 800, y0, [("image", "IMAGE"), ("alpha", "MASK")], image, {},
         "The cutout: the shot's colour with its matte")
    node(715, "LF_CleanLoopCutout", x0 + 1200, y0,
         [("image", "IMAGE"), ("tolerance", "INT"), ("light_levels", "INT"), ("temporal_radius", "INT"),
          ("island_hold", "FLOAT"), ("loop", "BOOLEAN"), ("background_color", "STRING"),
          ("ui_widget", "LF_MASONRY")],
         (("image", "IMAGE", False), ("receipt", "JSON", False), ("image_list", "IMAGE", True)),
         {"tolerance": 8, "light_levels": 48, "temporal_radius": 2, "island_hold": 0.5, "loop": True,
          "background_color": "", "ui_widget": {}}, "Ground cleared as a loop · CPU")
    node(716, "LF_PixelOE", x0 + 1600, y0,
         [("image", "IMAGE"), ("target_height", "INT"), ("pixel_size", "INT"), ("thickness", "INT"),
          ("mode", "COMBO"), ("color_match", "BOOLEAN"), ("alpha_source", "COMBO"), ("flood_threshold", "INT"),
          ("alpha_cut", "FLOAT"), ("fit", "COMBO"), ("matte", "STRING"), ("mask", "MASK"),
          ("ui_widget", "LF_MASONRY")],
         IMAGES + (("receipt", "JSON", False), ("figure", "IMAGE", False), ("figure_list", "IMAGE", True)),
         {"target_height": 20, "pixel_size": 4, "thickness": 2, "mode": "contrast", "color_match": True,
          "alpha_source": "image", "flood_threshold": 60, "alpha_cut": 0.5, "fit": "shared", "matte": "#000000",
          "ui_widget": {}}, "Sprites 20 pixels tall · CPU")
    node(717, "EmptyImage", x0 + 1200, y0 + 720, empty, image,
         {"width": 2, "height": 1, "batch_size": 1, "color": DARK}, "Palette strip, dark swatch")
    node(718, "EmptyImage", x0 + 1200, y0 + 1080, empty, image,
         {"width": 1, "height": 1, "batch_size": 1, "color": FIGURE}, "Red swatch")
    node(719, "ImageCompositeMasked", x0 + 1600, y0 + 720, composite, image,
         {"x": 1, "y": 0, "resize_source": False}, "Two-colour palette")
    node(720, "LF_PaletteMap", x0 + 2000, y0,
         [("image", "IMAGE"), ("palette", "IMAGE"), ("lightness_weight", "FLOAT"), ("ui_widget", "LF_MASONRY")],
         IMAGES + (("receipt", "JSON", False),), {"lightness_weight": 1, "ui_widget": {}},
         "Sprites on the two-colour palette · CPU")
    for source, output, target, name in (
        (708, 0, 710, "destination"), (709, 0, 710, "source"), (711, 0, 713, "destination"),
        (712, 0, 713, "source"), (710, 0, 714, "image"), (713, 0, 714, "alpha"), (714, 0, 715, "image"),
        (715, 0, 716, "image"), (717, 0, 719, "destination"), (718, 0, 719, "source"), (716, 0, 720, "image"),
        (719, 0, 720, "palette"),
    ):
        specimen.connect(workflow, source, output, target, name)
    return specimen.append(workflow, specimen.group(
        GROUP_ID, "Sprite loop: cutout cleaned, pixelized and palette-mapped · CPU coverage",
        range(START_NODE, 721), "#3f789e"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    workflow = add_specimen(titanic.read_workflow())
    workflow_bytes = titanic.canonical_bytes(workflow)
    manifest = titanic.MANIFEST_PATH.read_text(encoding="utf-8")
    manifest = titanic.upsert_cases(titanic.set_counts(manifest, workflow, workflow_bytes), [CASE])
    titanic.check_or_write({titanic.WORKFLOW_PATH: workflow_bytes, titanic.MANIFEST_PATH: manifest.encode()},
                           options.check, "Sprite")
    print(f"Sprite fixture {'checked' if options.check else 'updated'}: {len(workflow['nodes'])} nodes, "
          f"{len(workflow['links'])} links")


if __name__ == "__main__":
    main()
