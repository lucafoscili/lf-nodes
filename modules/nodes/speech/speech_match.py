"""How close a recording is to a voice and to its text: the cosine of the two voices' speaker embeddings (WavLM), and
the word error rate of what Whisper hears against the text it should say; and how the recording moves, its pitch and
loudness ranges (its prosody, in the receipt)."""

from comfy_api.latest import io

from . import CATEGORY
from ._inputs import heard_language, pinned_model, recognizer
from ...utils.constants import Input
from ...utils.helpers.speech import models, prosody
from ...utils.helpers.speech.audio import mono, seconds
from ...utils.helpers.speech.text import word_error_rate
from ...utils.node import JSON, lf_schema, show, ui_widget

RECEIPT_SCHEMA = "lf.speech_match.receipt.v1"


class LF_SpeechMatch(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SpeechMatch", "Speech match", CATEGORY,
            inputs=[
                io.Audio.Input("audio", tooltip="The recording to measure."),
                io.Audio.Input("reference_audio", tooltip="A recording of the voice it should be."),
                io.String.Input("expected_text", multiline=True, default="", tooltip="What the recording should say."),
                heard_language(),
                *pinned_model("speaker_model", "speaker_revision", models.SPEAKER_ENCODERS,
                              "The speaker embedding model."),
                *recognizer(),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                io.Float.Output(display_name="speaker_similarity",
                                tooltip="Cosine of the two recordings' speaker embeddings: 1 is the same voice."),
                io.String.Output(display_name="transcript", tooltip="What the speech recognition model heard."),
                io.Float.Output(display_name="word_error_rate",
                                tooltip="Word edits from the expected text to the transcript, per expected word: 0 is "
                                        "every word said."),
                JSON.Output(display_name="receipt",
                            tooltip="Both measures with the models, revisions, lengths and timings that made them, and "
                                    "the recording's prosody: its pitch median, range and spread, its loudness range "
                                    "and its voiced share."),
            ],
        )

    @classmethod
    def execute(cls, audio, reference_audio, expected_text, language, speaker_model, speaker_revision, asr_model,
                asr_revision, **_) -> io.NodeOutput:
        if not isinstance(expected_text, str) or not expected_text.strip():
            raise ValueError("expected_text is empty: there is no text to measure the recording against.")
        prosody.require()
        speaker_revision = models.revision_of(models.SPEAKER_ENCODERS, speaker_model, speaker_revision)
        asr_revision = models.revision_of(models.RECOGNIZERS, asr_model, asr_revision)
        heard, heard_rate = mono(audio, name="audio")
        voice, voice_rate = mono(reference_audio, name="reference_audio")
        similarity, speaker_timing = models.speaker_similarity(heard, heard_rate, voice, voice_rate,
                                                               repo=speaker_model, revision=speaker_revision)
        transcript, asr_timing = models.transcribe(heard, heard_rate, repo=asr_model, revision=asr_revision,
                                                   language=(language or "").strip())
        error_rate = word_error_rate(expected_text, transcript)
        receipt = {
            "schema": RECEIPT_SCHEMA, "speaker_similarity": similarity, "transcript": transcript,
            "expected_text": expected_text.strip(), "word_error_rate": error_rate,
            "speaker_model": speaker_model, "speaker_revision": speaker_revision,
            "asr_model": asr_model, "asr_revision": asr_revision, "language": (language or "").strip() or None,
            "seconds": seconds(heard, heard_rate), "reference_seconds": seconds(voice, voice_rate),
            "speaker_seconds": speaker_timing["seconds"], "asr_seconds": asr_timing["seconds"],
            "prosody": prosody.prosody(heard, heard_rate),
        }
        payload = {"receipt": receipt, "dataset": {"nodes": [{"id": str(index), "value": line}
                                                             for index, line in enumerate(_lines(receipt))]}}
        return io.NodeOutput(similarity, transcript, error_rate, receipt, ui=show(cls, payload))


def _lines(receipt: dict) -> list[str]:
    """The widget's reading: both measures, what was heard, and the delivery's numbers that were found."""
    reading = receipt["prosody"]
    lines = [f"Speaker similarity: {receipt['speaker_similarity']:.4f}",
             f"Word error rate: {receipt['word_error_rate']:.3f}", f"Heard: {receipt['transcript']}"]
    for key, title, unit in (("pitch_median_hz", "Pitch median", " Hz"),
                             ("pitch_range_semitones", "Pitch range", " semitones"),
                             ("pitch_spread_semitones", "Pitch spread", " semitones"),
                             ("energy_range_db", "Loudness range", " dB"), ("voiced_fraction", "Voiced share", "")):
        value = reading.get(key)
        lines.append(f"{title}: {value:g}{unit}" if value is not None else f"{title}: none (too little voice)")
    return lines


NODE_CLASS_MAPPINGS = {"LF_SpeechMatch": LF_SpeechMatch}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_SpeechMatch": "Speech match"}
