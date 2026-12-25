from __future__ import annotations

from modules.nodes.primitives.something_2_number import LF_Something2Number
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node


def test_something_to_number_sums_what_comes_in_and_nothing_else(heard) -> None:
    result = run_node(LF_Something2Number, JSON={"a": 2, "b": "3.5"}, boolean=True, string="4", node_id="194")

    assert result == (10.5, 10, [2.0, 3.5, 1.0, 4.0], [2, 3, 1, 4])
    (event, payload), = heard
    assert event == "lf-something2number" and payload["node"] == "194"
    assert "**Float sum: 10.5**" in payload["value"] and "194" not in payload["value"]


def test_something_to_number_gives_zero_for_nothing(heard) -> None:
    float_sum, int_sum, float_list, int_list = run_node(LF_Something2Number, node_id="7")

    assert (float_sum, int_sum, float_list, int_list) == (0.0, 0, [], [])
    assert type(float_sum) is float and type(int_sum) is int
