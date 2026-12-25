from __future__ import annotations

import copy

import pytest

from modules.nodes.json import set_value_in_json
from modules.utils import node as shared_node
from modules.utils.constants import Input
from modules.tests.run_node import run_node


def test_json_list_socket_remains_a_legacy_scalar_json_collection(
    monkeypatch,
) -> None:
    monkeypatch.setattr(shared_node, "safe_send_sync", lambda *_args: None)
    documents = [{"name": "first"}]

    result = run_node(set_value_in_json.LF_SetValueInJSON,
        json_input=documents,
        key=["rank"],
        value=[1],
        node_id=["json-node"],
    )

    assert tuple(set_value_in_json.LF_SetValueInJSON.RETURN_TYPES) == (
        Input.JSON,
        Input.JSON,
    )
    assert tuple(set_value_in_json.LF_SetValueInJSON.RETURN_NAMES) == (
        "json",
        "json_list",
    )
    assert tuple(set_value_in_json.LF_SetValueInJSON.OUTPUT_IS_LIST) == (False, False)
    assert result == (
        {"name": "first", "rank": 1},
        [{"name": "first", "rank": 1}],
    )
    assert isinstance(result[0], dict)
    assert isinstance(result[1], list)
    assert result[0] is result[1][0]


def test_set_value_rejects_partial_value_cardinality(monkeypatch) -> None:
    monkeypatch.setattr(shared_node, "safe_send_sync", lambda *_args: None)

    with pytest.raises(ValueError, match="value.*exactly 3 values; got 2"):
        run_node(set_value_in_json.LF_SetValueInJSON,
            json_input=[{"id": 1}, {"id": 2}, {"id": 3}],
            key=["rank"],
            value=[10, 20],
        )


@pytest.mark.parametrize("given", [
    {"name": "one"},
    [{"name": "one"}, [{"name": "two"}, "no object"], "no object"],
])
def test_the_document_that_came_in_stays_as_it_was(monkeypatch, given) -> None:
    monkeypatch.setattr(shared_node, "safe_send_sync", lambda *_args: None)
    before = copy.deepcopy(given)

    updated = run_node(set_value_in_json.LF_SetValueInJSON, json_input=given, key=["rank"], value=[1])[1]

    assert given == before
    assert updated == ({"name": "one", "rank": 1} if isinstance(given, dict) else
                       [{"name": "one", "rank": 1}, [{"name": "two", "rank": 1}, "no object"], "no object"])
