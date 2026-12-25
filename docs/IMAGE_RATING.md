# Image Rating

`LF_ImageRating` says how probable a tagger's own ratings and tags are for each
image, whole and in parts, and whether that stays under a limit. It sorts or
gates images by content before a later step: a preview, a gallery, a dataset, a
save. The model is yours: the node reads whatever
`Load WD14 model (ONNX)` loaded. That runs on the CPU and takes no VRAM. Connect
`gpu:0`, `gpu:1`, ... to its `device` and the same weights run on that CUDA card,
with the same answers and many times faster, for about 1.5 GB of VRAM.

## Inputs

- `image`: a batch or a list; sizes may differ.
- `tagger`: from **Load WD14 model (ONNX)**. Its `min_probability`, `max_tags`
  and `tags_to_exclude` do not reach this node, which reads every probability.
  The transformers and timm loader's tagger is refused.
- `limit` (default 0.5): an image is within the limit while its score is under
  it. A score equal to the limit is not.
- `ratings` (default `questionable, explicit`): the model's ratings whose
  probabilities are added into one score. A WD14 model's four ratings are read
  apart, and an image between two of them splits its probability over both;
  the sum does not.
- `tags`: tags that each count as a score of their own. Underscores and
  spaces are the same.
- `depth` (default 2): how finely an image is read. 1 reads the whole image
  alone. 2 also reads overlapping squares of half its longer side, 3 of a
  quarter, 4 of an eighth, each half a square on from the last; no square is
  smaller than 64 pixels.
- `tags_depth` (default 0): how finely the tags alone are read, when that is
  finer than `depth`. A rating judges a whole subject and grows unsure in a
  small square of one; a tag names one thing and holds up better there, if not
  always. 0 reads the tags as finely as the ratings.
- `labels`: optional names, one per image.

An image's score is the highest of its ratings' sum and each tag's own
probability, over every window read; a square finer than `depth` counts by its
tags alone. A tagger sees 448 pixels a side at most, so a small figure in a
large image is lost to the whole and found by a square.

## Outputs

- `report` (JSON, `lf.image-rating.v1`): the model, the settings, and per
  image its size, `score`, `within`, what the score came `from`, the `window`
  it was read in (`[x0, y0, x1, y1]`, end exclusive), the whole image's
  `rating` and all its `ratings`, and `windows_read` of `windows`.
- `within`: whether every image is within the limit.
- `within_list` and `score_list`: each image's verdict and score, in order.

The widget charts each image's score beside the limit, and the model's own
ratings of each whole image.

## Choosing a limit

The numbers are a model's opinion, not a measurement. WD14 models learned from
drawings: photographs, renders and tight crops score differently. Before a
gate depends on a limit, score images whose answer you know, of the kinds you
will pass through it, and read both errors: what passed and should not have,
and what was held and should not have been. Choose the limit from the worse of
the two for your use.

An image over the limit is read no further, so its score is the first one over
it and not the highest. Set `limit` to 1 while you calibrate, and every window
is read.

## Cost

A window is one pass of the model. An image takes 1 at depth 1, up to 10 at
depth 2, 59 at depth 3 and 284 at depth 4, by the finer of `depth` and
`tags_depth`, and fewer for a long or wide one. The node hears ComfyUI's
interrupt between images.

## Failures

The node raises, and passes nothing, when it is given no image, when a rating
or tag is not one the model knows, when neither is named, and when the model
answers with something that is not a number.

CPU check:

```powershell
python -I scripts/quality/run_pytests.py -q modules/tests/nodes/analytics/test_image_rating.py
```
