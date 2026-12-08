"""What is said in every recording of a folder: Whisper's transcript of each, its model loaded once for them all, and
how each moves (its prosody: pitch median, range and spread, loudness range, voiced share)."""

import os
from pathlib import Path

import torch

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import ProgressSteps, allowed_files, allowed_path, safe_send_sync
from ...utils.helpers.speech import models, prosody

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


def read(path: Path) -> tuple[torch.Tensor, int]:
    """One recording as a 1-D float32 waveform (its channels averaged) and its rate."""
    import soundfile

    samples, rate = soundfile.read(str(path), dtype="float32", always_2d=True)
    if samples.shape[0] == 0:
        raise ValueError(f"{path} holds no samples.")
    return torch.from_numpy(samples).mean(dim=1), rate


class LF_SpeechTranscribe:
    @classmethod
    def INPUT_TYPES(cls):
        recognizers = list(models.RECOGNIZERS)
        return {
            "required": {
                "dir": (Input.STRING, {"default": "", "tooltip": "The folder of recordings: relative to ComfyUI's input folder, or an absolute path inside ComfyUI's input, output, temp, user or model folders or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py."}),
                "subdir": (Input.BOOLEAN, {"default": False, "tooltip": "Also the recordings in its subfolders."}),
                "language": (Input.STRING, {"default": "english",
                                            "tooltip": "The language Whisper transcribes; empty lets it detect one."}),
                "with_prosody": (Input.BOOLEAN, {"default": True,
                                                 "tooltip": "Also read each recording's pitch and loudness."}),
                "asr_model": (recognizers, {"default": recognizers[0], "tooltip": "The speech recognition model."}),
                "asr_revision": (Input.STRING, {"default": models.RECOGNIZERS[recognizers[0]]}),
            },
            "optional": {"ui_widget": (Input.LF_TREE, {"default": {}})},
            "hidden": {"node_id": "UNIQUE_ID"},
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    RETURN_TYPES = (Input.STRING, Input.JSON)
    RETURN_NAMES = ("transcripts", "receipt")
    OUTPUT_TOOLTIPS = (
        "Each recording's transcript, one line each, in the folder's name order.",
        "Each recording's file (relative to the folder), length, transcript and prosody, with the model, revision and "
        "timings that made them.",
    )

    def on_exec(self, dir, subdir, language, with_prosody, asr_model, asr_revision, **kwargs):
        if with_prosody:
            prosody.require()
        asr_revision = models.revision_of(models.RECOGNIZERS, asr_model, asr_revision)
        root, files = recordings_in(dir, bool(subdir))
        # One step per recording heard, and one more per recording's prosody read (librosa's pyin on the CPU: 4
        # December 2026, 71 of 85 minutes for 2,237 lines, 18 with its decode sparse); ComfyUI's interrupt is heard
        # before each.
        steps = ProgressSteps(len(files) * (2 if with_prosody else 1))
        read_back = []

        def each():
            for path in steps.each(files):
                waveform, rate = read(path)
                read_back.append((path, waveform, rate))
                yield waveform, rate

        heard, timing = models.transcribe_many(each(), repo=asr_model, revision=asr_revision,
                                               language=(language or "").strip())
        recordings = []
        pairs = zip(read_back, heard)
        for (path, waveform, rate), transcript in (steps.each(pairs) if with_prosody else pairs):
            recordings.append({"file": path.relative_to(root).as_posix(), "seconds": round(waveform.numel() / rate, 3),
                               "transcript": transcript,
                               "prosody": prosody.prosody(waveform, rate) if with_prosody else None})
        receipt = {"schema": RECEIPT_SCHEMA, "dir": os.fspath(root), "asr_model": asr_model,
                   "asr_revision": asr_revision, "language": (language or "").strip() or None,
                   "asr_seconds": timing["seconds"], "recordings": recordings}
        payload = {"receipt": receipt, "dataset": {"nodes": [
            {"id": str(index), "value": f"{each['file']}: {each['transcript']}"} for index, each in enumerate(recordings)]}}
        safe_send_sync("speechtranscribe", payload, kwargs.get("node_id"))
        return {"ui": {"lf_output": [payload]},
                "result": ("\n".join(each["transcript"] for each in recordings), receipt)}


NODE_CLASS_MAPPINGS = {"LF_SpeechTranscribe": LF_SpeechTranscribe}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_SpeechTranscribe": "Speech transcribe"}
