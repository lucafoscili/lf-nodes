# Next release

Changes after [LF Nodes 5.3.0](5.3.0.md).

## Folders

- **Paths stay inside the folders LF Nodes may touch.** Every node input and
  LF route that takes a path (Load Images and its folder browser, Load file
  once, Region extractor, Speech transcribe, Load local JSON, Load PNG, Apply
  texture to GLB, the motion nodes, Detect regions' model, the WD14 ONNX
  folder, Image layers' root, the JSON, image, analytics, backup and metadata
  routes, the Workflow Runner's uploads) resolves inside ComfyUI's input,
  output and temp folders and LF Nodes' own `user/LF_Nodes` folder, the rest
  of `user` and the model folders for reading, or the folders listed in
  `lf_nodes_roots.txt` beside ComfyUI's `main.py`
  ([README](https://github.com/lucafoscili/lf-nodes#folders-the-nodes-may-read-and-write)).
  A path elsewhere is refused, naming the input and how to allow it (the
  server's folders go to its log only); a workflow that read from another
  folder lists it in `lf_nodes_roots.txt`. Folder walks never follow a
  junction or symlink out of these folders. Load Images' folder browser
  starts from these folders instead of the drives. The image editor saves
  into input, output or temp only, and a model's `.info` is written only
  beside a model in one of ComfyUI's model folders.
- **The registry archive** leaves out the tests, release scripts, docs and
  front-end sources (`.comfyignore`): the pack runs from the rest, the
  Workflow Runner's configuration and login and not-found pages among it.

## New nodes

- **Animated grid** (`LF_AnimatedGrid`, Image) plays several frame batches
  side by side, each a captioned cell, in step, and saves the board as an
  animated WebP (every shade of its cells kept), a GIF (256 colours a frame)
  or an H.264 MP4 (up to 120 frames a second, past the 50 a WebP or GIF frame
  plays). A cell is one item of its image list: a batch of frames, or one
  atlas its `atlases` line splits row-major (`6x4`, or `6x4:22` for its first
  22 frames), so a list of differently sized atlases stays small. Cells of
  unequal length each loop on their own or hold their last frame over the
  board's length (the longest cell's, their least common multiple or a
  count). Frames fit their cell (by nearest when they grow by a whole factor,
  so pixel art stays sharp) or stand: each cell scaled by the one factor that
  stands its first frame's opaque height at `stand_height`, on the cell's
  floor. Its receipt (`lf.animated_grid.receipt.v1`) gives each cell's box,
  frames, loops and scale and the saved files; its widget plays the WebP.
  Titanic case `cpu.animated-grid`.

## Changed nodes

- **Clean loop cutout** names what it clears that the matte held whole: a
  part of the subject in the ground's own colour touching the ground with no
  outline between (a white glove on white) is the ground to its flood, so each
  such region of at least 24 pixels is listed per frame in the receipt
  (`heldClearedRegions`: its rule, pixels and box; `heldClearedPixels`; the
  summary's `heldClearedRegions` and `heldClearedFrames`) and said in one
  warning line a run. Its sockets and outputs are unchanged.
- **Image grid** takes `caption_position` (appended, optional): `overlay`,
  the default and the behaviour so far, burns each caption into its
  picture's upper-left corner; `below` sets it in a strip under its cell,
  every row as tall as its strip, so no caption covers a picture. The
  receipt's layout records `captionPosition` and `captionHeight`. Titanic:
  its fixture is not refreshed for the new input (it is appended, so no
  socket shifts); targeted branch execution through the Workflow Runner.

## Workflow Runner

- **Sprite Loop Cut** and **Sprite Loop from One Still** take a Ground
  tolerance (`cutout_tolerance`, 1-48, default 8), the cleaner's `tolerance`.
