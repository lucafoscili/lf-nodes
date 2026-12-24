"""Static contract tests for the shared CPU CI gate."""

from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
RUNNER_PATH = ROOT / "scripts" / "quality" / "run_ci_contracts.py"
REQUIREMENTS_PATH = ROOT / "scripts" / "quality" / "requirements-ci-cpu.txt"
WORKFLOW_PATHS = (
    ROOT / ".github" / "workflows" / "nodes-count.yaml",
    ROOT / ".github" / "workflows" / "publish.yml",
)
# Every test file under these roots is a node, helper or release contract, and runs in CI.
CONTRACT_TEST_ROOTS = ("modules/tests", "tests")


def _load_runner():
    spec = importlib.util.spec_from_file_location("lf_run_ci_contracts", RUNNER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load run_ci_contracts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CpuContractGateTests(unittest.TestCase):
    def test_manifest_paths_exist_and_cover_each_high_risk_cohort(self) -> None:
        runner = _load_runner()

        all_tests = runner.all_behavior_tests()
        self.assertEqual(len(all_tests), len(set(all_tests)))
        self.assertTrue(
            all((ROOT / relative_path).is_file() for relative_path in all_tests)
        )

        manifest = "\n".join(all_tests)
        for required_fragment in (
            "normalization_contracts",
            "vae_list_contracts",
            "safe_send_sync_contract",
            "progressive_preview_event_contract",
            "durable_final_preview_history",
            "test_generated_preview",
            "test_numpy_to_svg_palette",
            "test_inpaint_list_contract",
            "test_load_clipseg_model",
            "test_select_settled_image_frame",
            "test_select_loop_segment",
            "test_seamless_tile",
            "test_iso_diamond_tiles",
            "test_get_key_from_json_by_index",
            "test_save_audio",
            "test_apply_texture_to_glb",
            "test_scale_glb_nodes",
            "test_image_regions",
            "test_image_layers",
            "test_load_images_identity",
            "test_editor_image_entries",
            "test_processor_rgba_contract",
            "test_titanic_cpu_fixture",
            "test_stable_audio_3_sfx_workflow",
            "test_workflow_hero_assets",
            "test_workflow_card_presentation",
            "test_image_classifier_response_contract",
            "test_h3_prompt_maker",
            "test_local_chat_completions",
            "test_lm_studio_auth",
            "test_lm_studio_models",
            "test_h3_prompt_skill",
            "test_multimodal_payload_contract",
            "test_minimax_h3_prompt_composer",
            "test_minimax_h3_prompt_maker_workflow",
            "test_minimax_h3_hd",
            "test_minimax_h3_prompt_video",
            "test_h3_video_orchestra",
            "test_h3_pose_shoot_orchestra",
            "test_caption_image_vision_workflow",
            "test_video_to_mocap_workflow",
            "test_orchestration_workflows",
            "test_sequence_text_binding",
            "test_sequence_dynamic_stages",
            "test_sequence_runtime",
            "test_sequence_store_sqlite",
            "test_workflow_sequences",
            "test_workflow_readiness",
            "test_executor_model_requirements",
            "test_stability_schema",
            "test_extract_prompt_from_lora_tag_contract",
            "test_switch_tensor_contract",
            "test_save_dds",
            "test_save_json",
            "test_register_output_file",
            "test_visual_novel",
            "test_generate_release_notes",
            "test_release_metadata",
            "test_release_workflows",
        ):
            self.assertIn(required_fragment, manifest)

        commands = runner.build_commands("python-test")
        pytest_commands = commands[3:]
        pytest_command = pytest_commands[0]
        self.assertEqual(
            pytest_command[:4],
            (
                "python-test",
                "-I",
                str(runner.QUALITY_ROOT / "run_pytests.py"),
                "-q",
            ),
        )
        self.assertIn("scripts/quality/fixtures/host_boundary_probe.py", pytest_command)
        self.assertTrue(
            all(command[:4] == pytest_command[:4] for command in pytest_commands)
        )
        executed_tests = tuple(
            path
            for command in pytest_commands
            for path in command[4:]
        )
        self.assertEqual(executed_tests, all_tests)

    def test_after_the_whole_suite_only_the_checks_it_does_not_hold_run(self) -> None:
        runner = _load_runner()
        whole = runner.build_commands("python-test")
        after = runner.build_commands("python-test", after_suite=True)
        self.assertEqual(after[:3], whole[:3])
        self.assertEqual([command[4:] for command in after[3:]], [("scripts/quality/fixtures/host_boundary_probe.py",)])

    def test_every_node_and_helper_test_file_runs_in_ci(self) -> None:
        runner = _load_runner()
        listed = set(runner.all_behavior_tests())
        present = sorted(
            path.relative_to(ROOT).as_posix()
            for root in CONTRACT_TEST_ROOTS
            for path in (ROOT / root).rglob("test_*.py")
        )
        missing = [path for path in present if path not in listed]
        self.assertEqual(
            missing,
            [],
            "test files CI never runs; add each to run_ci_contracts.py's manifest",
        )

    def test_cpu_requirements_are_exactly_pinned(self) -> None:
        requirements = [
            line.strip()
            for line in REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "--"))
        ]

        self.assertTrue(requirements)
        self.assertTrue(
            all(re.fullmatch(r"[A-Za-z0-9_.-]+==[^\s]+", item) for item in requirements)
        )
        self.assertIn("torch==2.7.0+cpu", requirements)
        self.assertIn("av==17.0.1", requirements)
        self.assertIn("svgwrite==1.4.3", requirements)
        self.assertIn("vtracer==0.6.15", requirements)
        self.assertIn("pytest==9.1.1", requirements)
        self.assertIn("pytest-asyncio==1.4.0", requirements)
        self.assertIn("aiosqlite==0.22.1", requirements)
        self.assertIn("anyio==4.14.2", requirements)
        self.assertIn("torchvision==0.22.0+cpu", requirements)
        self.assertIn("onnxruntime==1.22.0", requirements)
        self.assertIn("opencv-python-headless==4.8.0.76", requirements)
        # Plot chart draws with matplotlib; Speech match reads prosody with librosa.
        self.assertIn("matplotlib==3.10.9", requirements)
        self.assertIn("librosa==0.11.0", requirements)
        # Speech transcribe resamples with torchaudio; PixelOE reads Lab through kornia when it is installed.
        self.assertIn("torchaudio==2.7.0+cpu", requirements)
        self.assertIn("kornia==0.8.3", requirements)
        self.assertNotIn("opencv-python==4.8.0.76", requirements)

    def test_release_workflows_reuse_the_same_cpu_gate(self) -> None:
        for workflow_path in WORKFLOW_PATHS:
            workflow = workflow_path.read_text(encoding="utf-8")
            with self.subTest(workflow=workflow_path.name):
                self.assertIn("actions/setup-python@v5", workflow)
                self.assertEqual(
                    workflow.count("scripts/quality/requirements-ci-cpu.txt"),
                    2,
                )
                # PixelOE comes from its own pin without its dependencies: its opencv-python would
                # shadow the headless build, and its slang backend is optional (the torch one runs).
                self.assertEqual(
                    workflow.count("python -m pip install --disable-pip-version-check --no-deps -r requirements-pixeloe.txt"),
                    1,
                )
                self.assertEqual(
                    workflow.count("python -I scripts/quality/run_ci_contracts.py"),
                    1,
                )
                # The Titanic append checks reproduce the sanitizer's bytes with Node.
                self.assertLess(
                    workflow.index("actions/setup-node@v4"),
                    workflow.index("python -I scripts/quality/run_ci_contracts.py"),
                )


if __name__ == "__main__":
    unittest.main()
