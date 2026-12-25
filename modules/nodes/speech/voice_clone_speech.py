"""Text to speech in a cloned or designed voice (OmniVoice): a reference recording and its transcript give the voice
to clone; without one, a few attributes describe the voice to design."""

from comfy_api.latest import io

from . import CATEGORY
from ._inputs import REVISION_TOOLTIP, pinned_model
from ...utils.constants import Input
from ...utils.helpers.speech import models
from ...utils.helpers.speech.audio import mono, seconds, to_audio
from ...utils.helpers.ui import cache_generated_audio
from ...utils.node import JSON, lf_schema, show, ui_widget

RECEIPT_SCHEMA = "lf.voice_clone_speech.receipt.v1"
# The decoding's schedule, at the model's own default: (default, lowest, highest, step, tooltip). Its sampling
# temperatures stay at the model's defaults: on a cloned voice they moved a reading no more than another seed did,
# while this shift livened one line on most seeds.
DECODING = {
    "t_shift": (0.1, 0.01, 1.0, 0.01, "Time-step shift of the decoding schedule: smaller dwells on the noisiest "
                                      "steps; higher can read a line livelier."),
}


class LF_VoiceCloneSpeech(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VoiceCloneSpeech", "Voice clone speech", CATEGORY,
            inputs=[
                io.String.Input("text", multiline=True, default="", tooltip="What the voice says."),
                *pinned_model("model", "revision", models.SPEAKERS, "The text-to-speech model.", REVISION_TOOLTIP),
                io.String.Input("language", default="English",
                                tooltip="The text's language (a name or a code); empty lets the model guess."),
                io.Int.Input("seed", default=0, min=0, max=2**32 - 1),
                io.Int.Input("num_step", default=32, min=4, max=128, tooltip="Iterative decoding steps."),
                io.Float.Input("guidance_scale", default=2.0, min=0.0, max=10.0, step=0.1,
                               tooltip="Classifier-free guidance toward the text and the voice."),
                io.Float.Input("speed", default=0.0, min=0.0, max=3.0, step=0.05,
                               tooltip="Speaking rate; 0 lets the model estimate it from the text."),
                io.Audio.Input("reference_audio", optional=True,
                               tooltip="One recording of the voice to clone (a few seconds)."),
                io.String.Input("reference_text", optional=True, multiline=True, default="",
                                tooltip="Exactly what the reference recording says."),
                io.String.Input("voice_design", optional=True, default="",
                                tooltip="Without a reference: comma-separated attributes of the voice to design (male, "
                                        "elderly, high pitch, american accent...)."),
                *(io.Float.Input(name, optional=True, default=default, min=low, max=high, step=step, tooltip=tip)
                  for name, (default, low, high, step, tip) in DECODING.items()),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Audio.Output(display_name="audio", tooltip="The speech, mono at the model's rate."),
                JSON.Output(display_name="receipt",
                            tooltip="What made it: model and revision, the mode (clone or design), the seed and "
                                    "settings, lengths and timings."),
            ],
        )

    @classmethod
    def execute(cls, text, model, revision, language, seed, num_step, guidance_scale, speed,
                reference_audio=None, reference_text="", voice_design="", **others) -> io.NodeOutput:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text is empty: there is nothing to say.")
        decoding = {}
        for name, (default, low, high, _, _) in DECODING.items():
            value = float(default if others.get(name) is None else others[name])
            if not low <= value <= high:
                raise ValueError(f"{name} must be from {low} to {high}, not {value}.")
            decoding[name] = value
        revision = models.revision_of(models.SPEAKERS, model, revision)
        design = (voice_design or "").strip()
        reference = None
        if reference_audio is not None:
            if design:
                raise ValueError("Give a reference recording or a voice design, not both.")
            if not (reference_text or "").strip():
                raise ValueError("reference_text is empty: the clone needs the reference recording's transcript.")
            reference = mono(reference_audio, name="reference_audio")
        elif not design:
            raise ValueError("Give a reference recording (with its transcript) to clone, or a voice design.")
        waveform, rate, timings = models.omnivoice_speak(
            text.strip(), revision=revision, language=(language or "").strip(), seed=int(seed), num_step=int(num_step),
            guidance_scale=float(guidance_scale), speed=float(speed), reference=reference,
            reference_text=(reference_text or "").strip(), design=design, **decoding)
        audio = to_audio(waveform, rate)
        receipt = {
            "schema": RECEIPT_SCHEMA, "model": model, "revision": revision,
            "mode": "clone" if reference is not None else "design", "text": text.strip(),
            "language": (language or "").strip() or None, "seed": int(seed), "num_step": int(num_step),
            "guidance_scale": float(guidance_scale), "speed": float(speed) or None, **decoding,
            "reference_seconds": seconds(*reference) if reference is not None else None,
            "voice_design": design or None, "sample_rate": rate,
            "seconds": seconds(audio["waveform"], rate), **timings,
        }
        payload = {"audio": [cache_generated_audio(audio, label=text.strip())], "receipt": receipt}
        return io.NodeOutput(audio, receipt, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_VoiceCloneSpeech": LF_VoiceCloneSpeech}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_VoiceCloneSpeech": "Voice clone speech"}
