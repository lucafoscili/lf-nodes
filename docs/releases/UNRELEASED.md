# Next release

Changes after [LF Nodes 5.4.0](5.4.0.md).

## Workflows

- **Caption Clip Loop** (`caption_clip_loop`): a folder of one clip's frames
  in (1 to 16, filling a sheet's rows of four), and out a slow animated loop
  of them (Animated grid, an animated WebP or a GIF, 4 frames a second by
  default), a sentence saying what happens over the clip and a name of a few
  words. A local vision model reads the frames laid on one sheet (Image grid)
  through LM Studio's native chat endpoint; a second call, which never
  reasons, names the clip from that sentence. A named model is loaded once
  and let go after the name, or kept loaded for the next clip; with none
  named, the model LM Studio holds says it. The caption and naming
  instructions, the pace, the format and the sheet's columns are the
  caller's.

## Faster

- **Speech transcribe and Speech match** read a recording's prosody about four times
  faster, to the same numbers. librosa's pyin decoded its 870 pitch and voicing
  states densely, nine tenths of a reading; it now decodes through the core's
  sparse Viterbi, which weighs only the pitches a step can reach and finds the
  very same path. A library of 2,237 lines (5.7 hours of speech) went from 71
  minutes of prosody to 18, each of the 1,080 readings kept from before unchanged.
- **Every Speech node** resamples a recording at an uncommon rate in milliseconds,
  not seconds. torchaudio builds one kernel row per phase of the reduced ratio, so
  a rate sharing no factor with the model's (47,919 Hz to Whisper's 16,000: 16,000
  rows of 47,957 values) took 5 s and 3 GB for a 0.7 s line; such a rate now has the
  same windowed sinc evaluated at each output's own position, equal to torchaudio's
  result in float64. Common rates (48,000, 44,100, 22,050) go through torchaudio
  as before, bit for bit.

## Endpoints

- **The LLM and LM Studio nodes reach this machine alone unless you list a
  host.** An endpoint URL a node is given must be an `http` or `https` URL on
  `localhost`, a loopback address, ComfyUI's own address, or a path on this
  ComfyUI server; a host on another machine is listed in `lf_nodes_hosts.txt`
  in ComfyUI's base folder, beside `lf_nodes_roots.txt` (`host` or
  `host:port`, one a line). A URL
  carrying a user name or password is refused, and no redirect is followed, so
  an allowed host cannot hand a request on. A workflow can no longer send
  ComfyUI's server to an address its operator did not name.
- **A model card's CivitAI cover is fetched by the browser.** The
  `save-metadata` route took the cover's address and fetched it on the server;
  it now takes the image the browser fetched (CivitAI serves its images to any
  page) and refuses an address; when the browser cannot read the cover,
  nothing is saved and the log says why. No LF route fetches an address a
  request names any more.
- **A save that is not forced keeps a model's saved metadata**: the flag came
  as the text `"false"`, which the route read as true, so every save
  overwrote the `.info`.
- **A cover set by hand is read back** by the nodes that show a model's cover:
  `update-metadata-cover` stored it under a prefix the model reader skipped,
  and both routes now store a cover one way.

## Core

- `modules.utils.core.viterbi.decode`: a hidden Markov model's most likely state
  path over sparse transitions, bit for bit the dense max-product decode's path
  (ties to the lowest state), numpy alone; an input holding a NaN is refused.
