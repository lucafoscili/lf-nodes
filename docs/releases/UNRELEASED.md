# Next release

Changes after [LF Nodes 5.3.0](5.3.0.md).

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
