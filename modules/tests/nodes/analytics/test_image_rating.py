"""The two nodes that read a tagger, each with a stand-in for it.

Image rating, on synthetic images and a tagger that answers by their brightness: windows, scores, limits, failures.
Caption image (WD14), on a tagger that answers what the test says: what the node gives and sends.
"""
import copy
import sys
import types

import numpy as np
import pytest
import torch

from modules.nodes.analytics.caption_image_wd14 import LF_CaptionImageWD14
from modules.nodes.analytics.image_rating import LF_ImageRating, image_rating
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node
from modules.utils.helpers.tagging import wd14_onnx
from modules.utils.helpers.tagging.image_rating import rating_windows, split_names


class Tagger:
    """Says "strong" as probable as the brightest part's mean is bright, and counts what it is asked."""
    model_id = "test/tagger"

    def __init__(self, **always):
        self.sizes, self.calls, self.always = [], [], always

    def rating_names(self):
        return ["mild", "strong", "severe"]

    def probabilities(self, images):
        self.calls.append(len(images))
        found = []
        for image in images:
            self.sizes.append(image.size)
            bright = float(np.asarray(image, np.float32).mean() / 255)
            found.append({"mild": 1 - bright, "strong": bright / 2, "severe": bright / 2, "red_hat": 0.1, **self.always})
        return found


def _image(value=0.0, height=256, width=256):
    return torch.full((1, height, width, 3), value)


def _with_square(side=64, height=512, width=512):
    image = _image(0.0, height, width)
    image[:, :side, :side] = 1.0
    return image


# region windows
def test_the_whole_image_is_the_first_window_and_the_only_one_at_depth_1():
    assert rating_windows(300, 200, 1) == [(0, 0, 300, 200)]


def test_squares_of_half_the_longer_side_overlap_by_half_and_cover_the_image():
    windows = rating_windows(400, 200, 2)
    assert windows == [(0, 0, 400, 200), (0, 0, 200, 200), (100, 0, 300, 200), (200, 0, 400, 200)]


@pytest.mark.parametrize("size", [(400, 400), (401, 233), (1000, 130), (77, 640)])
@pytest.mark.parametrize("depth", [2, 3, 4])
def test_every_level_covers_every_pixel_inside_the_image(size, depth):
    width, height = size
    windows = rating_windows(width, height, depth)
    sides = {max(x1 - x0, y1 - y0) for x0, y0, x1, y1 in windows}
    for side in sides:
        seen = np.zeros((height, width), bool)
        for x0, y0, x1, y1 in windows:
            assert 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height
            if max(x1 - x0, y1 - y0) == side:
                seen[y0:y1, x0:x1] = True
        assert seen.all()


def test_a_small_image_is_not_cut_into_specks():
    assert rating_windows(100, 100, 4) == [(0, 0, 100, 100)]


@pytest.mark.parametrize("depth", [0, 5])
def test_a_depth_outside_its_range_is_refused(depth):
    with pytest.raises(ValueError, match="depth is a whole number from 1 to 4"):
        rating_windows(100, 100, depth)
# endregion


# region scores
def test_the_ratings_are_added_and_held_to_the_limit():
    report = image_rating([_image(0.2), _image(1.0)], Tagger(), limit=0.5, ratings="strong, severe", labels="dark,light")
    dark, light = report["images"]
    assert (dark["label"], dark["within"], light["label"], light["within"]) == ("dark", True, "light", False)
    assert dark["score"] == pytest.approx(0.2, abs=0.01) and light["score"] == pytest.approx(1.0)
    assert light["from"] == "strong + severe" and dark["rating"] == "mild" and light["ratings"]["strong"] == 0.5
    assert report["within"] is False and report["model"] == "test/tagger"


def test_a_score_at_the_limit_is_not_within_it():
    report = image_rating(_image(), Tagger(hat=0.5), limit=0.5, ratings="", tags="hat")
    assert report["images"][0]["score"] == 0.5 and report["within"] is False


def test_a_tag_counts_alone_and_by_either_spelling():
    report = image_rating(_image(0.0), Tagger(red_hat=0.8), limit=0.5, ratings="strong", tags="Red Hat")
    assert report["images"][0]["from"] == "red hat" and report["images"][0]["score"] == 0.8
    assert split_names("a_b, A b,, c") == ["a b", "c"]


