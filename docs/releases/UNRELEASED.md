# Next release

Changes after [LF Nodes 5.5.0](5.5.0.md).

## Added

- Image rating (`LF_ImageRating`): how probable a WD14 model's own ratings and
  any tags you name are, over each whole image and overlapping squares of it,
  held to a limit. A report with each score and where it was read, one verdict
  for all, a verdict and a score per image, and a chart of them. An image that
  cannot be read raises instead of passing. `part_tags` and `whole_tags` keep a
  square that shows only a part of somebody from being judged as all of them.
  See [Image Rating](../IMAGE_RATING.md).
  It has no Titanic case yet: one needs the 1.3 GB tagger on the test machine.
- Motion to video: a `ground` socket draws the level floor as a disc under the
  body's feet, and turns the second view around the world's vertical, so a body
  filmed by a camera that looks down still stands upright. Its details give the
  camera's pitch and how far the feet stray from the floor. Off when unconnected,
  with the preview as it was. See [Motion](../MOTION.md#node-contracts).

## Mended, and it changes what a saved workflow gives

- Vibrance leaves greys grey: it turned white and grey blue. "Protect skin"
  guards skin (it guarded the sky), an intensity below zero takes colour away
  where it wrapped round, and the picture is no longer rounded to 8 bits.
- Math operation stops with the reason when its formula has no answer (a
  variable nothing is connected to, a division by zero, a word it does not
  know). It gave 0. The functions of Python's `math` (`math.sqrt(a)`) work
  again: they gave 0 too.
- Convert to number (`LF_Something2Number`) no longer adds its own number in the
  graph to its sums and its lists: on node 194, 10.3 came out as 204.3. Where
  nothing that comes in is a number the sums are 0 and the lists empty.
- Checkpoint, Diffusion model and VAE selector run once for an unchanged graph
  sent over the API without their widget's value, as they do from the page. They
  ran again each time.
- LLM <-> Character and Markdown doc. generator stop with the reason when their
  request fails. They handed on "Whoops! Request failed with status code 404
  ..." as their answer, which could go on to be a picture's prompt.
- Set value in JSON works on a copy. It wrote into the document it was handed,
  so another node reading the same document saw the change.
- Settings of older files: a workflow saved before ComfyUI wrote widget names
  keeps its settings by their place alone, and one added in the middle since
  gave each after it to its neighbour. The page now puts each back as it opens
  the file. What such a file, saved again since, holds wrong becomes the default.
- Lora selector and Embedding selector keep the choice after their seed when
  such a file is opened.

## Changed

- **All 189 nodes are written for ComfyUI's node API** (`comfy_api.latest`).
  Their names, sockets, settings, defaults and widgets are the ones they had,
  and but for the mends above each gives what it gave: `scripts/quality/fixtures/promises`
  holds what a saved workflow leans on in each, and the old code and the new
  one gave the same on every run compared. The pack asks for ComfyUI 0.8.0 (January
  2026) or newer, and now says so (`requires-comfyui`): an older one refuses a
  few links a saved workflow can hold, a Sampler selector into Inpaint among them.
- Load Image Layers, Compose Image Layers, Extract Image Regions, Compose Image
  Regions and Video to motion skip a link to an input they do not have, as every
  other node does. They stopped on it with an error.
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
