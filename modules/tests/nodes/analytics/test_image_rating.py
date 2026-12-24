"""Image rating on synthetic images and a tagger that answers by their brightness: windows, scores, limits, failures."""
import types

import numpy as np
import pytest
import torch

from modules.nodes.analytics import image_rating as node
from modules.nodes.analytics.image_rating import LF_ImageRating, image_rating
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
    assert list(inputs["optional"]) == ["tags_depth", "labels", "ui_widget"] and inputs["hidden"] == {"node_id": "UNIQUE_ID"}
    assert [kind for kind, _ in inputs["required"].values()] == ["IMAGE", "TAGGER", "FLOAT", "STRING", "STRING", "INT"]
    assert LF_ImageRating.INPUT_IS_LIST is True and LF_ImageRating.OUTPUT_NODE is True
    assert LF_ImageRating.RETURN_TYPES == ("JSON", "BOOLEAN", "BOOLEAN", "FLOAT")
    assert LF_ImageRating.RETURN_NAMES == ("report", "within", "within_list", "score_list")
    assert LF_ImageRating.OUTPUT_IS_LIST == (False, False, True, True)


def test_the_node_answers_in_order_and_charts_what_it_sent(monkeypatch):
    sent = []
    monkeypatch.setattr(node, "safe_send_sync", lambda *said: sent.append(said))
    result = LF_ImageRating().on_exec(image=[_image(0.1), _image(0.9, 128, 300), _image(0.2)], tagger=[Tagger()],
                                      limit=[0.5], ratings=["strong, severe"], tags=[""], depth=[1], labels=["a,b,c"],
                                      node_id=["7"])
    report, within, verdicts, scores = result["result"]
    assert within is False and verdicts == [True, False, True] and scores == pytest.approx([0.1, 0.9, 0.2], abs=0.01)
    assert [row["size"] for row in report["images"]] == [[256, 256], [300, 128], [256, 256]]
    (event, payload, node_id), = sent
    assert event == "imagerating" and node_id == "7" and result["ui"]["lf_output"] == [payload]
    assert list(payload["datasets"]) == ["Score", "Ratings"]
# endregion
