#!/usr/bin/env python3
"""Append the Animated grid's CPU specimen to the canonical Titanic workflow.

Run from any directory: python -I scripts/quality/update_titanic_animated_grid_coverage.py
Use --check to inspect reproducibility without writing. The maintainer's user
workflow is never read or written. Existing canonical nodes/links keep their IDs.

The specimen draws its cells in Core nodes alone: a two-frame atlas (a red frame
beside a blue one) and a white still, listed by Image list, which Animated grid
plays side by side, the atlas looping over the still, and saves as a WebP.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import titanic_append as titanic  # noqa: E402

START_NODE = 723
START_LINK = 1386
GROUP_ID = 35
ORDER = 483
FRAME = 32
RED, BLUE, WHITE = 0xC03030, 0x3050C0, 0xFFFFFF

CASE = {
    "id": "cpu.animated-grid",
    "title": "Animated grid plays a drawn atlas beside a still and saves the board as a WebP",
    "resourceClass": "cpu",
    "targets": [727, 728],
    "timeoutSeconds": 300,
    "execution": {"requiredNodeIds": [728], "forbiddenCachedNodeIds": [728]},
    "expect": {
        "728": {"minimumPreviewCount": 1, "minimumLivePreviewCount": 1, "previewStorageType": "output",
                "requiredNamedValues": {"schema": "lf.animated_grid.receipt.v1", "frames": 2, "columns": 2}},
    },
}


def add_specimen(workflow):
    specimen = titanic.Specimen("Animated grid", START_NODE, START_LINK, ORDER)
    node = specimen.node

    empty = [("width", "INT"), ("height", "INT"), ("batch_size", "INT"), ("color", "INT")]
    composite = [("destination", "IMAGE"), ("source", "IMAGE"), ("x", "INT"), ("y", "INT"),
                 ("resize_source", "BOOLEAN"), ("mask", "MASK")]
    image = [("IMAGE", "IMAGE", False)]
    x0, y0 = 26000, -4700
    node(723, "EmptyImage", x0, y0, empty, image,
         {"width": FRAME * 2, "height": FRAME, "batch_size": 1, "color": RED}, "Atlas ground, two red frames")
    node(724, "EmptyImage", x0, y0 + 360, empty, image,
         {"width": FRAME, "height": FRAME, "batch_size": 1, "color": BLUE}, "Blue frame")
    node(725, "ImageCompositeMasked", x0 + 400, y0, composite, image,
         {"x": FRAME, "y": 0, "resize_source": False}, "Two-frame atlas: red, then blue")
    node(726, "EmptyImage", x0, y0 + 720, empty, image,
         {"width": FRAME, "height": FRAME + 16, "batch_size": 1, "color": WHITE}, "A white still")
    node(727, "LF_ImageList", x0 + 800, y0,
         [("image_1", "IMAGE"), ("image_2", "IMAGE"), ("ui_widget", "LF_MASONRY")], (("images", "IMAGE", True),),
         {"ui_widget": {}}, "The cells")
    node(728, "LF_AnimatedGrid", x0 + 1200, y0,
         [("image", "IMAGE"), ("fps", "FLOAT"), ("pad", "COMBO"), ("length", "COMBO"), ("frame_count", "INT"),
          ("columns", "INT"), ("cell_width", "INT"), ("cell_height", "INT"), ("gap_px", "INT"),
          ("background", "STRING"), ("placement", "COMBO"), ("stand_height", "INT"), ("save_webp", "BOOLEAN"),
          ("webp_quality", "INT"), ("save_gif", "BOOLEAN"), ("save_mp4", "BOOLEAN"), ("filename_prefix", "STRING"),
          ("atlases", "STRING"), ("captions", "STRING"), ("title", "STRING"), ("ui_widget", "LF_MASONRY")],
         (("image", "IMAGE", False), ("receipt", "JSON", False), ("file_names", "STRING", True)),
         {"fps": 2, "pad": "loop", "length": "longest", "frame_count": 0, "columns": 0, "cell_width": 128,
          "cell_height": 128, "gap_px": 4, "background": "#202020", "placement": "fit", "stand_height": 256,
          "save_webp": True, "webp_quality": 90, "save_gif": False, "save_mp4": False,
          "filename_prefix": "LF_Nodes/Titanic/AnimatedGrid", "atlases": "2x1\n", "captions": "atlas\nstill",
          "title": "", "ui_widget": {}}, "Atlas beside a still, saved as a WebP · CPU")
    for source, output, target, name in (
        (723, 0, 725, "destination"), (724, 0, 725, "source"), (725, 0, 727, "image_1"), (726, 0, 727, "image_2"),
        (727, 0, 728, "image"),
    ):
        specimen.connect(workflow, source, output, target, name)
    return specimen.append(workflow, specimen.group(
        GROUP_ID, "Animated grid: an atlas beside a still, played and saved · CPU coverage",
        range(START_NODE, 729), "#3f789e"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    workflow = add_specimen(titanic.read_workflow())
    workflow_bytes = titanic.canonical_bytes(workflow)
    manifest = titanic.MANIFEST_PATH.read_text(encoding="utf-8")
    manifest = titanic.upsert_cases(titanic.set_counts(manifest, workflow, workflow_bytes), [CASE])
    titanic.check_or_write({titanic.WORKFLOW_PATH: workflow_bytes, titanic.MANIFEST_PATH: manifest.encode()},
                           options.check, "Animated grid")
    print(f"Animated grid fixture {'checked' if options.check else 'updated'}: {len(workflow['nodes'])} nodes, "
          f"{len(workflow['links'])} links")


if __name__ == "__main__":
    main()
