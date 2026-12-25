"""The lock's own reading, without a ComfyUI: what it calls a move, what it calls the same, and the page's widget order."""

from __future__ import annotations

import base64
import copy
import io
import json
import sys
import unittest
from pathlib import Path

import torch
from PIL import Image


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import saved_workflows as lock  # noqa: E402


SAID = {
    "name": "A node", "category": "a place",
    "inputs": [
        {"name": "image", "type": "IMAGE", "place": "required"},
        {"name": "strength", "type": "FLOAT", "place": "required", "default": 0.5, "min": 0, "max": 1},
        {"name": "mode", "type": "COMBO", "choices": ["soft", "hard"], "place": "optional", "default": "soft"},
        {"name": "ui_widget", "type": "LF_COMPARE", "place": "optional", "default": {}},
    ],
    "outputs": [{"name": "image", "type": "IMAGE", "list": False}, {"name": "image_list", "type": "IMAGE", "list": True}],
    "takes lists": True, "ends a graph": False, "runs once for each place": True, "asks": [],
}


def told(change) -> list[str]:
    now = copy.deepcopy(SAID)
    change(now)
    return list(lock.promise_moved(SAID, now))


class PromiseTests(unittest.TestCase):
    def test_each_word_a_saved_workflow_leans_on_is_missed(self) -> None:
        def swap(said):
            said["inputs"][1:3] = said["inputs"][2:0:-1]

        self.assertEqual(told(lambda said: None), [])
        for change, word in (
            (lambda said: said["inputs"][1].update(default=0.4), "its default was 0.5 and is 0.4"),
            (lambda said: said["inputs"][1].update(max=2), "its max was 1 and is 2"),
            (lambda said: said["inputs"][2].update(place="required"), "its place"),
            (lambda said: said["inputs"][2].update(choices=["hard"]), "no longer offers soft"),
            (lambda said: said["inputs"][2].update(choices=["hard", "soft"]), "in another order"),
            (lambda said: said["inputs"].pop(1), "input strength is gone"),
            (swap, "its widgets were saved as strength, mode, ui_widget and are read as mode, strength, ui_widget"),
            (lambda said: said["outputs"][0].update(name="picture"), "output 0"),
            (lambda said: said["outputs"][1].update(list=False), "output 1"),
            (lambda said: said["outputs"].pop(), "output 1, image_list, is gone"),
            (lambda said: said.update({"runs once for each place": False}), "runs once for each place"),
            (lambda said: said.update(asks=["fingerprint"]), "asks"),
        ):
            with self.subTest(word):
                self.assertIn(word, "\n".join(told(change)))

    def test_a_new_input_is_named_and_moves_the_widgets_only_when_it_is_not_the_last(self) -> None:
        new = {"name": "extra", "type": "INT", "place": "optional", "default": 0}
        self.assertEqual(told(lambda said: said["inputs"].append(new)), ["input extra is new, optional"])
        self.assertIn("its widgets were saved", told(lambda said: said["inputs"].insert(1, new))[-1])

    def test_the_page_saved_every_node_of_the_checked_in_workflow_in_the_order_its_record_tells(self) -> None:
        workflow = json.loads(lock.WORKFLOW.read_text(encoding="utf-8"))
        drawn_by_the_page = ("control_after_generate", "upload")
        read = 0
        for node in workflow["nodes"]:
            record = lock.recorded(node["type"])
            if record is None:
                continue
            saved = [name for name in node["widgets_values_named"] if name not in drawn_by_the_page]
            with self.subTest(node["type"]):
                self.assertEqual(saved, lock.widgets(record["promise"])[:len(saved)])
            read += 1
        self.assertGreater(read, 300)


class ResultTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(__file__).parent / "nowhere"

    def kept(self, value):
        return json.loads(json.dumps(lock.kept(value, self.base)))

    def moves(self, was, now) -> list[str]:
        return list(lock.moved(self.kept(was), self.kept(now)))

    def test_one_pixel_of_a_small_picture_and_a_patch_of_a_large_one_are_seen(self) -> None:
        for size, patch in ((8, 1), (24, 1), (64, 4)):
            picture = torch.rand(1, size, size, 3, generator=torch.Generator().manual_seed(1))
            touched = picture.clone()
            touched[0, :patch, :patch] = 1 - touched[0, :patch, :patch]
            self.assertEqual(self.moves(picture, picture + 1e-6), [])
            self.assertEqual(len(self.moves(picture, touched)), 1, size)
        self.assertIn("8x8", self.moves(torch.rand(1, 8, 8, 3), torch.rand(1, 8, 4, 3))[0])
        self.assertIn("uint8", self.moves(torch.ones(2), torch.ones(2, dtype=torch.uint8))[0])

    def test_dates_and_random_names_are_the_same_result_and_words_are_not(self) -> None:
        first = f"{self.base}/temp/1_84af9a0c193c4451b3c93bf9decce9bd_edit.json saved 2026-12-25_02-13-43"
        other = f"{self.base}/temp/1_127b00229a724612a603bac99791fad0_edit.json saved 2027-01-02_10-00-01"
        self.assertEqual(self.moves(first, other), [])
        self.assertEqual(len(self.moves(first, other.replace("edit", "editor"))), 1)
        self.assertEqual(len(self.moves({"one": True}, {"one": 1})), 1)
        long = " ".join(f"word {index}" for index in range(400))
        self.assertEqual(len(self.moves(long, long.replace("word 7 ", "ward 7 "))), 1)
        self.assertEqual(len(self.moves(long, long.replace("word 7 ", "word 9 "))), 1)

    def test_a_picture_named_by_its_pixels_is_told_by_its_place(self) -> None:
        def shown(*names):
            return [self.kept(f"/view?filename={name * 64}.png&subfolder=a/generated/v1/{name * 2}") for name in names]

        self.assertEqual(lock.numbered(shown("a", "b", "a")), lock.numbered(shown("c", "d", "c")))
        self.assertNotEqual(lock.numbered(shown("a", "b", "a")), lock.numbered(shown("a", "b", "b")))

    def test_a_picture_written_out_in_a_text_is_told_by_what_it_shows(self) -> None:
        def sent(shade: int, level: int) -> dict[str, str]:
            spelt = io.BytesIO()
            Image.new("RGB", (8, 6), (200, shade, 0)).save(spelt, "PNG", compress_level=level)
            return {"image": f"data:image/png;charset=utf-8;base64,{base64.b64encode(spelt.getvalue()).decode()}"}

        self.assertNotEqual(sent(40, 0), sent(40, 9))
        self.assertEqual(self.moves(sent(40, 0), sent(40, 9)), [])
        self.assertEqual(len(self.moves(sent(40, 0), sent(41, 0))), 1)

    def test_what_stands_twice_is_written_once_and_read_back_whole(self) -> None:
        part = {"a": list(range(40))}
        whole = {"first": part, "second": [part, {"b": part["a"]}]}
        folded = lock.folded(whole)
        self.assertLess(len(json.dumps(folded)), len(json.dumps(whole)) * 0.6)
        self.assertEqual(lock.unfolded(folded), whole)


class WorkflowTests(unittest.TestCase):
    def test_a_saved_workflow_is_read_past_its_reroutes_and_without_its_muted_nodes(self) -> None:
        workflow = {
            "nodes": [
                {"id": 1, "type": "LF_String", "widgets_values_named": {"string": "%date:yyyy-MM-dd%/one"}},
                {"id": 2, "type": "a pack/Reroute", "inputs": [{"name": "", "link": 10}]},
                {"id": 3, "type": "LF_Muted", "mode": 4},
                {"id": 4, "type": "LF_End", "inputs": [
                    {"name": "words", "link": 11}, {"name": "other", "link": 12}, {"name": "free", "link": None}]},
            ],
            "links": [[10, 1, 0, 2, 0, "*"], [11, 2, 0, 4, 0, "*"], [12, 3, 0, 4, 1, "*"]],
        }
        graph, before = lock.upstream(workflow)
        self.assertEqual(graph, {
            "1": {"class_type": "LF_String", "inputs": {"string": "2026-01-01/one"}},
            "4": {"class_type": "LF_End", "inputs": {"words": ["1", 0]}},
        })
        self.assertEqual(before, {"1": set(), "4": {"1"}})


if __name__ == "__main__":
    unittest.main()
