"""LF_UrandomSeedGenerator with its chance and its clock stood in: its record runs it with fixed seeds alone."""

from __future__ import annotations

import json
import math
from datetime import datetime
from types import SimpleNamespace

import pytest

from modules.nodes.seeds import urandom_seed_generator
from modules.nodes.seeds.urandom_seed_generator import LF_UrandomSeedGenerator
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node

EVEN, ODD = datetime(2026, 1, 2, 3, 4, 6), datetime(2026, 1, 2, 3, 4, 7)  # by the second they are read at


@pytest.fixture
def machine(monkeypatch) -> SimpleNamespace:
    """The machine's random bytes, counting up from 1, its clock and its pauses."""

    held = SimpleNamespace(now=ODD, drawn=0, pauses=[])

    def urandom(size: int) -> bytes:
        held.drawn += 1
        return held.drawn.to_bytes(size, "big")

    monkeypatch.setattr(urandom_seed_generator, "os", SimpleNamespace(urandom=urandom))
    monkeypatch.setattr(urandom_seed_generator, "datetime", SimpleNamespace(now=lambda: held.now))
    monkeypatch.setattr(urandom_seed_generator, "time", SimpleNamespace(sleep=held.pauses.append))
    return held


def dataset(seeds: list[int], at: datetime) -> dict:
    said = f"Execution time: {at:%Y-%m-%d %H:%M:%S}"
    return {"nodes": [{
        "children": [{"id": f"seed{index + 1}", "value": str(seed)} for index, seed in enumerate(seeds)],
        "icon": "history",
        "id": said,
        "value": said,
    }]}


@pytest.mark.parametrize(("now", "mixed"), [
    pytest.param(ODD, 0, id="odd-second-as-drawn"),
    pytest.param(EVEN, int(EVEN.timestamp()), id="even-second-mixed-with-the-time"),
])
def test_it_draws_twenty_seeds_and_tells_its_widget(heard, machine, now, mixed) -> None:
    machine.now = now
    seeds = [draw ^ mixed for draw in range(1, 21)]

    result = run_node(LF_UrandomSeedGenerator, node_id="7", regen_each_run=True, older_input="gone", ui_widget={})

    assert result == (dataset(seeds, now), *seeds)
    assert heard == [("lf-urandomseedgenerator", {"dataset": dataset(seeds, now), "node": "7"})]
    assert machine.pauses == [0.05] * 20


@pytest.mark.parametrize("spelt", [pytest.param(lambda held: held, id="object"), pytest.param(json.dumps, id="text")])
def test_a_fixed_seed_stays_in_its_place_and_the_rest_are_drawn(heard, machine, spelt) -> None:
    fixed = {"nodes": [
        {"children": [{"id": "seed2", "value": "5"}, {"id": "seed21", "value": "9"}, {"id": "seed0", "value": "9"}]},
        {"children": [{"id": "seed20", "value": 7.9}]},
    ]}

    _, *seeds = run_node(LF_UrandomSeedGenerator, regen_each_run=False, fixed_seeds=spelt(fixed))

    assert seeds == [1, 5, *range(3, 20), 7]  # a draw is spent on a fixed place too


@pytest.mark.parametrize("fixed", [
    pytest.param({}, id="empty"),
    pytest.param(None, id="nothing"),
    pytest.param("", id="blank"),
    pytest.param("not JSON", id="not-json"),
])
def test_without_fixed_seeds_every_one_is_drawn(heard, machine, fixed) -> None:
    _, *seeds = run_node(LF_UrandomSeedGenerator, regen_each_run=True, fixed_seeds=fixed)

    assert seeds == list(range(1, 21))


@pytest.mark.parametrize(("inputs", "fresh"), [
    pytest.param({"regen_each_run": True}, True, id="on"),
    pytest.param({"regen_each_run": False}, False, id="off"),
    pytest.param({}, False, id="not-said"),
    pytest.param({"regen_each_run": None}, False, id="over-a-link"),
])
def test_it_is_run_anew_only_while_it_regenerates(inputs, fresh) -> None:
    said = LF_UrandomSeedGenerator.fingerprint_inputs(fixed_seeds={}, ui_widget={}, **inputs)

    assert math.isnan(said) if fresh else said is None
