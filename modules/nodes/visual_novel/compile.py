from comfy_api.latest import io

from .contracts import CATEGORY
from .core import (
    VNContractError,
    canonical_json,
    compile_graph,
    format_compile_summary,
    normalize_state,
    preview_bundle,
)
from ...utils.constants import Input
from ...utils.node import JSON, lf_schema, tell, ui_widget


class LF_VNCompile(io.ComfyNode):
    """Compile declarations and preview one fixture without target-specific lowering."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VNCompile", "Compile VN", CATEGORY,
            inputs=[
                io.Custom(Input.LF_VN_GRAPH).Input(
                    "graph",
                    tooltip="Complete authored declaration chain.",
                    extra_dict={"forceInput": True},
                ),
                io.Custom(Input.LF_VN_STATE).Input(
                    "state",
                    tooltip="Fixture state used for preview only; it is not embedded in the authored bundle.",
                    extra_dict={"forceInput": True},
                ),
                io.Custom(Input.LF_ID).Input(
                    "workflow_id",
                    tooltip="LF-owned persistent workflow declaration identity. Generated once by the authoring UI.",
                    extra_dict={"default": "", "lf_id_kind": "workflow"},
                ),
                io.Custom(Input.LF_REF).Input(
                    "entry_scene_id",
                    tooltip="Bundle-local entry scene reference. Choose by friendly label or connect a scene_ref output.",
                    extra_dict={"default": "", "lf_ref_kind": "scene"},
                ),
                io.Custom(Input.LF_REF).Input(
                    "selected_choice_id",
                    tooltip="Optional choice reference from the active scene to replay once against the fixture.",
                    extra_dict={"default": "", "lf_ref_kind": "choice"},
                ),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.Custom(Input.LF_VN_BUNDLE).Output(
                    display_name="bundle", tooltip="Deterministic target-neutral VN bundle."),
                JSON.Output(display_name="preview",
                            tooltip="Fixture preview before and after the optional selected choice."),
                JSON.Output(display_name="validation", tooltip="Machine-readable structural validation report."),
                io.Custom(Input.LF_VN_STATE).Output(
                    display_name="derived_state",
                    tooltip="Derived immutable state after replaying supported core effects once."),
                io.String.Output(display_name="canonical_bundle",
                                 tooltip="Canonical bundle JSON used for byte-identity checks."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, graph, state, workflow_id="", entry_scene_id="", selected_choice_id="", **_) -> io.NodeOutput:
        state = normalize_state(state)
        bundle, report = compile_graph(
            graph=graph,
            workflow_id=workflow_id,
            entry_scene_id=entry_scene_id,
        )
        if report["status"] != "complete":
            tell(cls, {"value": format_compile_summary(report)})
            raise VNContractError(report)

        try:
            preview, derived_state = preview_bundle(
                bundle=bundle,
                state=state,
                selected_choice_id=selected_choice_id,
            )
        except VNContractError as error:
            preview_report = {
                "schema": report["schema"],
                "status": "blocked",
                "source": report["source"],
                "counts": report["counts"],
                "errors": error.payload.get("errors", []),
                "warnings": report["warnings"],
            }
            tell(cls, {"value": format_compile_summary(preview_report)})
            raise

        tell(cls, {"value": format_compile_summary(report, preview)})
        return io.NodeOutput(
            bundle,
            preview,
            report,
            derived_state,
            canonical_json(bundle),
            ui={"lf_output": [{"bundle": bundle, "preview": preview, "validation": report}]},
        )


NODE_CLASS_MAPPINGS = {
    "LF_VNCompile": LF_VNCompile,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_VNCompile": "Compile VN",
}
