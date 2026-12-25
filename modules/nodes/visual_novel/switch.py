from comfy_api.latest import io

from .contracts import CATEGORY
from .core import (
    append_declaration,
    build_switch_declaration,
    evaluate_switch,
    normalize_switch_body,
    normalize_state,
)
from ...utils.constants import Input
from ...utils.node import JSON, lf_schema


_DEFAULT_BODY = """{
  "cases": [
    {
      "when": {},
      "targetSceneId": ""
    }
  ],
  "fallback": null
}"""


class LF_VNSwitch(io.ComfyNode):
    """Preserve every authored route while selecting one fixture preview."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VNSwitch", "VN Switch", CATEGORY,
            inputs=[
                io.Custom(Input.LF_VN_STATE).Input(
                    "state",
                    tooltip="Fixture state used only to preview route selection.",
                    extra_dict={"forceInput": True},
                ),
                io.Custom(Input.LF_ID).Input(
                    "switch_id",
                    tooltip="LF-owned persistent switch identity. Generated once by the authoring UI.",
                    extra_dict={"default": "", "lf_id_kind": "switch"},
                ),
                io.Custom(Input.LF_TEXTAREA).Input(
                    "switch_body",
                    tooltip="One strict-JSON switch body containing ordered cases and an explicit fallback object or null.",
                    extra_dict={
                        "default": _DEFAULT_BODY,
                        "lf_id_paths": [
                            {"path": "/cases/*", "kind": "switch-case"},
                            {"path": "/fallback", "kind": "switch-fallback"},
                        ],
                        "lf_ref_paths": [
                            {"path": "/cases/*/targetSceneId", "kind": "scene"},
                            {"path": "/fallback/targetSceneId", "kind": "scene"},
                        ],
                    },
                ),
                io.Custom(Input.LF_VN_GRAPH).Input(
                    "graph",
                    optional=True,
                    tooltip="Existing declaration chain.",
                    extra_dict={"forceInput": True},
                ),
            ],
            outputs=[
                io.Custom(Input.LF_VN_GRAPH).Output(
                    display_name="graph",
                    tooltip="Declaration chain retaining every switch case and explicit fallback."),
                JSON.Output(display_name="selected_case",
                            tooltip="Selected preview case, or an empty object when unmatched."),
                io.Custom(Input.LF_REF).Output(
                    display_name="target_scene_id",
                    tooltip="Selected target scene reference, or an empty string when unmatched."),
                JSON.Output(display_name="preview_report", tooltip="Machine-readable case evaluation trace."),
            ],
        )

    @classmethod
    def execute(cls, state, switch_id="", switch_body="{}", graph=None, **_) -> io.NodeOutput:
        state = normalize_state(state)
        body = normalize_switch_body(switch_body)
        declaration = build_switch_declaration(
            switch_id=switch_id,
            cases=body.get("cases"),
            fallback=body.get("fallback"),
            source_node_id=cls.hidden.unique_id,
        )
        selected, report = evaluate_switch(declaration, state)
        graph = append_declaration(graph, declaration)
        target_scene_id = selected["targetSceneId"] if selected else ""
        return io.NodeOutput(graph, selected or {}, target_scene_id, report)


NODE_CLASS_MAPPINGS = {
    "LF_VNSwitch": LF_VNSwitch,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_VNSwitch": "VN Switch",
}
