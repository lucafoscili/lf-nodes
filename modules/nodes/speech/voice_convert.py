"""Voice conversion (Chatterbox): a spoken recording's words and timing, said again in a target recording's voice."""

from comfy_api.latest import io

from . import CATEGORY
from ._inputs import REVISION_TOOLTIP, pinned_model
from ...utils.constants import Input
from ...utils.helpers.speech import models
from ...utils.helpers.speech.audio import mono, seconds, to_audio
from ...utils.helpers.ui import cache_generated_audio
from ...utils.node import JSON, lf_schema, show, ui_widget

RECEIPT_SCHEMA = "lf.voice_convert.receipt.v1"


class LF_VoiceConvert(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VoiceConvert", "Voice convert", CATEGORY,
            inputs=[
                io.Audio.Input("source_audio", tooltip="The spoken recording whose words and timing are kept."),
                io.Audio.Input("target_audio",
                               tooltip="A recording of the voice to speak in; the model reads its "
                                       f"first {models.CHATTERBOX_REFERENCE_SECONDS:g} seconds."),
                *pinned_model("model", "revision", models.CONVERTERS, "The voice conversion model.", REVISION_TOOLTIP),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Audio.Output(display_name="audio",
                                tooltip="The converted speech, mono at the model's rate, watermarked as the model's own "
                                        "conversion is."),
                JSON.Output(display_name="receipt",
                            tooltip="What made it: model and revision, the lengths read and written, timings and the "
                                    "watermark."),
            ],
        )

    @classmethod
    def execute(cls, source_audio, target_audio, model, revision, **_) -> io.NodeOutput:
        revision = models.revision_of(models.CONVERTERS, model, revision)
        source, source_rate = mono(source_audio, name="source_audio")
        target, target_rate = mono(target_audio, name="target_audio")
        waveform, rate, details = models.chatterbox_convert(source, source_rate, target, target_rate, revision=revision)
        audio = to_audio(waveform, rate)
        receipt = {
            "schema": RECEIPT_SCHEMA, "model": model, "revision": revision, "sample_rate": rate,
            "source_seconds": seconds(source, source_rate), "target_seconds": seconds(target, target_rate),
            "seconds": seconds(audio["waveform"], rate), **details,
        }
        payload = {"audio": [cache_generated_audio(audio, label=f"Converted, {receipt['seconds']:g} s")],
                   "receipt": receipt}
        return io.NodeOutput(audio, receipt, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_VoiceConvert": LF_VoiceConvert}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_VoiceConvert": "Voice convert"}
