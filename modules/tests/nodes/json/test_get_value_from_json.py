import unittest

import pytest

from modules.nodes.json.get_value_from_json import LF_GetValueFromJSON
from modules.tests.page import heard  # noqa: F401 (fixtures)
from modules.tests.run_node import run_node


class TestGetValueFromJSONNode(unittest.TestCase):
    @pytest.fixture(autouse=True)
    def _listen(self, heard):
        self.heard = heard

    def test_on_exec_supports_numeric_key_for_json_list(self):
        result = run_node(LF_GetValueFromJSON, json_input=[10, 20], key="1", index=0, node_id="test-node")

        self.assertEqual(result, ({"value": 20}, "20", 20, 20, 20.0, True))
        self.assertEqual(len(self.heard), 1)

    def test_on_exec_preserves_literal_strings_in_json_list(self):
        result = run_node(
            LF_GetValueFromJSON,
            json_input=["Alpha", "Beta", "Gamma"],
            key="1",
            index=0,
            node_id="test-node",
        )

        self.assertEqual(result, ({"value": "Beta"}, "Beta", None, None, None, None))
        self.assertEqual(len(self.heard), 1)

    def test_on_exec_preserves_single_literal_string_in_json_list(self):
        result = run_node(
            LF_GetValueFromJSON,
            json_input=["Alpha"],
            key="0",
            index=0,
            node_id="test-node",
        )

        self.assertEqual(result, ({"value": "Alpha"}, "Alpha", None, None, None, None))
        self.assertEqual(len(self.heard), 1)

    def test_on_exec_supports_nested_json_list_output(self):
        first_result = run_node(
            LF_GetValueFromJSON,
            json_input={"items": [{"name": "alpha"}, {"name": "beta"}]},
            key="items",
            index=0,
            node_id="test-node",
        )

        second_result = run_node(
            LF_GetValueFromJSON,
            json_input=first_result[0],
            key="1",
            index=0,
            node_id="test-node",
        )

        self.assertEqual(second_result[0], {"name": "beta"})
        self.assertEqual(second_result[1], "{'name': 'beta'}")
        self.assertIsNone(second_result[2])
        self.assertIsNone(second_result[3])
        self.assertIsNone(second_result[4])
        self.assertIsNone(second_result[5])
        self.assertEqual(len(self.heard), 2)

    def test_on_exec_preserves_object_key_lookup_for_json_list(self):
        result = run_node(
            LF_GetValueFromJSON,
            json_input=[{"name": "alpha"}, {"name": "beta"}],
            key="name",
            index=1,
            node_id="test-node",
        )

        self.assertEqual(result, ({"value": "beta"}, "beta", None, None, None, None))
        self.assertEqual(len(self.heard), 1)

    def test_on_exec_preserves_numeric_object_key_lookup(self):
        result = run_node(
            LF_GetValueFromJSON,
            json_input=[{"1": "legacy value"}, {"1": "other value"}],
            key="1",
            index=0,
            node_id="test-node",
        )

        self.assertEqual(result, ({"value": "legacy value"}, "legacy value", None, None, None, None))
        self.assertEqual(len(self.heard), 1)

    def test_on_exec_handles_empty_json_list(self):
        result = run_node(LF_GetValueFromJSON, json_input=[], key="0", index=0, node_id="test-node")

        self.assertEqual(result, (None, None, None, None, None, None))
        self.assertEqual(len(self.heard), 1)


if __name__ == "__main__":
    unittest.main()
