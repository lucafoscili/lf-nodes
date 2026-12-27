"""Standalone tests for scripts/quality/check_node_contracts.py."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path


CHECKER = Path(__file__).resolve().parents[1] / "check_node_contracts.py"


class CheckerFixture:
    def __init__(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary_directory.name)
        self.nodes = self.root / "modules" / "nodes"
        self.nodes.mkdir(parents=True)

    def close(self) -> None:
        self._temporary_directory.cleanup()

    def write(self, relative_path: str, source: str, *, bom: bool = False) -> None:
        destination = self.nodes / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        encoding = "utf-8-sig" if bom else "utf-8"
        destination.write_text(textwrap.dedent(source).lstrip(), encoding=encoding)

    def run(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CHECKER), "--root", str(self.root)],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )


class NodeContractCheckerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = CheckerFixture()

    def tearDown(self) -> None:
        self.fixture.close()

    def test_valid_contract_passes_without_importing_fixture(self) -> None:
        self.fixture.write(
            "group/good.py",
            """
            raise RuntimeError("this fixture must never be imported")

            class GoodNode(io.ComfyNode):
                @classmethod
                def define_schema(cls):
                    return io.Schema(node_id="Good", outputs=[io.Int.Output(display_name="count", tooltip="Count.")])

            NODE_CLASS_MAPPINGS = {"Good": GoodNode}
            NODE_DISPLAY_NAME_MAPPINGS = {"Good": "Good node"}
            """,
            bom=True,
        )

        completed = self.fixture.run()

        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(
            completed.stdout,
            "PASS: 1 public mapping(s) checked across 1 Python file(s).\n",
        )
        self.assertEqual(completed.stderr, "")

    def test_mapping_defects_are_reported_and_sorted(self) -> None:
        self.fixture.write(
            "z_second.py",
            """
            class Second(io.ComfyNode):
                pass

            NODE_CLASS_MAPPINGS = {
                "Shared": Second,
                "MissingClass": NotDefinedHere,
            }
            NODE_DISPLAY_NAME_MAPPINGS = {
                "Shared": "Second",
                "OrphanDisplay": "Orphan",
            }
            """,
        )
        self.fixture.write(
            "a_first.py",
            """
            class First(io.ComfyNode):
                pass

            NODE_CLASS_MAPPINGS = {"Shared": First}
            NODE_DISPLAY_NAME_MAPPINGS = {"Shared": "First"}
            """,
        )

        first = self.fixture.run()
        second = self.fixture.run()

        self.assertEqual(first.returncode, 1)
        self.assertEqual(first.stdout, second.stdout)
        self.assertIn("DUPLICATE_PUBLIC_KEY", first.stdout)
        self.assertIn("MAPPED_CLASS_NOT_LOCAL", first.stdout)
        self.assertIn("DISPLAY_KEY_MISSING", first.stdout)
        self.assertIn("DISPLAY_KEY_EXTRA", first.stdout)
        finding_lines = first.stdout.splitlines()[:-1]

        def finding_sort_key(line: str) -> tuple[str, int, int, str]:
            path, line_number, column, detail = line.split(":", 3)
            return path, int(line_number), int(column), detail

        self.assertEqual(finding_lines, sorted(finding_lines, key=finding_sort_key))

    def test_a_node_of_the_older_api_and_a_direct_send_are_reported(self) -> None:
        self.fixture.write(
            "older.py",
            """
            class OlderNode:
                RETURN_TYPES = (Types.STRING,)

                def on_exec(self):
                    return ("text",)

            NODE_CLASS_MAPPINGS = {"Older": OlderNode}
            NODE_DISPLAY_NAME_MAPPINGS = {"Older": "Older"}
            PromptServer.instance.send_sync("event", {})
            """,
        )

        completed = self.fixture.run()

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stdout.count("OLDER_API"), 1)
        self.assertEqual(completed.stdout.count("DIRECT_SEND_SYNC"), 1)

    def test_a_node_declares_its_lists_and_asks_for_its_id(self) -> None:
        self.fixture.write(
            "new_api.py",
            """
            class LF_Right(io.ComfyNode):
                @classmethod
                def define_schema(cls):
                    return lf_schema("LF_Right", "Right", CATEGORY, inputs=[], outputs=[
                        io.String.Output(display_name="text", tooltip="The first."),
                        io.String.Output(display_name="text_list", tooltip="All.", is_output_list=True),
                    ])

            class LF_Wrong(io.ComfyNode):
                @classmethod
                def define_schema(cls):
                    return io.Schema(node_id="LF_Wrong", outputs=[
                        io.String.Output("one", tooltip="A name it does not show."),
                        io.String.Output(display_name="text_list", tooltip="All."),
                        io.String.Output(display_name="other_list", tooltip="All.", is_output_list=False),
                    ])

                @classmethod
                def execute(cls):
                    return io.NodeOutput("a", "b", ui=show(cls, {}))

            class LF_Headless(io.ComfyNode):
                @classmethod
                def define_schema(cls):
                    return io.Schema(node_id="LF_Headless", outputs=[
                        io.String.Output(display_name="text", tooltip="The words."),
                    ])

            class LF_SetValueInJSON(io.ComfyNode):
                @classmethod
                def define_schema(cls):
                    return lf_schema("LF_SetValueInJSON", "Set value", CATEGORY, inputs=[],
                                     outputs=[JSON.Output(display_name="json_list", tooltip="All.")])

            NODE_CLASS_MAPPINGS = {"LF_Right": LF_Right, "LF_Wrong": LF_Wrong, "LF_Headless": LF_Headless,
                                   "LF_SetValueInJSON": LF_SetValueInJSON}
            NODE_DISPLAY_NAME_MAPPINGS = {"LF_Right": "Right", "LF_Wrong": "Wrong", "LF_Headless": "Headless",
                                          "LF_SetValueInJSON": "Set value"}
            """,
        )

        completed = self.fixture.run()

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stdout.count("LF_Wrong"), 4)
        self.assertEqual(completed.stdout.count("OUTPUT_WITHOUT_ITS_WORDS"), 1)
        self.assertEqual(completed.stdout.count("LIST_OUTPUT_NOT_DECLARED"), 2)
        self.assertEqual(completed.stdout.count("SCHEMA_WITHOUT_ITS_ID"), 1)
        self.assertNotIn("LF_Right", completed.stdout)
        self.assertNotIn("LF_Headless", completed.stdout)

    def test_literal_event_suffix_must_match_public_node_name(self) -> None:
        self.fixture.write(
            "event.py",
            """
            class LF_MyNode(io.ComfyNode):
                @classmethod
                def execute(cls):
                    safe_send_sync("someothernode", {}, cls.hidden.unique_id)

            NODE_CLASS_MAPPINGS = {"LF_MyNode": LF_MyNode}
            NODE_DISPLAY_NAME_MAPPINGS = {"LF_MyNode": "My node"}
            """,
        )

        completed = self.fixture.run()

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stdout.count("EVENT_SUFFIX_MISMATCH"), 1)
        self.assertIn("'lf-mynode'", completed.stdout)
        self.assertIn("'lf-someothernode'", completed.stdout)


if __name__ == "__main__":
    unittest.main()
