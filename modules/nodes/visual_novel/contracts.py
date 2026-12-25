"""What the visual-novel package says of itself without loading anything.

``core`` holds the compiler and its validation, which headless tooling imports without Torch, CUDA or Comfy's sampler
registry: on the way there this package's ``__init__`` reads its category here and nothing more. The nodes beside them
are written for ComfyUI's node API and need the host.
"""


CATEGORY = "✨ LF Nodes/Visual Novel"


__all__ = ["CATEGORY"]
