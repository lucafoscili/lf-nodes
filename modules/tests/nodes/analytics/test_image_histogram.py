"""LF_ImageHistogram: how many pixels hold each of the 256 levels of a channel, and of the three channels' sum."""

import torch

from modules.nodes.analytics.image_histogram import LF_ImageHistogram
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node


def _flat(height, width, *levels):
    """An image of one colour, given by its 8-bit levels."""

    return ((torch.tensor(levels, dtype=torch.float32) + 0.5) / 255.0).clamp(max=1.0).expand(1, height, width, 3)


def _counts(dataset, column):
    """The levels that hold any pixel, with how many."""

    return {node["cells"]["intensity"]["value"]: node["cells"][column]["value"]
            for node in dataset["nodes"] if node["cells"][column]["value"]}


def test_a_flat_image_has_each_channel_in_one_level():
    image, image_list, datasets = run_node(LF_ImageHistogram, image=_flat(4, 6, 100, 150, 255))
    assert torch.equal(image, _flat(4, 6, 100, 150, 255)) and len(image_list) == 1
    assert list(datasets) == ["Image #1"]
    dataset = datasets["Image #1"]
    assert dataset["columns"] == [
        {"id": "intensity", "title": "Intensity"},
        {"id": "red", "shape": "number", "title": "Red Channel"},
        {"id": "green", "shape": "number", "title": "Green Channel"},
        {"id": "blue", "shape": "number", "title": "Blue Channel"},
        {"id": "sum", "shape": "number", "title": "Sum of Channels"},
    ]
    assert [node["id"] for node in dataset["nodes"]] == [str(level) for level in range(256)]
    # the sum runs to 765 over the same 256 levels: 505 of it is level 168
    assert [_counts(dataset, column) for column in ("red", "green", "blue", "sum")] == \
        [{100: 24}, {150: 24}, {255: 24}, {168: 24}]


def test_each_image_of_lists_and_batches_has_a_chart_which_the_page_is_sent(heard):
    batch = torch.cat([_flat(2, 2, 0, 0, 0), _flat(2, 2, 10, 20, 30)])
    image, image_list, datasets = run_node(LF_ImageHistogram, image=[batch, _flat(3, 3, 5, 5, 5)], node_id="7")
    assert [tuple(one.shape) for one in image_list] == [(1, 2, 2, 3), (1, 2, 2, 3), (1, 3, 3, 3)]
    assert tuple(image.shape) == (2, 2, 2, 3)
    assert [_counts(dataset, "red") for dataset in datasets.values()] == [{0: 4}, {10: 4}, {5: 9}]
    assert list(datasets) == ["Image #1", "Image #2", "Image #3"]
    assert heard == [("lf-imagehistogram", {"datasets": datasets, "node": "7"})]
