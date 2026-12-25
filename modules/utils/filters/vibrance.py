import cv2
import numpy as np
import torch

from ._common import as_bhwc_result, validate_image
from ...utils.helpers import tensor_to_numpy

# region vibrance_effect
def vibrance_effect(img: torch.Tensor, intensity: float, protect_skin: bool, clip_soft: bool):
    """
    Gives the muted colours of a picture more colour, and leaves its greys grey.

    A saturation s grows by 2 * intensity * s * (1 - s): nothing for a grey, nothing for a full colour, most halfway.

    Args:
        img (torch.Tensor): RGB picture, shape (1, H, W, 3), values in [0, 1].
        intensity (float): Strength of the effect. Below zero it takes as much colour away.
        protect_skin (bool): If True, hues from 15 to 50 degrees move by 0.3 of it, easing off over ten degrees beside.
        clip_soft (bool): If True, a strong push eases into full colour, or into grey. If False it stops there.

    Returns:
        torch.Tensor: The picture after the effect, with the shape and type of the input.
    """
    validate_image(img, expected_shape=(3,))

    hsv = cv2.cvtColor(tensor_to_numpy(img.clamp(0, 1), True, np.float32), cv2.COLOR_RGB2HSV)
    hue, saturation = hsv[..., 0], hsv[..., 1]

    push = 2 * abs(intensity)
    room = saturation if intensity < 0 else 1 - saturation
    # both curves are the same at an intensity of 0.5, where the push just reaches full colour
    left = room ** (1 + push) if clip_soft else np.maximum(room - push * room * (1 - room), 0)
    moved = room - left
    if protect_skin:
        moved *= 1 - 0.7 * np.clip(np.minimum(hue - 5, 60 - hue) / 10, 0, 1)

    hsv[..., 1] = saturation + np.sign(intensity) * moved
    return as_bhwc_result(torch.from_numpy(cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)), img)
# endregion
