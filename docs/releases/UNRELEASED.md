# Next release

Changes after [LF Nodes 5.3.0](5.3.0.md).

## Folders

- **Paths stay inside the folders LF Nodes may touch.** Every node input and
  LF route that takes a path (Load Images and its folder browser, Load file
  once, Region extractor, Speech transcribe, Load local JSON, Load PNG, Apply
  texture to GLB, the motion nodes, Detect regions' model, the WD14 ONNX
  folder, Image layers' root, the JSON, image, analytics, backup and metadata
  routes, the Workflow Runner's uploads) resolves inside ComfyUI's input,
  output, temp and user folders, its model folders for reading, or the folders
  listed under `lf_nodes_roots` in `extra_model_paths.yaml`
  ([README](https://github.com/lucafoscili/lf-nodes#folders-the-nodes-may-read-and-write)).
  A path elsewhere is refused, naming the input and the allowed folders; a
  workflow that read from another folder lists it under `lf_nodes_roots`. Load
  Images' folder browser starts from these folders instead of the drives.
- **The registry archive** leaves out the tests, release scripts, docs and
  front-end sources (`.comfyignore`): the pack runs from the rest.

## Changed nodes

- **Clean loop cutout** names what it clears that the matte held whole: a
  part of the subject in the ground's own colour touching the ground with no
  outline between (a white glove on white) is the ground to its flood, so each
  such region of at least 24 pixels is listed per frame in the receipt
  (`heldClearedRegions`: its rule, pixels and box; `heldClearedPixels`; the
  summary's `heldClearedRegions` and `heldClearedFrames`) and said in one
  warning line a run. Its sockets and outputs are unchanged.

## Workflow Runner

- **Sprite Loop Cut** and **Sprite Loop from One Still** take a Ground
  tolerance (`cutout_tolerance`, 1-48, default 8), the cleaner's `tolerance`.