def test_a_small_part_counts_once_the_depth_reaches_it():
    image = _with_square(128)
    whole = image_rating(image, Tagger(), limit=0.5, ratings="strong, severe", depth=1)["images"][0]
    parts = image_rating(image, Tagger(), limit=0.5, ratings="strong, severe", depth=3)["images"][0]
    assert whole["within"] and whole["score"] < 0.1 and whole["windows"] == 1
    assert not parts["within"] and parts["window"] == [0, 0, 128, 128] and parts["score"] == 1.0


def test_squares_finer_than_the_depth_count_by_their_tags_alone():
    class Specks(Tagger):
        def probabilities(self, images):
            found = super().probabilities(images)
            return [{**each, "red_hat": each["strong"] * 2 * 0.7} for each in found]

    image = _with_square(128)
    asked = dict(limit=0.5, ratings="strong, severe", tags="red hat")
    halves = image_rating(image, Specks(), depth=2, **asked)["images"][0]
    fine = image_rating(image, Specks(), depth=2, tags_depth=3, **asked)["images"][0]
    assert halves["within"] and halves["windows"] == 10
    assert not fine["within"] and fine["windows"] == 59 and fine["window"] == [0, 0, 128, 128]
    assert fine["from"] == "red hat" and fine["score"] == 0.7  # its ratings would say 1.0 there
    none = image_rating(image, Tagger(), limit=0.5, ratings="strong, severe", depth=2, tags_depth=3)["images"][0]
    assert none["windows"] == 10  # no tag to look for
    with pytest.raises(ValueError, match="tags_depth is a whole number from 0 to 4"):
        image_rating(image, Tagger(), limit=0.5, ratings="strong", tags="red hat", tags_depth=5)


class Painter(Tagger):
    """Says what the brightest pixel stands for: 1 a whole bare figure, .8 a piece of somebody dressed."""

    def probabilities(self, images):
        found = []
        for image in images:
            top = float(np.asarray(image, np.float32).max() / 255)
            fills = float((np.asarray(image, np.float32) > 99).mean()) > 0.2
            bare = 0.9 if fills else 0.0
            found.append({"mild": 1 - bare, "strong": bare / 2, "severe": bare / 2, "bare": bare, "button": 0.0,
                          "close-up": 0.8 if fills and top < 0.9 else 0.0, "portrait": 0.0, **self.always})
        return found


def test_a_part_of_a_subject_is_not_judged_as_a_whole_one():
    figure, piece = _with_square(128), _with_square(128) * 0.8
    asked = dict(limit=0.5, ratings="strong, severe", tags="button", depth=2, tags_depth=3, whole_tags="bare")
    plain = image_rating([figure, piece], Painter(), **asked)["images"]
    assert [row["within"] for row in plain] == [False, False]
    asked["part_tags"] = "close-up, portrait"
    report = image_rating([figure, piece], Painter(), **asked)
    small, part = report["images"]
    assert not small["within"] and small["from"] == "bare" and small["score"] == 0.9
    assert part["within"] and part["score"] == pytest.approx(0.18) and part["windows_read"] == part["windows"] == 59
    assert (report["whole_tags"], report["part_tags"], report["part_limit"]) == (["bare"], ["close-up", "portrait"], 0.1)
    # What a tag names is there in a piece too, and a picture that is a close view itself is read as without part_tags.
    assert not image_rating(piece, Painter(button=0.6), **asked)["within"]
    near = image_rating(piece, Painter(portrait=0.1), **asked)["images"][0]
    assert not near["within"] and near["part"] == 0.1 and near["score"] == 0.9
    # A picture in a picture has no one subject either: its squares count in full, whichever of them says so.
    mixed = dict(asked, mixed_tags="border")
    assert image_rating(piece, Painter(border=0.14), **mixed)["images"][0]["weighed"]
    row = image_rating(piece, Painter(border=0.15), **mixed)["images"][0]
    assert not row["within"] and not row["weighed"] and row["score"] == 0.9
    with pytest.raises(ValueError, match="no number"):
        image_rating(piece, Painter(portrait=float("nan")), **asked)
    with pytest.raises(ValueError, match="no number"):
        image_rating(piece, Painter(border=float("nan")), **mixed)
    with pytest.raises(ValueError, match="name one in tags or whole_tags"):
        image_rating(piece, Painter(), limit=0.5, ratings="strong", part_tags="portrait")
    with pytest.raises(ValueError, match="part_limit is over 0"):
        image_rating(piece, Painter(), part_limit=0, **asked)


