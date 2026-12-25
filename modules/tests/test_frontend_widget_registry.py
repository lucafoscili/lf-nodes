from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROMISES = ROOT / "scripts" / "quality" / "fixtures" / "promises"
WIDGET_TYPES = ROOT / "web" / "src" / "types" / "widgets" / "widgets.ts"
WIDGET_MANAGER = ROOT / "web" / "src" / "helpers" / "manager.ts"


def _typescript_enum(source: str, name: str) -> str:
    marker = f"export enum {name} {{"
    return source.split(marker, 1)[1].split("}", 1)[0]


def _frontend_contract() -> tuple[
    list[str],
    list[str],
    dict[str, list[str]],
]:
    widget_source = WIDGET_TYPES.read_text(encoding="utf-8")
    node_block = _typescript_enum(widget_source, "NodeName")
    custom_widget_block = _typescript_enum(widget_source, "CustomWidgetName")

    node_names = re.findall(r"=\s*'(LF_[^']+)'", node_block)
    custom_widget_values = {
        name: value
        for name, value in re.findall(
            r"\b(\w+)\s*=\s*'(LF_[^']+)'",
            custom_widget_block,
        )
    }

    manager_source = WIDGET_MANAGER.read_text(encoding="utf-8")
    map_block = manager_source.split(
        "export const NODE_WIDGET_MAP",
        1,
    )[1].split("};", 1)[0]
    map_names: list[str] = []
    widget_map: dict[str, list[str]] = {}
    for node_name, registered in re.findall(
        r"^\s*(LF_[A-Za-z0-9_]+):\s*\[([^\]]*)\]",
        map_block,
        re.MULTILINE,
    ):
        map_names.append(node_name)
        widget_map[node_name] = [
            custom_widget_values[property_name]
            for property_name in re.findall(
                r"CustomWidgetName\.(\w+)",
                registered,
            )
        ]
    return node_names, map_names, widget_map


def _backend_contract() -> dict[str, set[str]]:
    """The widgets of ours each node asks for, from the record of what it tells the page."""

    custom_widget_types = set(
        re.findall(
            r"=\s*'(LF_[^']+)'",
            _typescript_enum(
                WIDGET_TYPES.read_text(encoding="utf-8"),
                "CustomWidgetName",
            ),
        )
    )
    return {
        path.stem: custom_widget_types
        & {one["type"] for one in json.loads(path.read_text(encoding="utf-8"))["promise"]["inputs"]}
        for path in PROMISES.glob("*.json")
    }


def test_backend_and_frontend_node_widget_registries_are_exact() -> None:
    backend = _backend_contract()
    node_names, map_names, widget_map = _frontend_contract()

    assert len(node_names) == len(set(node_names)), "NodeName contains duplicates"
    assert len(map_names) == len(set(map_names)), "NODE_WIDGET_MAP contains duplicates"
    for node_name, widgets in widget_map.items():
        assert len(widgets) == len(set(widgets)), (
            f"{node_name} registers the same widget more than once"
        )

    assert set(backend) == set(node_names)
    assert set(backend) == set(widget_map)
    assert widget_map["LF_ACEStepRemix"] == []
    assert widget_map["LF_ScaleGLBNodes"] == []
    assert widget_map["LF_LMSLoadModel"] == []
    assert widget_map["LF_LMSUnloadModel"] == []
    assert widget_map["LF_SaveAudio"] == ["LF_MASONRY"]
    assert widget_map["LF_RetargetMotion"] == ["LF_CODE"]
    assert "LF_Brush" not in widget_map
    assert "LF_ExtractFaceEmbedding" not in widget_map
    assert widget_map["LF_RegionFeatureSimilarity"] == ["LF_TREE"]

    for node_name, declared_widgets in backend.items():
        assert set(widget_map[node_name]) == declared_widgets, node_name
