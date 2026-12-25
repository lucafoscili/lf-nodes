from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_visual_novel_compiler_runs_without_host_or_provider_imports() -> None:
    repository_root = Path(__file__).resolve().parents[4]
    command = (
        "import sys; "
        "blocked = {'folder_paths', 'onnxruntime', 'cv2', 'torch'}; "
        "assert blocked.isdisjoint(sys.modules); "
        "from modules.nodes.visual_novel.core import compile_graph, normalize_state; "
        "normalize_state({'schema': 'lf.vn.state.v1', 'fixtureId': 'fixture.test', "
        "'values': {}, 'appliedEffectIds': []}); "
        "_, report = compile_graph(graph={}, workflow_id='', entry_scene_id=''); "
        "assert report['status'] == 'blocked'; "
        "assert blocked.isdisjoint(sys.modules)"
    )

    completed = subprocess.run(
        [sys.executable, "-B", "-c", command],
        cwd=repository_root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr or completed.stdout
