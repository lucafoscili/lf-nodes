from comfy_api.latest import io

from .contracts import CATEGORY
from .core import (
    append_declaration,
    build_scene_declaration,
    normalize_scene_body,
)
from ...utils.constants import Input
from ...utils.node import JSON, lf_schema


_DEFAULT_BODY = """{
  "participants": [],
  "entryPredicate": {},
  "beats": [
    {
      "text": "A new story begins."
    }
  ],
  "choices": [],
  "artRequests": []
}"""


class LF_SceneSpec(io.ComfyNode):
    """Append one provider- and target-neutral scene declaration."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SceneSpec", "Scene Spec", CATEGORY,
            inputs=[
                io.Custom(Input.LF_ID).Input(
                    "scene_id",
                    tooltip="LF-owned persistent scene identity. Generated once by the authoring UI.",
                    extra_dict={"default": "", "lf_id_kind": "scene", "lf_label_widget": "title"},
                ),
                io.String.Input("title", default="Opening",
                                tooltip="Optional author-facing scene title."),
                io.Custom(Input.LF_TEXTAREA).Input(
                    "scene_body",
                    tooltip="One strict-JSON scene body containing participants, entryPredicate, beats, choices, and artRequests. Missing LF-owned child IDs are materialized only by the authoring UI after valid JSON.",
                    extra_dict={
                        "default": _DEFAULT_BODY,
                        "lf_id_paths": [
                            {"path": "/beats/*", "kind": "beat"},
                            {"path": "/choices/*", "kind": "choice", "label": "label"},
                            {"path": "/choices/*/effects/*", "kind": "effect"},
                            {"path": "/artRequests/*", "kind": "art-request"},
                        ],
                        "lf_ref_paths": [
                            {"path": "/choices/*/nextSceneId", "kind": "scene"},
                        ],
                    },
                ),
                io.Custom(Input.LF_VN_GRAPH).Input(
                    "graph",
                    optional=True,
                    tooltip="An existing declaration chain. Narrative transitions remain symbolic, so this execution chain may stay linear.",
                    extra_dict={"forceInput": True},
                ),
            ],
            outputs=[
                io.Custom(Input.LF_VN_GRAPH).Output(
                    display_name="graph", tooltip="Declaration chain with this scene appended in authored order."),
                JSON.Output(display_name="scene",
                            tooltip="Validated scene declaration through a generic JSON socket."),
                io.Custom(Input.LF_REF).Output(
                    display_name="scene_ref", tooltip="Persistent scene reference for typed LF_REF connections."),
            ],
        )

    @classmethod
    def execute(cls, scene_id="", title="", scene_body="{}", graph=None, **_) -> io.NodeOutput:
        body = normalize_scene_body(scene_body)
        scene = build_scene_declaration(
            scene_id=scene_id,
            title=str(title),
            participants=body.get("participants"),
            entry_predicate=body.get("entryPredicate"),
            beats=body.get("beats"),
            choices=body.get("choices"),
            art_requests=body.get("artRequests"),
            source_node_id=cls.hidden.unique_id,
        )
        graph = append_declaration(graph, scene)
        return io.NodeOutput(graph, scene, scene["id"])


NODE_CLASS_MAPPINGS = {
    "LF_SceneSpec": LF_SceneSpec,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SceneSpec": "Scene Spec",
}
