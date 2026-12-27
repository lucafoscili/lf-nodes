"""Headless retarget-node orchestration; geometry has separate core tests."""
import json
from pathlib import Path

import folder_paths
import pytest

from modules.nodes.motion import retarget_motion as node_module
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node


def test_public_schema_and_mapped_scalar_outputs():
    node = node_module.LF_RetargetMotion
    schema = node.INPUT_TYPES()
    assert list(schema["required"]) == ["motion_file", "body", "betas", "glb_path", "bone_map_path"]
    assert schema["required"]["body"][1]["options"] == ["female", "neutral", "male"]
    assert schema["required"]["body"][1]["default"] == "female"
    assert schema["required"]["betas"][1]["default"] == "0.5,-1.5"
    assert list(schema["optional"]) == ["keep_rest_facing", "flatten_slope", "ui_widget"]
    assert schema["optional"]["ui_widget"][0] == "LF_CODE"
    assert all(schema["optional"][name][1]["default"] == "[]" for name in ("keep_rest_facing", "flatten_slope"))
    assert schema["hidden"] == {"unique_id": ("UNIQUE_ID",), "prompt": ("PROMPT",),
                                "extra_pnginfo": ("EXTRA_PNGINFO",)}
    assert node.INPUT_IS_LIST is False
    assert node.OUTPUT_NODE is True
    assert tuple(node.RETURN_TYPES) == ("STRING", "JSON")
    assert tuple(node.RETURN_NAMES) == ("glb_file", "report")
    assert tuple(node.OUTPUT_IS_LIST) == (False, False)
    assert node_module.NODE_CLASS_MAPPINGS == {"LF_RetargetMotion": node}
    assert node_module.NODE_DISPLAY_NAME_MAPPINGS == {"LF_RetargetMotion": "Retarget motion"}


@pytest.mark.parametrize("node_id", [None, "retarget", ["retarget"]])
def test_headless_artifacts_and_shared_live_history(monkeypatch, tmp_path, heard, node_id):
    output = tmp_path / "LF_Nodes" / "Motion" / "retarget_1.glb"
    output.parent.mkdir(parents=True)
    source = tmp_path / "source.glb"
    source.write_bytes(b"source stays intact")
    report = {"schema": "lf.retarget-motion.v1", "frames": 3, "unmapped_bones": ["helper"]}
    calls = []
    monkeypatch.setattr(node_module, "resolve_body_model", lambda body: tmp_path / f"{body}.npz")
    monkeypatch.setattr(node_module.folder_paths, "get_output_directory", lambda: str(tmp_path))

    def resolve(**kwargs):
        assert kwargs == {"filename_prefix": "LF_Nodes/Motion/retarget", "base_output_path": str(tmp_path.resolve()),
                          "extension": "glb", "add_counter": True}
        return str(output), None, None

    def retarget(*args, **kwargs):
        calls.append((args, kwargs))
        return b"animated GLB", report

    monkeypatch.setattr(node_module, "resolve_filepath", resolve)
    monkeypatch.setattr(node_module, "retarget_motion", retarget)
    response = run_node(
        node_module.LF_RetargetMotion, motion_file="motion.json", body="neutral", betas="0,1", glb_path=str(source),
        bone_map_path="bones.json", keep_rest_facing='["left_foot"]', flatten_slope='["right_foot"]', node_id=node_id,
    )
    given = Path(folder_paths.get_input_directory()).resolve()
    assert calls == [((str(given / "motion.json"), tmp_path / "neutral.npz", "neutral", "0,1", str(source.resolve()),
                       str(given / "bones.json")),
                      {"keep_rest_facing": ("left_foot",), "flatten_slope": ("right_foot",)})]
    assert response["result"][0] == str(output)
    payload = response["ui"]["lf_output"][0]
    named = {} if node_id is None else {"node": "retarget"}
    assert heard == [("lf-retargetmotion", {**payload, **named})]
    assert heard[0][1]["json"] is payload["json"] is response["result"][1]
    assert payload["json"] == response["result"][1] == {
        **report, "glb_file": "LF_Nodes/Motion/retarget_1.glb", "report_file": "LF_Nodes/Motion/retarget_1.json"}
    assert payload["file_names"] == ["LF_Nodes/Motion/retarget_1.glb", "LF_Nodes/Motion/retarget_1.json"]
    assert json.loads(payload["value"]) == payload["json"]
    assert json.loads(output.with_suffix(".json").read_text(encoding="utf-8")) == payload["json"]
    assert output.read_bytes() == b"animated GLB"
    assert source.read_bytes() == b"source stays intact"
    assert "glb_file" not in report


@pytest.mark.parametrize("name", ["keep_rest_facing", "flatten_slope"])
@pytest.mark.parametrize("value", ["invalid", "{}", '"pelvis"', '["ok", 1]', '[""]', None])
def test_invalid_policy_fails_before_model_or_writes(monkeypatch, name, value):
    def unexpected(*_args, **_kwargs):
        pytest.fail("Invalid policy must fail before resolving a model or writing files")
    monkeypatch.setattr(node_module, "resolve_body_model", unexpected)
    monkeypatch.setattr(node_module, "resolve_filepath", unexpected)
    with pytest.raises(ValueError, match=name):
        run_node(node_module.LF_RetargetMotion, motion_file="motion.json", **{name: value})


