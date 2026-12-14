"""LF Nodes' core: generic algorithms with nothing heavy behind them.

Each module here imports the standard library and numpy alone, and of LF Nodes only its siblings in this folder, so
any Python can import it from disk without ComfyUI, torch or the rest of the node pack: the nodes and helpers build on
it, and so may a project's own tools. ``modules/tests/utils/core/test_core_standalone.py`` keeps it so.

- ``colour``: Rec. 709 luma, sRGB's transfer both ways, CIE XYZ and Lab under D65, the 8-bit normal texel codec.
- ``plane``: a triangle mesh's section by a level of a value its points hold, as points or a segment a triangle.
- ``viterbi``: a hidden Markov model's most likely state path over sparse transitions, the dense decode's own path.
- ``workers``: one function over many inputs in worker processes of their own, beside the caller, in input order.
"""
