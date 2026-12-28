"""An image's rating by a tagger: how probable the chosen ratings and tags are, over the whole image and over overlapping
squares of it, against a limit. An image a tagger cannot be asked about, or answers with no number, raises: it is never
read as within the limit."""
import math
from functools import lru_cache
from typing import Dict, Iterable, List, Sequence, Tuple

import numpy as np

from ..conversion import tensor_to_pil

__all__ = ["RATING_SCHEMA", "MAX_DEPTH", "rate_image", "rating_name", "rating_windows", "split_names"]

RATING_SCHEMA = "lf.image-rating.v1"
MAX_DEPTH = 4
MIN_SQUARE = 64  # pixels: no level reads squares smaller than this
READ_AT_ONCE = 4  # squares a tagger reads together: on the CPU about a fifth quicker than one by one

Window = Tuple[int, int, int, int]


# region rating_windows
def rating_windows(width: int, height: int, depth: int) -> List[Window]:
    """The windows of an image that are read, ``(x0, y0, x1, y1)`` with the end exclusive: the whole image, then for each
    level up to ``depth`` squares of half its longer side, a quarter, an eighth, each half a square on from the last."""
    if width < 1 or height < 1:
        raise ValueError(f"an image of {width} x {height} pixels has nothing to rate.")
    if not 1 <= depth <= MAX_DEPTH:
        raise ValueError(f"depth is a whole number from 1 to {MAX_DEPTH}, not {depth}.")
    found: List[Window] = [(0, 0, width, height)]
    for level in range(1, depth):
        side = math.ceil(max(width, height) / 2**level)
        if side < MIN_SQUARE:
            break
        for top in _starts(height, side):
            for left in _starts(width, side):
                found.append((left, top, min(width, left + side), min(height, top + side)))
    return found


def _starts(length: int, side: int) -> List[int]:
    if length <= side:
        return [0]
    count = math.ceil((length - side) / (side / 2)) + 1
    return [round((length - side) * index / (count - 1)) for index in range(count)]
# endregion


# region names
@lru_cache(maxsize=1 << 15)  # a tagger names its ten thousand tags again for every square
def rating_name(name: str) -> str:
    """A tag's name as a tagger lists it, whichever way it is written: ``Some_Tag`` and ``some tag`` are one."""
    return " ".join(name.replace("_", " ").lower().split())


def split_names(text: str) -> List[str]:
    """The names a comma separated text lists, each once, in order."""
    return list(dict.fromkeys(name for name in map(rating_name, (text or "").split(",")) if name))
# endregion


# region rate_image
def _part(probabilities: Dict[str, float], part_tags: Sequence[str]) -> float:
    """How much a view reads as one of ``part_tags``: the highest of them, 0 for none."""
    found = [probabilities[name] for name in part_tags]
    if not all(math.isfinite(value) for value in found):
        raise ValueError("the tagger answered with a probability that is no number.")
    return max(found, default=0.0)


def _score(probabilities: Dict[str, float], ratings: Sequence[str], tags: Sequence[str], whole_tags: Sequence[str] = (),
           weight: float = 1.0) -> Tuple[float, str]:
    """The highest of the ratings' probabilities together, each tag's own and each whole tag's times ``weight``, and what
    it was read from."""
    found = [(sum(probabilities[name] for name in ratings), " + ".join(ratings))] if ratings else []
    found += [(probabilities[name], name) for name in tags]
    found += [(probabilities[name] * weight, name) for name in whole_tags]
    if not all(math.isfinite(value) for value, _ in found):
        raise ValueError("the tagger answered with a probability that is no number.")
    return max(found, key=lambda each: each[0])


def rate_image(image, tagger, *, limit: float, ratings: Sequence[str], tags: Sequence[str] = (), depth: int = 1,
               tags_depth: int = 0, whole_tags: Sequence[str] = (), part_tags: Sequence[str] = (),
               part_limit: float = 0.1, mixed_tags: Sequence[str] = (), mixed_limit: float = 0.15) -> dict:
    """One image (a ``[1, H, W, C]`` tensor) read by ``tagger``: its rating, its score, the window that score comes from
    and whether it lies under ``limit``. Squares finer than ``depth``, down to ``tags_depth``, are scored by the tags
    alone. The whole image is read first; one at or over the limit is read no further, so its score is the first found
    there and not its highest.

    ``whole_tags`` judge a whole subject, as a rating does. With ``part_tags``, which say that a view holds only a part of
    one, no square is rated, and its ``whole_tags`` count the less the more it reads as such a view. Its squares count in
    full where it reads one of them at ``part_limit`` or more, so is such a view itself, and where the whole or any square
    reads one of ``mixed_tags`` at ``mixed_limit`` or more: a sheet, a comic, a picture in a picture."""
    ratings, tags, whole_tags, part_tags, mixed_tags = (
        [rating_name(name) for name in names] for names in (ratings, tags, whole_tags, part_tags, mixed_tags))
    looked_for = [*tags, *whole_tags]
    if not ratings and not looked_for:
        raise ValueError("name one rating or one tag to score by.")
    if part_tags and not looked_for:
        raise ValueError("part_tags leave a square to its tags alone: name one in tags or whole_tags.")
    picture = tensor_to_pil(image)
    rated = set(rating_windows(*picture.size, depth))
    windows = rating_windows(*picture.size, max(depth, tags_depth) if looked_for else depth)
    full, light, read, whole, part, weighed = None, None, 0, None, 0.0, bool(part_tags)
    for at_once in _together(windows):
        for window, answer in zip(at_once, tagger.probabilities([picture.crop(window) for window in at_once]), strict=True):
            named = {rating_name(name): float(value) for name, value in answer.items()}
            unknown = [name for name in (*ratings, *looked_for, *part_tags, *mixed_tags) if name not in named]
            if unknown:
                raise ValueError(f"the tagger knows no {', '.join(unknown)}.")
            read += 1
            if whole is None:
                own = tagger.rating_names()
                whole = {name: round(named[rating_name(name)], 4) for name in own}
                part = _part(named, part_tags)
                full = light = (*_score(named, ratings, tags, whole_tags), window)
                weighed = weighed and part < part_limit
            else:
                full = max(full, (*_score(named, ratings if window in rated else (), tags, whole_tags), window), key=_first)
                if weighed:
                    light = max(light, (*_score(named, (), tags, whole_tags, 1 - _part(named, part_tags)), window), key=_first)
            weighed = weighed and _part(named, mixed_tags) < mixed_limit
        if (light if weighed else full)[0] >= limit:
            break
    value, name, window = light if weighed else full
    return {"size": list(picture.size), "score": round(value, 4), "within": bool(value < limit), "from": name,
            "window": list(window), "rating": max(whole, key=whole.get) if whole else None, "ratings": whole,
            "part": round(part, 4),
            "weighed": weighed, "windows_read": read, "windows": len(windows)}


def _first(found: tuple) -> float:
    return found[0]


def _together(windows: Sequence[Window]) -> Iterable[Sequence[Window]]:
    """The whole image alone, then its squares a few at once."""
    yield windows[:1]
    for start in range(1, len(windows), READ_AT_ONCE):
        yield windows[start:start + READ_AT_ONCE]
# endregion
