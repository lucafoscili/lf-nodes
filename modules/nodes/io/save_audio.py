"""Save a Comfy AUDIO batch as unmodified float32 WAV files."""

from pathlib import Path

from comfy_api.latest import io

from . import CATEGORY
from ...utils.audio import encode_float_wav, normalize_audio, validate_audio_prefix, write_audio_file
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_dir, resolve_filepath
from ...utils.node import JSON, lf_schema, show, ui_widget


AUDIO_FILE_RECEIPT_SCHEMA = "lf.audio_file.receipt.v1"


# region LF_SaveAudio
class LF_SaveAudio(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SaveAudio", "Save Audio (WAV)", CATEGORY,
            inputs=[
                io.Audio.Input("audio", tooltip="Mono or stereo AUDIO batch; each item becomes one WAV file."),
                io.String.Input("filename_prefix", default="audio/ComfyUI", tooltip=(
                    "Output-relative path and filename prefix. WAV files receive a collision-safe counter.")),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.String.Output(display_name="output_reference", is_output_list=True, tooltip=(
                    "Ordered WAV references relative to ComfyUI output, annotated with [output].")),
                JSON.Output(display_name="receipt", tooltip=(
                    "Batch receipt containing saved filenames, sample rates, channel counts, durations, "
                    "and byte lengths.")),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, audio, filename_prefix="audio/ComfyUI", **_) -> io.NodeOutput:
        waveform, sample_rate = normalize_audio(audio)
        output_root = Path(get_comfy_dir("output")).resolve()
        filename_prefix = validate_audio_prefix(filename_prefix, output_root)
        references = []
        files = []
        descriptors = []
        for index, item in enumerate(waveform):
            data = encode_float_wav(item, sample_rate)
            output_file, _, _ = resolve_filepath(
                filename_prefix=filename_prefix,
                base_output_path=str(output_root),
                add_timestamp=False,
                extension="wav",
                add_counter=True,
            )
            output_path = Path(output_file).resolve()
            try:
                relative_name = output_path.relative_to(output_root).as_posix()
            except ValueError as error:
                raise ValueError("Audio output path must remain inside ComfyUI output.") from error
            write_audio_file(output_path, data)
            references.append(f"{relative_name} [output]")
            files.append({
                "index": index,
                "file_name": relative_name,
                "storage_type": "output",
                "format": "wav",
                "encoding": "pcm_f32le",
                "sample_rate": sample_rate,
                "channels": item.shape[0],
                "samples": item.shape[1],
                "duration_seconds": item.shape[1] / sample_rate,
                "byte_length": len(data),
            })
            descriptors.append({
                "filename": output_path.name,
                "subfolder": "" if output_path.parent == output_root else output_path.parent.relative_to(output_root).as_posix(),
                "type": "output",
            })
        receipt = {"schema": AUDIO_FILE_RECEIPT_SCHEMA, "files": files}
        payload = {"audio": descriptors, "file_names": [item["file_name"] for item in files], "receipt": receipt}

        return io.NodeOutput(references, receipt, ui={"audio": descriptors, **show(cls, payload)})
# endregion


NODE_CLASS_MAPPINGS = {"LF_SaveAudio": LF_SaveAudio}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_SaveAudio": "Save Audio (WAV)"}
