from comfy_api.latest import io

from .contracts import CATEGORY
from .core import canonical_json, make_state, strict_json_loads
from ...utils.constants import Input
from ...utils.node import JSON, lf_schema


class LF_VNState(io.ComfyNode):
    """Create an immutable, fixture-only narrative state envelope."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VNState", "VN State", CATEGORY,
            inputs=[
                io.Custom(Input.LF_ID).Input(
                    "fixture_id",
                    tooltip="LF-owned persistent fixture identity. Generated once by the authoring UI; headless prompts must provide it.",
                    extra_dict={"default": "", "lf_id_kind": "fixture"},
                ),
                io.Custom(Input.LF_TEXTAREA).Input(
                    "state_body",
                    tooltip="Opaque strict-JSON fixture values. Predicate paths are evaluated relative to this object.",
                    extra_dict={"default": "{\n  \"markers\": []\n}"},
                ),
                io.Custom(Input.LF_REF).Input(
                    "profile_ref",
                    optional=True,
                    tooltip="Optional consumer-owned profile reference. Choose it from a consumer catalogue or supply it through a typed connection.",
                    extra_dict={"default": "", "lf_ref_kind": "profile"},
                ),
            ],
            outputs=[
                io.Custom(Input.LF_VN_STATE).Output(
                    display_name="state", tooltip="Versioned immutable VN fixture state."),
                JSON.Output(display_name="state_object",
                            tooltip="The same state envelope through the generic JSON socket."),
                io.String.Output(display_name="canonical_json",
                                 tooltip="Canonical JSON text for hashing, inspection, and API clients."),
            ],
        )

    @classmethod
    def execute(cls, fixture_id="", state_body="{}", profile_ref="", **_) -> io.NodeOutput:
        values = strict_json_loads(state_body, label="state_body", expected_type=dict)
        state = make_state(profile_id=profile_ref, fixture_id=fixture_id, values=values)
        return io.NodeOutput(state, state, canonical_json(state))


NODE_CLASS_MAPPINGS = {
    "LF_VNState": LF_VNState,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_VNState": "VN State",
}
