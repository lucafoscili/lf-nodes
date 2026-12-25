from __future__ import annotations

from modules.nodes.json.string_to_json import LF_StringToJSON
from modules.tests.page import heard  # noqa: F401 (fixtures)
from modules.tests.run_node import run_node


def test_list_mode_event_and_history_publish_one_string(heard) -> None:
    response = run_node(LF_StringToJSON, string=['{"answer": 42}'], node_id="node-7")

    assert response["result"] == ({"answer": 42},)
    payload = response["ui"]["lf_output"][0]
    assert payload == {"value": '{"answer": 42}'}
    assert heard == [("lf-stringtojson", {**payload, "node": "node-7"})]
