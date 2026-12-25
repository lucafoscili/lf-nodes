import random

import pytest

from modules.nodes.json.get_key_from_json_by_index import LF_GetKeyFromJSONByIndex
from modules.tests.page import heard  # noqa: F401 (fixtures)
from modules.tests.run_node import run_node
from modules.utils.constants import Input


@pytest.mark.parametrize("target", [
    {"z": "", "a": 100, "m": None},
    '{"z":"","a":100,"m":null}',
    [{"z": "", "a": 100, "m": None}],
])
def test_insertion_order_and_headless_history(target, heard):
    before = random.getstate()
    for index, key in enumerate(("z", "a", "m")):
        heard.clear()
        result = run_node(LF_GetKeyFromJSONByIndex, json_input=target, index=index, node_id=None)
        assert result["result"] == (key,)
        payload = result["ui"]["lf_output"][0]
        assert key in payload["value"]
        assert heard == [("lf-getkeyfromjsonbyindex", payload)]
    assert random.getstate() == before


@pytest.mark.parametrize("target", [{}, [], [{"a": 1}, {"b": 2}], "invalid", None, {1: "bad"}])
def test_invalid_objects(target):
    with pytest.raises(ValueError):
        run_node(LF_GetKeyFromJSONByIndex, json_input=target, index=0)


@pytest.mark.parametrize("index", [-1, 2, 100, 1.5, True, "1", None])
def test_invalid_indices_never_wrap(index):
    with pytest.raises(ValueError, match="[Ii]ndex"):
        run_node(LF_GetKeyFromJSONByIndex, json_input={"a": "", "b": ""}, index=index)


def test_schema_and_scalar_wrapper():
    node = LF_GetKeyFromJSONByIndex
    schema = node.INPUT_TYPES()
    assert list(schema["required"]) == ["json_input", "index"]
    assert schema["required"]["index"][1]["default"] == 0
    assert tuple(node.RETURN_TYPES) == (Input.STRING,)
    assert tuple(node.RETURN_NAMES) == ("string",)
    assert tuple(node.OUTPUT_IS_LIST) == (False,)
    assert not getattr(node, "INPUT_IS_LIST", False)
    assert run_node(node, json_input={"first": ""}, index=[0], node_id="12")["result"] == ("first",)
