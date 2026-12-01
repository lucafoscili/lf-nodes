# Generated speech fixture

`line-1.wav` and `line-2.wav` are two short English lines spoken by a synthetic
voice, generated locally for `model.speech-transcribe` on 2026-12-01. No
reference recording or named person's voice was used: both lines use the
model's own built-in default voice. The files are 24 kHz mono 16-bit PCM WAV
with no metadata.

## Model and output publication

The generator is [Resemble AI Chatterbox](https://huggingface.co/ResembleAI/chatterbox)
at revision `5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18` (the revision LF's Voice
convert node pins), run through the `chatterbox-tts` 0.1.7 package. The model
card identifies **MIT**, which permits use and redistribution and places no
restriction on publishing generated outputs. Chatterbox marks every output with
its imperceptible Perth watermark; it is kept. No model weights are
redistributed here.

## Generation recipe

`ChatterboxTTS.from_local` on the pinned snapshot's `ve.safetensors`,
`t3_cfg.safetensors`, `s3gen.safetensors`, `tokenizer.json` and `conds.pt`, on
CUDA; `generate(text)` with its defaults (exaggeration 0.5, CFG weight 0.5,
temperature 0.8), Python's, NumPy's and Torch's seeds set to the seed below
before each line; written with `soundfile` as `PCM_16`.

| File | Seed | Text |
| --- | --- | --- |
| `line-1.wav` | 20261201 | `The morning train was late, so we walked along the river instead.` |
| `line-2.wav` | 20261202 | `A second voice reads a different line for the converter to aim at.` |

The lines are the two texts the `model.speech` case designs voices for.

## Titanic use

Speech transcribe (node 721) is bound to this directory by absolute path
(`fixtureSpeechSourceNodeIds`). The case requires its real execution with LF's
pinned Whisper (`openai/whisper-large-v3-turbo`), a tree of both recordings, and
the first line's transcript word for word: that Whisper heard both lines
exactly was checked when they were made.
