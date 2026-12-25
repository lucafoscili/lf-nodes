"""What is said in every recording of a folder: Whisper's transcript of each, its model loaded once for them all, and
how each moves (its prosody: pitch median, range and spread, loudness range, voiced share)."""

import itertools
import os
from contextlib import nullcontext
from pathlib import Path

from comfy_api.latest import io

from . import CATEGORY
from ._inputs import heard_language, recognizer
from ...utils.constants import Input
from ...utils.helpers.comfy import ProgressSteps, allowed_files, allowed_path
from ...utils.helpers.speech import models, prosody
from ...utils.helpers.speech.audio import read_file
from ...utils.node import JSON, lf_schema, show, ui_widget

RECEIPT_SCHEMA = "lf.speech_transcribe.receipt.v1"
EXTENSIONS = (".wav", ".flac", ".ogg")


def recordings_in(directory: str, subdir: bool) -> tuple[Path, list[Path]]:
    """The folder named (relative to ComfyUI's input, or absolute) and its recordings, in name order; refused when it
    is outside the folders LF Nodes may read, is no folder or holds none. A recording or subfolder linked out of those
    folders is not one of them (allowed_files)."""
    root = allowed_path(str(directory or ""), what="dir")
    if not root.is_dir():
        raise ValueError(f"dir {directory!r} is not a folder.")
    found = sorted(path for path in allowed_files(root, recursive=subdir) if path.suffix.lower() in EXTENSIONS)
    if not found:
        raise ValueError(f"{root} holds no recording ({', '.join(EXTENSIONS)}).")
    return root, found


class LF_SpeechTranscribe(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SpeechTranscribe", "Speech transcribe", CATEGORY,
            inputs=[
                io.String.Input("dir", default="", tooltip="The folder of recordings: relative to ComfyUI's input folder, or an absolute path inside ComfyUI's input, output, temp, user or model folders or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py."),
                io.Boolean.Input("subdir", default=False, tooltip="Also the recordings in its subfolders."),
                heard_language(),
                io.Boolean.Input("with_prosody", default=True, tooltip="Also read each recording's pitch and loudness."),
                *recognizer(),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                io.String.Output(display_name="transcripts",
                                 tooltip="Each recording's transcript, one line each, in the folder's name order."),
                JSON.Output(display_name="receipt",
                            tooltip="Each recording's file (relative to the folder), length, transcript and prosody, "
                                    "with the model, revision and timings that made them."),
            ],
        )

    @classmethod
    def execute(cls, dir, subdir, language, with_prosody, asr_model, asr_revision, **_) -> io.NodeOutput:
        if with_prosody:
            prosody.require()
        asr_revision = models.revision_of(models.RECOGNIZERS, asr_model, asr_revision)
        root, files = recordings_in(dir, bool(subdir))
        # One step per recording heard, and one more per recording's prosody collected; ComfyUI's interrupt is heard
        # before each. Prosody (librosa's pyin on the CPU: 18 minutes after Whisper's 14 for 2,237 lines on 8 December
        # 2026) is read by worker processes from the start, while Whisper hears on the GPU.
        steps = ProgressSteps(len(files) * (2 if with_prosody else 1))
        read_back = []

        def each():
            for path in steps.each(files):
                waveform, rate = read_file(path)
                read_back.append((path, waveform.numel() / rate))
                yield waveform, rate

        with prosody.readings(files) if with_prosody else nullcontext(itertools.repeat(None)) as readers:
            heard, timing = models.transcribe_many(each(), repo=asr_model, revision=asr_revision,
                                                   language=(language or "").strip())
            recordings, readings, rows = [], iter(readers), zip(read_back, heard)
            for (path, seconds), transcript in (steps.each(rows) if with_prosody else rows):
                recordings.append({"file": path.relative_to(root).as_posix(), "seconds": round(seconds, 3),
                                   "transcript": transcript, "prosody": next(readings)})
        receipt = {"schema": RECEIPT_SCHEMA, "dir": os.fspath(root), "asr_model": asr_model,
                   "asr_revision": asr_revision, "language": (language or "").strip() or None,
                   "asr_seconds": timing["seconds"], "recordings": recordings}
        payload = {"receipt": receipt, "dataset": {"nodes": [
            {"id": str(index), "value": f"{each['file']}: {each['transcript']}"} for index, each in enumerate(recordings)]}}
        return io.NodeOutput("\n".join(each["transcript"] for each in recordings), receipt, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_SpeechTranscribe": LF_SpeechTranscribe}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_SpeechTranscribe": "Speech transcribe"}