def test_an_image_over_the_limit_is_read_no_further():
    tagger = Tagger()
    row = image_rating(_image(1.0), tagger, limit=0.5, ratings="strong, severe", depth=2)["images"][0]
    assert tagger.calls == [1] and row["windows_read"] == 1 and row["windows"] == 10


def test_an_image_within_the_limit_is_read_whole_and_in_every_part():
    tagger = Tagger()
    row = image_rating(_image(0.1), tagger, limit=0.5, ratings="strong, severe", depth=2)["images"][0]
    assert row["windows_read"] == row["windows"] == sum(tagger.calls) == 10
# endregion


# region failures
def test_a_name_the_tagger_does_not_know_is_refused():
    with pytest.raises(ValueError, match="the tagger knows no blue hat"):
        image_rating(_image(), Tagger(), limit=0.5, ratings="strong", tags="blue hat")


def test_no_rating_and_no_tag_is_refused():
    with pytest.raises(ValueError, match="name one rating or one tag"):
        image_rating(_image(), Tagger(), limit=0.5, ratings=" , ")


def test_a_probability_that_is_no_number_is_never_within():
    with pytest.raises(ValueError, match="no number"):
        image_rating(_image(), Tagger(strong=float("nan")), limit=0.5, ratings="strong")


def test_a_tagger_answering_for_fewer_images_is_refused():
    tagger = Tagger()
    tagger.probabilities = lambda images: []
    with pytest.raises(ValueError):
        image_rating(_image(), tagger, limit=0.5, ratings="strong")


def test_no_image_a_limit_of_nothing_and_another_tagger_are_refused():
    with pytest.raises(ValueError, match="at least one image"):
        image_rating([], Tagger(), limit=0.5, ratings="strong")
    with pytest.raises(ValueError, match="limit is over 0"):
        image_rating(_image(), Tagger(), limit=0, ratings="strong")
    with pytest.raises(ValueError, match="Load WD14 model"):
        image_rating(_image(), object(), limit=0.5, ratings="strong")
# endregion


# region the ONNX tagger
def test_the_onnx_tagger_answers_with_every_probability_of_each_image():
    asked = []

    class Session:
        def get_inputs(self):
            return [types.SimpleNamespace(name="in", shape=["batch", 8, 8, 3])]

        def get_outputs(self):
            return [types.SimpleNamespace(name="out")]

        def run(self, outputs, given):
            asked.append(given["in"].shape)
            return [np.stack([[image.mean() / 255, 0.25, 0.75] for image in given["in"]])]

    tagger = wd14_onnx.Wd14OnnxTagger("test/onnx", Session(), ["mild", "red hat", "blue hat"], [0], [1, 2], [],
                                      min_probability=0.5)
    images = [wd14_onnx.PilImage.new("RGB", (30, 20), colour) for colour in ("white", "white")]
    answers = tagger.probabilities(images)
    assert asked == [(2, 8, 8, 3)] and answers[0] == {"mild": 1.0, "red hat": 0.25, "blue hat": 0.75}
    assert tagger.rating_names() == ["mild"]
    assert tagger.tag(images[0]) == [("blue hat", 0.75)]
    row = image_rating(_image(1.0), tagger, limit=0.8, ratings="mild")["images"][0]
    assert row["score"] == 1.0 and row["within"] is False
# endregion


