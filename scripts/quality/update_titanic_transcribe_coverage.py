#!/usr/bin/env python3
"""Append the speech transcriber's specimen to the canonical Titanic workflow.

Run from any directory: python -I scripts/quality/update_titanic_transcribe_coverage.py
Use --check to inspect reproducibility without writing. The maintainer's user
workflow is never read or written. Existing canonical nodes/links keep their IDs.

Speech transcribe reads the pinned folder of two generated lines
(``fixtures/titanic-speech``, bound by absolute path at run time) with LF's
pinned Whisper, and a JSON display shows its receipt.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import titanic_append as titanic  # noqa: E402

START_NODE = 721
START_LINK = 1385
GROUP_ID = 34
ORDER = 481
FOLDER = "scripts/quality/fixtures/titanic-speech"
RECORDINGS = ("line-1.wav", "line-2.wav")
LINE = "The morning train was late, so we walked along the river instead."
RECOGNIZER = ("openai/whisper-large-v3-turbo", "41f01f3fe87f28c78e2fbf8b568835947dd65ed9")

CASE = {
    "id": "model.speech-transcribe",
    "title": "Speech transcribe hears both pinned lines, the first word for word",
    "resourceClass": "gpu",
    "targets": [722],
    "timeoutSeconds": 900,
    "bindings": {"fixtureSpeechSourceNodeIds": [721]},
    "execution": {"requiredNodeIds": [721], "forbiddenCachedNodeIds": [721]},
    "expect": {
        "721": {"minimumLivePreviewCount": len(RECORDINGS),
                "requiredNamedValues": {"schema": "lf.speech_transcribe.receipt.v1", "transcript": LINE}},
    },
}


def add_specimen(workflow):
    specimen = titanic.Specimen("Transcribe", START_NODE, START_LINK, ORDER)
    x0, y0 = 19300, 6900
    specimen.node(721, "LF_SpeechTranscribe", x0, y0,
                  [("dir", "STRING"), ("subdir", "BOOLEAN"), ("language", "STRING"), ("with_prosody", "BOOLEAN"),
                   ("asr_model", "COMBO"), ("asr_revision", "STRING"), ("ui_widget", "LF_TREE")],
                  (("transcripts", "STRING", False), ("receipt", "JSON", False)),
                  {"dir": FOLDER, "subdir": False, "language": "english", "with_prosody": True,
                   "asr_model": RECOGNIZER[0], "asr_revision": RECOGNIZER[1], "ui_widget": {}},
                  "The pinned lines, heard · GPU")
    specimen.node(722, "LF_DisplayJSON", x0 + 600, y0, [("json_input", "JSON"), ("ui_widget", "LF_CODE")],
                  (("json", "JSON", False),), {"ui_widget": ""}, "Speech transcribe receipt")
    specimen.connect(workflow, 721, 1, 722, "json_input")
    return specimen.append(workflow, specimen.group(
        GROUP_ID, "Pinned lines transcribed - model + GPU coverage", (721, 722), "#3f789e"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    workflow = add_specimen(titanic.read_workflow())
    workflow_bytes = titanic.canonical_bytes(workflow)
    manifest = titanic.MANIFEST_PATH.read_text(encoding="utf-8")
    recordings = {name: (titanic.ROOT / FOLDER / name).read_bytes() for name in RECORDINGS}
    manifest = titanic.pin_fixtures(titanic.set_counts(manifest, workflow, workflow_bytes), FOLDER, recordings)
    manifest = titanic.upsert_cases(manifest, [CASE])
    titanic.check_or_write({titanic.WORKFLOW_PATH: workflow_bytes, titanic.MANIFEST_PATH: manifest.encode()},
                           options.check, "Transcribe")
    print(f"Transcribe fixture {'checked' if options.check else 'updated'}: {len(workflow['nodes'])} nodes, "
          f"{len(workflow['links'])} links")


if __name__ == "__main__":
    main()
