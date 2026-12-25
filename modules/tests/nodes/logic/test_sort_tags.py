"""LF_SortTags wants a CLIP model, so no record runs it: a tokenizer that keeps what it is asked stands in for one."""

from __future__ import annotations

from types import SimpleNamespace

from modules.nodes.logic.sort_tags import LF_SortTags
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node


class _Words:
    """One token a word, as CLIP's tokenizer spells the end of one."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.words: list[str] = []

    def encode(self, text: str) -> list[int]:
        self.asked.append(text)
        self.words = text.split()
        return list(range(len(self.words)))

    def convert_ids_to_tokens(self, ids) -> list[str]:
        return [f"{self.words[int(one)]}</w>" for one in ids]


def _sorted_entry(original: str, caption: str, count: str, tokens: str) -> str:
    return (
        f"### Original\n`{original}`\n\n"
        f"### Sorted\n`{caption}`\n\n"
        f"**CLIP tokens:** {count}\n\n---\n"
        f"<details><summary>Show tokens</summary>\n\n"
        f"{tokens}\n\n</details>"
    )


def test_sort_tags_leads_with_the_desired_order_and_logs_each_line(heard) -> None:
    tokenizer = _Words()

    result = run_node(
        LF_SortTags,
        clip=SimpleNamespace(tokenizer=tokenizer),
        caption="  dog, best quality , cat,, masterpiece, cat  \n\nlone tag",
        desired_order="masterpiece, best quality, absent, masterpiece",
        clip_limit=5,
        node_id="sort",
    )

    first = "masterpiece, best quality, masterpiece, dog, cat, cat"
    assert result == (f"{first}\n\nlone tag", [f"{first}\n\nlone tag"])
    assert tokenizer.asked == [first, "", "lone tag"]
    assert heard == [("lf-sorttags", {"node": "sort", "value": "\n".join((
        _sorted_entry("dog, best quality , cat,, masterpiece, cat", first, "7 / 5 ⚠️ **TRUNCATES**",
                      "01: masterpiece, \n02: best \n03: quality, \n04: masterpiece, \n05: dog, \n06: cat, \n07: cat "),
        _sorted_entry("", "", "0 / 5 ✅ within limit", ""),
        _sorted_entry("lone tag", "lone tag", "2 / 5 ✅ within limit", "01: lone \n02: tag "),
    ))})]


def test_sort_tags_takes_its_values_out_of_lists(heard) -> None:
    result = run_node(
        LF_SortTags,
        clip=[SimpleNamespace(tokenizer=_Words())],
        caption=["b, a"],
        desired_order=["a"],
        clip_limit=[2],
    )

    assert result == ("a, b", ["a, b"])
    assert heard == [("lf-sorttags", {"node": "1", "value": _sorted_entry(
        "b, a", "a, b", "2 / 2 ✅ within limit", "01: a, \n02: b ")})]


def test_sort_tags_gives_one_empty_text_for_no_caption(heard) -> None:
    clip = SimpleNamespace(tokenizer=_Words())

    assert run_node(LF_SortTags, clip=clip, caption="", desired_order="a", clip_limit=75) == ("", [""])
    assert heard == [("lf-sorttags", {"node": "1", "value": ""})]