# region the node
def test_the_published_contract():
    inputs = LF_ImageRating.INPUT_TYPES()
    assert list(inputs["required"]) == ["image", "tagger", "limit", "ratings", "tags", "depth"]
    assert list(inputs["optional"]) == ["tags_depth", "whole_tags", "part_tags", "part_limit", "mixed_tags", "mixed_limit", "labels",
                                         "ui_widget"]
    assert inputs["hidden"] == {"unique_id": ("UNIQUE_ID",), "prompt": ("PROMPT",), "extra_pnginfo": ("EXTRA_PNGINFO",)}
    assert [kind for kind, _ in inputs["required"].values()] == ["IMAGE", "TAGGER", "FLOAT", "STRING", "STRING", "INT"]
    assert LF_ImageRating.INPUT_IS_LIST is True and LF_ImageRating.OUTPUT_NODE is True
    assert tuple(LF_ImageRating.RETURN_TYPES) == ("JSON", "BOOLEAN", "BOOLEAN", "FLOAT")
    assert tuple(LF_ImageRating.RETURN_NAMES) == ("report", "within", "within_list", "score_list")
    assert tuple(LF_ImageRating.OUTPUT_IS_LIST) == (False, False, True, True)


def test_the_node_answers_in_order_and_charts_what_it_sent(heard):
    result = run_node(LF_ImageRating, image=[_image(0.1), _image(0.9, 128, 300), _image(0.2)], tagger=[Tagger()],
                      limit=[0.5], ratings=["strong, severe"], tags=[""], depth=[1], labels=["a,b,c"],
                      node_id="7")
    report, within, verdicts, scores = result["result"]
    assert within is False and verdicts == [True, False, True] and scores == pytest.approx([0.1, 0.9, 0.2], abs=0.01)
    assert [row["size"] for row in report["images"]] == [[256, 256], [300, 128], [256, 256]]
    payload, = result["ui"]["lf_output"]
    assert heard == [("lf-imagerating", {**payload, "node": "7"})]
    assert list(payload["datasets"]) == ["Score", "Ratings"]
# endregion


# region every value
def test_the_node_gives_and_sends_every_value(heard):
    given = run_node(LF_ImageRating, image=[_image(0.0), _image(1.0)], tagger=[Tagger()], limit=[0.5],
                     ratings=["strong, severe"], tags=[""], depth=[1], labels=[""], node_id="7")

    def row(index, score, rating, ratings):
        return {"image": index, "label": str(index), "size": [256, 256], "score": score, "within": score < 0.5,
                "from": "strong + severe", "window": [0, 0, 256, 256], "rating": rating, "ratings": ratings,
                "part": 0.0, "weighed": False, "windows_read": 1, "windows": 1}

    report = {"schema": "lf.image-rating.v1", "model": "test/tagger", "limit": 0.5, "ratings": ["strong", "severe"],
              "tags": [], "depth": 1, "tags_depth": 0, "whole_tags": [], "part_tags": [], "part_limit": 0.1,
              "mixed_tags": [], "mixed_limit": 0.15, "within": False, "images": [
                  row(0, 0.0, "mild", {"mild": 1.0, "strong": 0.0, "severe": 0.0}),
                  row(1, 1.0, "strong", {"mild": 0.0, "strong": 0.5, "severe": 0.5})]}

    def chart(*series):
        ids = [f"s{index}" for index in range(len(series))]
        return {"columns": [{"id": "x", "title": "Image"}]
                + [{"id": column, "shape": "number", "title": title} for column, (title, _) in zip(ids, series)],
                "nodes": [{"id": str(row), "cells": {"x": {"value": str(row)}, **{
                    column: {"value": values[row]} for column, (_, values) in zip(ids, series)}}} for row in (0, 1)],
                "chart": {"axis": "x", "series": ids, "types": ["bar"] * len(series)}}

    payload = {"datasets": {
        "Score": chart(("Score", [0.0, 1.0]), ("Limit", [0.5, 0.5])),
        "Ratings": chart(("mild", [1.0, 0.0]), ("strong", [0.0, 0.5]), ("severe", [0.0, 0.5])),
    }}
    assert given == {"ui": {"lf_output": [payload]}, "result": (report, False, [True, False], [0.0, 1.0])}
    assert heard == [("lf-imagerating", {**payload, "node": "7"})]
# endregion


