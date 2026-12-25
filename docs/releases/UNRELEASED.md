# Next release

Changes after [LF Nodes 5.5.0](5.5.0.md).

## Added

- Image rating (`LF_ImageRating`): how probable a WD14 model's own ratings and
  any tags you name are, over each whole image and overlapping squares of it,
  held to a limit. A report with each score and where it was read, one verdict
  for all, a verdict and a score per image, and a chart of them. An image that
  cannot be read raises instead of passing. See [Image Rating](../IMAGE_RATING.md).
  It has no Titanic case yet: one needs the 1.3 GB tagger on the test machine.
- Motion to video: a `ground` socket draws the level floor as a disc under the
  body's feet, and turns the second view around the world's vertical, so a body
  filmed by a camera that looks down still stands upright. Its details give the
  camera's pitch and how far the feet stray from the floor. Off when unconnected,
  with the preview as it was. See [Motion](../MOTION.md#node-contracts).

## Changed

- Workflow Runner: its check on active runs, every 30 seconds, reads the pending
  and running ones alone. It read the whole history, finished results included,
  so a long one (25,000 runs, 500 MB) kept ComfyUI from answering anyone for
  over ten seconds each time.
- Preview statistics, clearing the preview cache and the folder browser walk
  their folders in a thread. A cache of 220,000 previews kept ComfyUI from
  answering anyone for over three minutes whenever a page asked for its size.
- Speech transcribe reads each recording's prosody in four worker processes
  while Whisper hears the folder on the GPU, instead of after it: the node
  takes about Whisper's time alone, each reading as before.
- Tone profile and Region measure read each region's black level: `p1`, the
  darkest 1% of its luma, in the profile, on Tone profile's tree and as Region
  measure's "Black (p1)" chart, where the deciles and the shade stand above a
  few crushed pixels.
