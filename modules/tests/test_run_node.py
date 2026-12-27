"""The one door the tests run a node through."""

import torch
from comfy_api.latest import io

from modules.nodes.filters.brightness import LF_Brightness
from modules.tests.run_node import run_node


class Doubled(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Doubled", inputs=[io.Int.Input("number")], outputs=[io.Int.Output("doubled")],
                         hidden=[io.Hidden.unique_id])

    @classmethod
    def execute(cls, number, shown=True):
        said = {"seen": [cls.hidden.unique_id]}
        return io.NodeOutput(number * 2, ui=said) if shown else io.NodeOutput(number * 2)


def test_a_node_gives_its_outputs_and_what_it_shows() -> None:
    assert run_node(Doubled, node_id="7", number=4) == {"ui": {"seen": ["7"]}, "result": (8,)}
    assert run_node(Doubled, number=4, shown=False) == (8,)


def test_a_filter_runs_with_its_hidden_values() -> None:
    given = run_node(LF_Brightness, image=torch.zeros(1, 4, 6, 3), brightness_strength=0.5, gamma=1.0)
    image, images = given["result"]
    assert image.shape == (1, 4, 6, 3) and len(images) == 1
    assert list(given["ui"]) == ["lf_output"]
