"""Both nodes work on a copy of the document they are handed, but where they are told to change their source."""

import random

import pytest

from modules.nodes.json.shuffle_json_keys import LF_ShuffleJSONKeys
from modules.nodes.json.sort_json_keys import LF_SortJSONKeys
from modules.tests.run_node import run_node

AS_HANDED = ["delta", "alpha", "charlie", "bravo"]


def _document() -> dict:
    return {key: {"at": index} for index, key in enumerate(AS_HANDED)}


def _shuffled() -> list[str]:
    order = list(AS_HANDED)
    random.Random(3).shuffle(order)
    return order


@pytest.fixture(params=[False, True], ids=["alone", "in a list"])
def listed(request) -> bool:
    return request.param


def test_shuffle_works_on_a_copy(listed):
    document = _document()
    handed = [document] if listed else document

    (given,) = run_node(LF_ShuffleJSONKeys, json_input=handed, mutate_source=False, seed=3)

    shuffled = given[0] if listed else given
    assert list(shuffled) == _shuffled()
    assert shuffled == document and shuffled is not document
    assert list(document) == AS_HANDED


def test_shuffle_changes_its_source_when_told_to(listed):
    document = _document()
    handed = [document] if listed else document

    (given,) = run_node(LF_ShuffleJSONKeys, json_input=handed, mutate_source=True, seed=3)

    assert given is handed
    assert list(document) == _shuffled()


@pytest.mark.parametrize("ascending", [True, False])
def test_sort_works_on_a_copy(listed, ascending):
    document = _document()
    handed = [document] if listed else document

    (given,) = run_node(LF_SortJSONKeys, json_input=handed, ascending=ascending, mutate_source=False)

    ordered = given[0] if listed else given
    assert list(ordered) == sorted(AS_HANDED, reverse=not ascending)
    assert ordered == document and ordered is not document
    assert list(document) == AS_HANDED


@pytest.mark.parametrize("ascending", [True, False])
def test_sort_changes_its_source_when_told_to(listed, ascending):
    document = _document()
    handed = [document] if listed else document

    (given,) = run_node(LF_SortJSONKeys, json_input=handed, ascending=ascending, mutate_source=True)

    assert given is handed
    assert list(document) == sorted(AS_HANDED, reverse=not ascending)
