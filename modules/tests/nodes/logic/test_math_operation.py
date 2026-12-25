from __future__ import annotations

import math
import re

import pytest

from modules.nodes.logic.math_operation import LF_MathOperation
from modules.tests.run_node import run_node
from modules.utils import node as shared_node


@pytest.fixture(autouse=True)
def told(monkeypatch):
    sent = []
    monkeypatch.setattr(shared_node, "safe_send_sync", lambda _event, payload, _node_id: sent.append(payload["value"]))
    return sent


@pytest.mark.parametrize(("formula", "given", "whole", "exact"), [
    ("a * b / c + d", {"a": 3, "b": 5, "c": 2, "d": 1}, 8, 8.5),
    ("a / 2 + 64", {"a": "3072"}, 1600, 1600.0),
    ("a", {"a": [1, 2.5, True]}, 4, 4.5),
    ("a // 4 % 3", {"a": 25}, 0, 0.0),
    ("-(a ** 2)", {"a": 3}, -9, -9.0),
    (" a + 1", {"a": 1}, 2, 2.0),
    ("math.sqrt(a ** 2 + b ** 2)", {"a": 3, "b": 4}, 5, 5.0),
    ("a / math.gcd(a, b)", {"a": 1920, "b": 1080}, 16, 16.0),
    ("math.floor(a) + math.pi", {"a": 1.9}, 4, 1 + math.pi),
])
def test_a_formula_gives_its_number(formula, given, whole, exact):
    assert run_node(LF_MathOperation, operation=formula, **given) == (whole, pytest.approx(exact))


@pytest.mark.parametrize(("formula", "given", "reason"), [
    ("a * b / c + d", {"a": 3, "b": 5, "c": 2}, "it uses d, and nothing comes in there"),
    ("a / b", {"a": 1, "b": 0}, "division by zero"),
    ("a +", {"a": 1}, "invalid syntax"),
    ("", {}, "invalid syntax"),
    ("a ^ 2", {"a": 3}, "and not a ^ 2"),
    ("a * width", {"a": 3}, "and not width"),
    ("max(a, b)", {"a": 3, "b": 4}, "and not max(a, b)"),
    ("math.sqrt(a)", {"a": -1}, None),
    ("math.nothing(a)", {"a": 1}, "and not math.nothing(a)"),
    ("math.modf(a)", {"a": 1.5}, "no real number"),
    ("a ** 0.5", {"a": -8}, "no real number"),
    ("a ** 9999", {"a": 9}, None),
    ("__import__('os').system('exit 1')", {}, "and not __import__"),
    ("(lambda: 1)()", {}, "and not"),
    ("math.__loader__", {}, "and not"),
])
def test_a_formula_without_an_answer_says_why(told, formula, given, reason):
    with pytest.raises(ValueError, match=reason and re.escape(reason)) as raised:
        run_node(LF_MathOperation, operation=formula, **given)
    assert repr(formula) in str(raised.value)
    assert told == []


def test_the_widget_shows_what_went_into_the_result(told):
    run_node(LF_MathOperation, operation="a + b * 2", a=[1, True], b=0.5)
    assert told == ["""## Result:
  **3.0**

## Variables:
  a: **2** <list>
    1. *1* <int>
    2. *1* <bool>
  b: **0.5** <float>
  c: N/A
  d: N/A

## Full operation:
  2 + 0.5 * 2
        """]


def test_a_formula_in_a_list_and_a_link_to_an_older_input_change_nothing():
    assert run_node(LF_MathOperation, operation=["a + 1", "a + 2"], a=1, older=["words"]) == (2, 2.0)


def test_a_number_without_an_end_passes_as_the_float():
    assert run_node(LF_MathOperation, operation="a + 1", a=math.inf) == (0, math.inf)
