"""An image's rating: how probable a tagger's own ratings and tags are, over the whole image and parts of it."""
from __future__ import annotations

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.comfy import ProgressSteps
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.helpers.tagging.image_rating import MAX_DEPTH, RATING_SCHEMA, rate_image, split_names
from ...utils.helpers.tone.boxes import parse_labels
from ...utils.helpers.ui import create_chart_dataset
from ...utils.node import JSON, lf_schema, show, ui_widget


def image_rating(images, tagger, *, limit: float, ratings: str, tags: str = "", depth: int = 1, tags_depth: int = 0,
                 labels: str = "", each=iter) -> dict:
    """Every image's rating, score and verdict, in order; ``each`` walks them (a node's progress, or as they are)."""
    images = normalize_input_image(images)
    if not images:
        raise ValueError("image must hold at least one image.")
    if not callable(getattr(tagger, "probabilities", None)):
        raise ValueError("tagger must be one that answers with every probability: Load WD14 model (ONNX).")
    if not 0 < limit <= 1:
        raise ValueError(f"limit is over 0 and at most 1, not {limit}.")
    if not 0 <= tags_depth <= MAX_DEPTH:
        raise ValueError(f"tags_depth is a whole number from 0 to {MAX_DEPTH}, not {tags_depth}.")
    ratings, tags = split_names(ratings), split_names(tags)
    names = parse_labels(labels, len(images), "images") or [str(index) for index in range(len(images))]
    found = [{"image": index, "label": names[index],
              **rate_image(image, tagger, limit=limit, ratings=ratings, tags=tags, depth=depth, tags_depth=tags_depth)}
             for index, image in each(enumerate(images))]
    return {"schema": RATING_SCHEMA, "model": tagger.model_id, "limit": limit, "ratings": ratings, "tags": tags,
            "depth": depth, "tags_depth": tags_depth, "within": all(row["within"] for row in found), "images": found}


def rating_datasets(report: dict) -> dict:
    """The widget's charts: each image's score beside the limit, then the model's own ratings of the whole image."""
    rows = report["images"]
    labels = [row["label"] for row in rows]
    charts = {"Score": create_chart_dataset(
        "Image", labels, [("Score", [row["score"] for row in rows]), ("Limit", [report["limit"]] * len(rows))], "bar")}
    names = list(rows[0]["ratings"])
    if names:
        charts["Ratings"] = create_chart_dataset(
            "Image", labels, [(name, [row["ratings"][name] for row in rows]) for name in names], "bar")
    return charts


class LF_ImageRating(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ImageRating", "Image rating", CATEGORY,
            description=("Rate images with a tagger's own ratings and tags and hold them to a limit: each image is read whole "
                         "and in overlapping squares, and its score is the highest found. An image that cannot be read raises "
                         "instead of passing."),
            inputs=[
                io.Image.Input("image", tooltip="Images to rate, in order; sizes may differ."),
                io.Custom(Input.TAGGER).Input("tagger", tooltip="The tagger that reads them, from Load WD14 model (ONNX)."),
                io.Float.Input("limit", default=0.5, min=0.01, max=1.0, step=0.01, tooltip="An image is within the limit while its score stays under this."),
                io.String.Input("ratings", default="questionable, explicit", tooltip="The model's ratings whose probabilities are added into one score, comma separated."),
                io.String.Input("tags", default="", multiline=True, tooltip="Tags that each count as a score of their own, comma separated: the highest of them and of the ratings is the image's score."),
                io.Int.Input("depth", default=2, min=1, max=MAX_DEPTH, step=1, tooltip="1 reads the whole image alone; each step more also reads overlapping squares of half the size before (2: half its longer side, 3: a quarter), so a small figure in a large image counts."),
                io.Int.Input("tags_depth", optional=True, default=0, min=0, max=MAX_DEPTH, step=1, tooltip="How finely the tags alone are read, where that is finer than depth: a rating needs a whole subject to judge, a tag less. 0 reads them as finely as the ratings."),
                io.String.Input("labels", optional=True, default="", tooltip="Optional image names, comma or line separated, one per image."),
                ui_widget(Input.LF_TAB_BAR_CHART),
            ],
            outputs=[
                JSON.Output(display_name="report", tooltip="lf.image-rating.v1: per image its score, what and where it was read from, and its verdict."),
                io.Boolean.Output(display_name="within", tooltip="Whether every image is within the limit."),
                io.Boolean.Output(display_name="within_list", tooltip="Whether each image is within the limit, in order.",
                                  is_output_list=True),
                io.Float.Output(display_name="score_list", tooltip="Each image's score, in order.", is_output_list=True),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image=None, tagger=None, limit=0.5, ratings="", tags="", depth=2, tags_depth=0, labels="",
                **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        report = image_rating(images, normalize_list_to_value(tagger), limit=float(normalize_list_to_value(limit)),
                              ratings=normalize_list_to_value(ratings) or "", tags=normalize_list_to_value(tags) or "",
                              depth=int(normalize_list_to_value(depth)),
                              tags_depth=int(normalize_list_to_value(tags_depth) or 0), labels=normalize_list_to_value(labels) or "",
                              each=ProgressSteps(len(images)).each)
        payload = {"datasets": rating_datasets(report)}
        return io.NodeOutput(report, report["within"], [row["within"] for row in report["images"]],
                             [row["score"] for row in report["images"]], ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_ImageRating": LF_ImageRating}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_ImageRating": "Image rating"}
