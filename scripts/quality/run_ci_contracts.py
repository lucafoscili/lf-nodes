#!/usr/bin/env python3
"""Run LF's deterministic CPU publication contracts.

This is the shared behavioral gate used by pull-request/node-count validation
and registry publication.  The selected tests import production helpers and
nodes through ``run_pytests.py``'s inert Comfy host boundary; they never require
a GPU or a running Comfy service. ComfyUI's node API is the real one, from the
source tree the pack is installed in or the one ``COMFYUI_PATH`` names.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Sequence


ROOT = Path(__file__).resolve().parents[2]
QUALITY_ROOT = ROOT / "scripts" / "quality"

BEHAVIOR_TESTS: tuple[str, ...] = (
    # Prove the isolated runner did not import the parent Comfy/GPU host.
    "scripts/quality/fixtures/host_boundary_probe.py",
    "tests/test_host_configuration_boundary.py",
    # Cross-cutting normalization, VAE/list, event, and durable-preview seams.
    "tests/test_normalization_contracts.py",
    "tests/test_vae_list_contracts.py",
    "tests/test_safe_send_sync_contract.py",
    "tests/test_progressive_preview_event_contract.py",
    "tests/test_durable_final_preview_history.py",
    # A node of either of ComfyUI's APIs, run as ComfyUI runs it.
    "modules/tests/test_run_node.py",
    "tests/test_blend_contracts.py",
    "tests/test_background_remover_contract.py",
    "modules/tests/nodes/filters/test_background_remover_rmbg2.py",
    "modules/tests/nodes/filters/test_background_remover_rmbg3.py",
    "modules/tests/utils/helpers/test_rmbg2.py",
    "modules/tests/utils/helpers/test_rmbg3.py",
    "modules/tests/utils/core/test_core_colour.py",
    "modules/tests/utils/core/test_core_plane.py",
    "modules/tests/utils/core/test_core_viterbi.py",
    "modules/tests/utils/core/test_core_workers.py",
    "modules/tests/utils/core/test_core_standalone.py",
    "modules/tests/utils/test_allowed_url.py",
    "modules/tests/utils/test_wd14_torch.py",
    "modules/tests/helpers/test_generated_preview.py",
    "modules/tests/helpers/test_chart_dataset.py",
    "modules/tests/helpers/test_process_and_save_image_contract.py",
    "modules/tests/helpers/test_parallel_list_contract.py",
    "modules/tests/helpers/test_safe_send_sync_ownership.py",
    # Interactive editor ownership and fail-closed recovery.
    "modules/tests/api/test_edit_dataset_recovery.py",
    "modules/tests/api/test_image_editor_process_ownership.py",
    "modules/tests/api/test_image_upload.py",
    # Public metadata/widget declarations plus high-risk production behavior.
    "modules/tests/test_frontend_widget_registry.py",
    "modules/tests/nodes/test_output_metadata_contract.py",
    "modules/tests/nodes/configuration/test_civitai_metadata_setup_contract.py",
    "modules/tests/nodes/configuration/test_load_clipseg_model.py",
    "modules/tests/nodes/configuration/test_load_lora_tags.py",
    "modules/tests/nodes/configuration/test_load_wd14_model.py",
    "modules/tests/nodes/filters/test_bloom_contract.py",
    "modules/tests/nodes/filters/test_filter_bhwc_contract.py",
    "modules/tests/nodes/filters/test_inpaint_list_contract.py",
    "modules/tests/nodes/filters/test_moved_filters_contract.py",
    "modules/tests/nodes/filters/test_processor_rgba_contract.py",
    "modules/tests/nodes/filters/test_vibrance.py",
    "modules/tests/nodes/image/test_alpha_filter_contracts.py",
    "modules/tests/nodes/image/test_image_to_svg_list_contract.py",
    "modules/tests/nodes/image/test_multiple_image_resize_contract.py",
    "modules/tests/nodes/image/test_resize_list_contracts.py",
    "modules/tests/nodes/image/test_select_settled_image_frame.py",
    "modules/tests/nodes/image/test_clean_loop_cutout.py",
    "modules/tests/nodes/image/test_select_loop_segment.py",
    "modules/tests/nodes/image/test_seamless_tile.py",
    "modules/tests/nodes/image/test_iso_diamond_tiles.py",
    "modules/tests/nodes/image/test_tiled_super_res_contract.py",
    "modules/tests/nodes/image/test_view_svgs_contract.py",
    "modules/tests/nodes/image/test_compare_images.py",
    "modules/tests/nodes/image/test_create_mask.py",
    "modules/tests/nodes/image/test_empty_image.py",
    "modules/tests/nodes/image/test_image_grid.py",
    "modules/tests/nodes/image/test_animated_grid.py",
    "modules/tests/nodes/image/test_image_list.py",
    "modules/tests/nodes/image/test_normalize_sprite_batch.py",
    "modules/tests/nodes/image/test_palette_map.py",
    "modules/tests/nodes/image/test_pixeloe_pixelize.py",
    "modules/tests/nodes/image/test_periodic_image_batch_sampler.py",
    "modules/tests/nodes/image/test_side_by_side.py",
    "modules/tests/nodes/image/test_icon_framer.py",
    "modules/tests/nodes/io/test_load_metadata_contract.py",
    "modules/tests/nodes/io/test_apply_texture_to_glb.py",
    "modules/tests/nodes/io/test_scale_glb_nodes.py",
    "modules/tests/nodes/test_load_images_identity.py",
    "modules/tests/nodes/io/test_load_images_fresh.py",
    "modules/tests/nodes/test_editor_image_entries.py",
    "modules/tests/nodes/io/test_save_audio.py",
    "modules/tests/nodes/io/test_save_image_for_civitai_contract.py",
    "modules/tests/nodes/io/test_text_savers.py",
    "modules/tests/nodes/io/test_youtube_reference.py",
    "modules/tests/nodes/json/test_set_value_in_json_contract.py",
    "modules/tests/nodes/json/test_get_key_from_json_by_index.py",
    "modules/tests/nodes/json/test_get_random_key_from_json.py",
    "modules/tests/nodes/json/test_get_value_from_json.py",
    "modules/tests/nodes/json/test_reorder_json_keys.py",
    "modules/tests/nodes/json/test_string_to_json_contract.py",
    "modules/tests/nodes/llm/test_gemini_node.py",
    "modules/tests/nodes/llm/test_h3_prompt_maker.py",
    "modules/tests/nodes/llm/test_image_classifier_response_contract.py",
    "modules/tests/nodes/llm/test_local_chat_completions.py",
    "modules/tests/nodes/llm/test_lm_studio_auth.py",
    "modules/tests/nodes/llm/test_lm_studio_models.py",
    "modules/tests/utils/helpers/llm/test_h3_prompt_skill.py",
    "modules/tests/nodes/llm/test_multimodal_payload_contract.py",
    "modules/tests/nodes/llm/test_openai_node.py",
    "modules/tests/nodes/llm/test_stability_schema.py",
    "modules/tests/nodes/logic/test_extract_prompt_from_lora_tag_contract.py",
    "modules/tests/nodes/logic/test_math_operation.py",
    "modules/tests/nodes/logic/test_sort_tags.py",
    "modules/tests/nodes/logic/test_switch_tensor_contract.py",
    "modules/tests/nodes/primitives/test_something_2_number.py",
    "modules/tests/nodes/primitives/test_something_2_string_contract.py",
    "modules/tests/nodes/regions/test_region_mask.py",
    "modules/tests/nodes/regions/test_image_regions.py",
    "modules/tests/nodes/regions/test_image_layers.py",
    "modules/tests/nodes/regions/test_text_region_masks.py",
    "modules/tests/nodes/regions/test_face_align.py",
    "modules/tests/nodes/regions/test_face_zones.py",
    "modules/tests/nodes/analytics/test_region_color_stats.py",
    "modules/tests/nodes/analytics/test_region_feature_similarity.py",
    "modules/tests/nodes/analytics/test_vision_patch_encode.py",
    # Readers: they measure renders, and Patch probe learns from encoded patches.
    "modules/tests/nodes/analytics/test_color_analysis.py",
    "modules/tests/nodes/analytics/test_image_diff.py",
    "modules/tests/nodes/analytics/test_image_histogram.py",
    "modules/tests/nodes/analytics/test_image_rating.py",
    "modules/tests/nodes/analytics/test_patch_probe.py",
    "modules/tests/nodes/analytics/test_plot_chart.py",
    "modules/tests/nodes/analytics/test_region_measure.py",
    "modules/tests/nodes/analytics/test_tone_reading.py",
    # Speech, with every model stubbed at its loading boundary.
    "modules/tests/nodes/speech/test_speech_nodes.py",
    # Motion capture, its formats, grounding and retargeting.
    "modules/tests/nodes/motion/test_motion_format.py",
    "modules/tests/nodes/motion/test_motion_grounding.py",
    "modules/tests/nodes/motion/test_motion_retarget_core.py",
    "modules/tests/nodes/motion/test_motion_to_video.py",
    "modules/tests/nodes/motion/test_retarget_glb.py",
    "modules/tests/nodes/motion/test_retarget_motion.py",
    "modules/tests/nodes/motion/test_retarget_smplx.py",
    "modules/tests/nodes/motion/test_video_to_motion.py",
    "modules/tests/nodes/texture/test_edge_padding.py",
    "modules/tests/nodes/texture/test_masked_lab_grade.py",
    "modules/tests/nodes/texture/test_detail_transfer.py",
    "modules/tests/nodes/texture/test_normal_map_repack.py",
    "modules/tests/test_titanic_texture_fixture.py",
    "modules/tests/nodes/io/test_png_stored_values.py",
    "modules/tests/test_titanic_png_fixture.py",
    "modules/tests/test_titanic_motion_fixture.py",
    "modules/tests/test_titanic_readers_fixture.py",
    "modules/tests/test_titanic_sprite_fixture.py",
    "modules/tests/test_titanic_animated_grid_fixture.py",
    "modules/tests/test_titanic_transcribe_fixture.py",
    "modules/tests/test_titanic_append.py",
    "modules/tests/nodes/seeds/test_sequential_seeds_generator_contract.py",
    "modules/tests/nodes/seeds/test_urandom_seed_generator_contract.py",
    "modules/tests/nodes/selector/test_combo_transport_contract.py",
    "modules/tests/nodes/selector/test_selector_contract.py",
    "modules/tests/nodes/visual_novel/test_headless_import.py",
    "modules/tests/helpers/test_numpy_to_svg_palette.py",
    # Release metadata, note generation, and publication workflow contracts.
    "modules/tests/test_generate_release_notes.py",
    "modules/tests/test_release_metadata.py",
    "modules/tests/test_release_workflows.py",
    "modules/tests/test_registry_archive.py",
    "modules/tests/test_outbound_requests.py",
    "modules/tests/test_quick_start.py",
    # Paths stay inside the folders LF Nodes may touch (allowed_path), nodes and routes alike.
    "modules/tests/helpers/test_allowed_path.py",
    "modules/tests/helpers/test_resolve_input_directory.py",
    "modules/tests/api/test_analytics_paths.py",
    "modules/tests/api/test_backup_paths.py",
    "modules/tests/api/test_image_paths.py",
    "modules/tests/api/test_json_paths.py",
    "modules/tests/api/test_metadata_paths.py",
    "modules/tests/nodes/analytics/test_update_usage_statistics.py",
    "modules/tests/nodes/io/test_path_inputs.py",
    "modules/tests/nodes/regions/test_detect_regions_paths.py",
    "modules/tests/test_titanic_cpu_fixture.py",
)

# These established suites install broader legacy import doubles while pytest
# collects them.  Each is still a production behavior contract, but a separate
# inert-host process prevents one suite's doubles from leaking into another.
ISOLATED_BEHAVIOR_TESTS: tuple[tuple[str, ...], ...] = (
    (
        "modules/workflow_runner/tests/test_stable_audio_3_sfx_workflow.py",
        "modules/workflow_runner/tests/test_workflow_hero_assets.py",
        "modules/workflow_runner/tests/test_workflow_card_presentation.py",
    ),
    ("modules/workflow_runner/tests/test_minimax_h3_prompt_composer.py",),
    ("modules/workflow_runner/tests/test_minimax_h3_prompt_maker_workflow.py",),
    (
        "modules/workflow_runner/tests/test_cardinal_turnaround_workflow.py",
        "modules/workflow_runner/tests/test_sprite_loop_cut_workflow.py",
    ),
    (
        "modules/workflow_runner/tests/test_minimax_h3_workflows.py",
        "modules/workflow_runner/tests/test_minimax_h3_profiles.py",
        "modules/workflow_runner/tests/test_minimax_h3_hd.py",
    ),
    ("modules/workflow_runner/tests/test_minimax_h3_prompt_video.py",),
    ("modules/workflow_runner/tests/test_h3_pose_shoot_orchestra.py",),
    ("modules/workflow_runner/tests/test_caption_image_vision_workflow.py",),
    ("modules/workflow_runner/tests/test_video_to_mocap_workflow.py",),
    (
        "modules/workflow_runner/tests/test_h3_video_orchestra.py",
        "modules/workflow_runner/tests/test_orchestration_workflows.py",
    ),
    (
        "modules/workflow_runner/tests/test_sequence_text_binding.py",
        "modules/workflow_runner/tests/test_sequence_dynamic_stages.py",
        "modules/workflow_runner/tests/test_sequence_runtime.py",
        "modules/workflow_runner/tests/test_sequence_store_sqlite.py",
        "modules/workflow_runner/tests/test_workflow_sequences.py",
    ),
    (
        "modules/workflow_runner/tests/test_workflow_readiness.py",
        "modules/workflow_runner/tests/test_executor_model_requirements.py",
    ),
    ("modules/tests/nodes/io/test_save_dds.py",),
    ("modules/workflow_runner/tests/test_texture_edge_padding_workflow.py",),
    ("modules/tests/nodes/io/test_save_json.py",),
    ("modules/tests/nodes/io/test_register_output_file.py",),
    ("modules/tests/nodes/visual_novel/test_visual_novel.py",),
)


def all_behavior_tests() -> tuple[str, ...]:
    """Return every behavior path in deterministic execution order."""

    return BEHAVIOR_TESTS + tuple(
        path
        for group in ISOLATED_BEHAVIOR_TESTS
        for path in group
    )


def build_commands(python: str = sys.executable, after_suite: bool = False) -> tuple[tuple[str, ...], ...]:
    """Return the exact, reusable CI command sequence.

    ``after_suite`` leaves out every test file under ``modules`` and ``tests``.
    """

    behavior = tuple(
        path for path in BEHAVIOR_TESTS
        if not (after_suite and path.startswith(("modules/", "tests/")))
    )
    commands = (
        (python, "-m", "compileall", "-q", "modules", "scripts", "tests"),
        (python, "-I", str(QUALITY_ROOT / "check_node_contracts.py")),
        (
            python,
            "-I",
            "-m",
            "unittest",
            "discover",
            "-s",
            "scripts/quality/tests",
            "-p",
            "test_*.py",
        ),
        (
            python,
            "-I",
            str(QUALITY_ROOT / "run_pytests.py"),
            "-q",
            *behavior,
        ),
    )
    if after_suite:
        return commands
    isolated_commands = tuple(
        (
            python,
            "-I",
            str(QUALITY_ROOT / "run_pytests.py"),
            "-q",
            *group,
        )
        for group in ISOLATED_BEHAVIOR_TESTS
    )
    return commands + isolated_commands


def _run(command: Sequence[str]) -> None:
    printable = subprocess.list2cmdline(list(command))
    print(f"+ {printable}", flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main(arguments: Sequence[str] = ()) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--after-suite", action="store_true",
                        help="without the test files under modules and tests, for a caller that has just run them all")
    after_suite = parser.parse_args(arguments).after_suite
    missing = [path for path in all_behavior_tests() if not (ROOT / path).is_file()]
    if missing:
        raise SystemExit(
            "CPU contract manifest references missing tests:\n- "
            + "\n- ".join(missing)
        )

    for command in build_commands(after_suite=after_suite):
        _run(command)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