def test_failed_retarget_does_not_allocate_or_publish_outputs(monkeypatch, heard):
    monkeypatch.setattr(node_module, "resolve_body_model", lambda _: "body.npz")
    def fail(*_args, **_kwargs):
        raise ValueError("Synthetic retarget failure")
    def unexpected(*_args, **_kwargs):
        pytest.fail("Failed retarget must not allocate outputs or publish UI")
    monkeypatch.setattr(node_module, "retarget_motion", fail)
    monkeypatch.setattr(node_module, "resolve_filepath", unexpected)
    with pytest.raises(ValueError, match="Synthetic retarget failure"):
        run_node(node_module.LF_RetargetMotion, motion_file="motion.json", glb_path="source.glb",
                 bone_map_path="bones.json")
    assert heard == []


def test_output_path_escape_is_rejected_before_artifact_write(monkeypatch, tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    outside = tmp_path / "outside.glb"
    monkeypatch.setattr(node_module, "resolve_body_model", lambda _: "body.npz")
    monkeypatch.setattr(node_module, "retarget_motion", lambda *_a, **_k: (b"GLB", {}))
    monkeypatch.setattr(node_module.folder_paths, "get_output_directory", lambda: str(root))
    monkeypatch.setattr(node_module, "resolve_filepath", lambda **_: (str(outside), None, None))
    with pytest.raises(ValueError, match="does not start with|not in the subpath|is not relative"):
        run_node(node_module.LF_RetargetMotion, motion_file="motion.json", glb_path="source.glb",
                 bone_map_path="bones.json")
    assert not outside.exists()


@pytest.mark.parametrize("name", ["motion_file", "glb_path", "bone_map_path"])
def test_a_path_outside_the_roots_is_refused_before_retargeting(monkeypatch, tmp_path, tmp_path_factory, name):
    from modules.utils.allowed_path import PathOutsideRoots

    outside = tmp_path_factory.mktemp("outside") / "file"
    outside.write_bytes(b"x")
    monkeypatch.setattr(node_module, "resolve_body_model", lambda body: tmp_path / f"{body}.npz")
    monkeypatch.setattr(node_module.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(node_module, "retarget_motion", lambda *_a, **_k: pytest.fail("an outside path was read"))
    inputs = {"motion_file": "motion.json", "glb_path": "source.glb", "bone_map_path": "bones.json", name: str(outside)}
    with pytest.raises(PathOutsideRoots, match=rf"^{name}: .*lf_nodes_roots"):
        run_node(node_module.LF_RetargetMotion, **inputs)


def test_a_glb_given_as_bytes_is_not_a_path(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(node_module, "resolve_body_model", lambda body: tmp_path / f"{body}.npz")
    monkeypatch.setattr(node_module.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(node_module, "resolve_filepath", lambda **_: (str(tmp_path / "retarget.glb"), None, None))
    monkeypatch.setattr(node_module, "retarget_motion", lambda *args, **_k: seen.append(args) or (b"glb", {}))
    run_node(node_module.LF_RetargetMotion, motion_file="motion.json", glb_path=b"glTF blob",
             bone_map_path="bones.json")
    assert seen[0][4] == b"glTF blob"


def test_left_alone_it_retargets_the_female_body_with_no_policy_and_writes_the_report(monkeypatch, tmp_path, heard):
    calls = []
    monkeypatch.setattr(node_module, "resolve_body_model", lambda body: tmp_path / f"{body}.npz")
    monkeypatch.setattr(node_module.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(node_module, "resolve_filepath", lambda **_: (str(tmp_path / "rig.glb"), None, None))
    monkeypatch.setattr(node_module, "retarget_motion",
                        lambda *args, **options: calls.append((args, options)) or (b"glb", {"note": "é"}))
    given = run_node(node_module.LF_RetargetMotion, motion_file="motion.json", glb_path="source.glb",
                     bone_map_path="bones.json", node_id="8")
    folder = Path(folder_paths.get_input_directory()).resolve()
    assert calls == [((str(folder / "motion.json"), tmp_path / "female.npz", "female", "0.5,-1.5",
                       str(folder / "source.glb"), str(folder / "bones.json")),
                      {"keep_rest_facing": (), "flatten_slope": ()})]
    summary = {"note": "é", "glb_file": "rig.glb", "report_file": "rig.json"}
    encoded = '{\n  "note": "é",\n  "glb_file": "rig.glb",\n  "report_file": "rig.json"\n}'
    payload = {"value": encoded, "json": summary, "file_names": ["rig.glb", "rig.json"]}
    assert given == {"ui": {"lf_output": [payload]}, "result": (str((tmp_path / "rig.glb").resolve()), summary)}
    assert heard == [("lf-retargetmotion", {**payload, "node": "8"})]
    assert (tmp_path / "rig.json").read_bytes() == (encoded + "\n").encode("utf-8")
