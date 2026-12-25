from __future__ import annotations

from modules.nodes.seeds import sequential_seeds_generator
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node


def test_sequential_seeds_returns_all_declared_outputs_and_history(
    monkeypatch, heard,
) -> None:
    history = []
    monkeypatch.setattr(
        sequential_seeds_generator,
        "create_history_node",
        lambda seed, nodes: history.append((seed, nodes)),
    )

    node = sequential_seeds_generator.LF_SequentialSeedsGenerator
    response = run_node(
        node,
        seed=[41],
        enable_history=[True],
        ui_widget={"nodes": []},
        node_id=[["seed-node"]],
    )

    assert len(node.RETURN_TYPES) == 20
    assert len(node.RETURN_NAMES) == 20
    assert len(node.OUTPUT_TOOLTIPS) == 20
    assert response["result"] == tuple(range(41, 61))
    assert history and history[0][0] == "41"
    final_payload = response["ui"]["lf_output"][0]
    assert heard == [
        ("lf-sequentialseedsgenerator", {**final_payload, "node": "seed-node"})
    ]


def test_the_history_grows_on_what_the_widget_holds(heard) -> None:
    held = {"nodes": [{"icon": "history", "id": "3", "description": "Execution date: long ago.", "value": "3"}]}

    response = run_node(sequential_seeds_generator.LF_SequentialSeedsGenerator, seed=5, enable_history=True,
                        ui_widget=held, older_input="gone")

    nodes = response["ui"]["lf_output"][0]["dataset"]["nodes"]
    assert [one["id"] for one in nodes] == ["3", "5"]
    assert nodes is held["nodes"]


def test_without_its_widget_the_history_starts_empty_each_run(heard) -> None:
    node = sequential_seeds_generator.LF_SequentialSeedsGenerator

    for seed in (1, 2):
        response = run_node(node, seed=seed, enable_history=True)

        assert [one["id"] for one in response["ui"]["lf_output"][0]["dataset"]["nodes"]] == [str(seed)]