# region Caption image (WD14)
class Captioner:
    """Answers each image in turn with the tags it was given, and keeps the shapes it was asked about."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def tag(self, image):
        self.asked.append(tuple(image.shape))
        return self.answers[len(self.asked) - 1]


@pytest.fixture
def sent_as_it_was(monkeypatch):
    """Each event the page is sent, as ``(event, a copy taken then, the payload itself)``."""

    events = []
    server = types.SimpleNamespace(client_id=None, send_sync=lambda event, payload: events.append(
        (event, copy.deepcopy(payload), payload)))
    monkeypatch.setattr(sys.modules["server"].PromptServer, "instance", server)
    return events


def _chart(title, rows):
    return {"columns": [{"id": "Axis_0", "title": "Tag"}, {"id": "Series_0", "shape": "number", "title": title}],
            "nodes": [{"cells": {"Axis_0": {"value": tag}, "Series_0": {"value": value}}, "id": tag}
                      for tag, value in rows]}


def _chips(label, rows):
    return {"nodes": [{"id": tag, "title": label.format(value), "value": tag} for tag, value in rows]}


def test_one_image_is_captioned_and_charted_by_confidence(sent_as_it_was):
    tags = [("cat", 0.98765), ("red hat", 0.5)]
    tagger = Captioner(tags)
    given = run_node(LF_CaptionImageWD14, tagger=tagger, image=_image(), show_probabilities=True, prefix="a",
                     suffix="z", node_id="7")
    caption = "a, cat (0.99), red hat (0.50), z"
    chart = _chart("Confidence", [("cat", 0.988), ("red hat", 0.5)])
    chips = _chips("Confidence: {:.2f}", [("cat", 0.988), ("red hat", 0.5)])
    assert tagger.asked == [(1, 256, 256, 3)]
    assert given == (caption, [caption], tags, [tags], chart, chips)
    assert given[2] is tags
    (event, then, payload), = sent_as_it_was
    assert event == "lf-captionimagewd14" and payload["node"] == "7"
    # The event goes out before the chart has its number column; the page's copy is the outputs themselves.
    assert then["datasets"]["chart"] == {"columns": chart["columns"][:1], "nodes": chart["nodes"]}
    assert payload["datasets"]["chart"] is given[4] and payload["datasets"]["chip"] is given[5]
    assert payload == {"datasets": {"chart": chart, "chip": chips}, "node": "7"}


def test_a_batch_gives_lists_on_every_socket_and_counts_its_tags(sent_as_it_was):
    first, second, third = [("cat", 0.9), ("dog", 0.4)], [("cat", 0.8)], []
    tagger = Captioner(first, second, third)
    given = run_node(LF_CaptionImageWD14, tagger=[tagger], image=[torch.cat([_image(), _image()]), _image()],
                     show_probabilities=[False], prefix=["p"], suffix=[""], node_id="7")
    captions = ["p, cat, dog", "p, cat", "p"]
    assert given == (captions, captions, [first, second, third], [first, second, third],
                     _chart("Count", [("cat", 2), ("dog", 1)]), _chips("Count: {}", [("cat", 2), ("dog", 1)]))
    assert given[0] is given[1] and given[2] is given[3]
    (_, then, payload), = sent_as_it_was
    confidences = [("cat", 0.9), ("dog", 0.4), ("cat", 0.8)]
    assert then["datasets"]["chip"] == _chips("Confidence: {:.2f}", confidences)
    assert payload["datasets"]["chip"] is given[5] and payload["datasets"]["chart"] is given[4]


@pytest.mark.parametrize("settings, caption", [
    ({}, ""), ({"prefix": "p"}, "p"), ({"suffix": "s"}, "s"), ({"prefix": "p", "suffix": "s"}, "p, s"),
    ({"show_probabilities": True}, ""),
])
def test_an_image_without_tags_is_captioned_by_its_prefix_and_suffix(heard, settings, caption):
    given = run_node(LF_CaptionImageWD14, tagger=Captioner([]), image=_image(), **settings)
    assert given[:4] == (caption, [caption], [], [[]])


@pytest.mark.parametrize("tagger", [None, object()])
def test_a_tagger_that_cannot_tag_is_refused(tagger):
    with pytest.raises(ValueError, match="not a valid WD14 tagger"):
        run_node(LF_CaptionImageWD14, tagger=tagger, image=_image())
# endregion
