import torch


def enlarge_pixels(image: torch.Tensor, edge: int = 256) -> torch.Tensor:
    """A small [B,H,W,C] pixel picture enlarged by the whole factor that brings its longer side nearest ``edge``
    without passing it (at least 1), nearest neighbour, so its pixels stay sharp in a preview."""
    height, width = int(image.shape[1]), int(image.shape[2])
    factor = max(1, edge // max(height, width))
    if factor == 1:
        return image
    return image.repeat_interleave(factor, dim=1).repeat_interleave(factor, dim=2)
