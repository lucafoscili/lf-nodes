"""Colour's arithmetic over numpy arrays, the channels on the last axis and any leading shape.

- Rec. 709 luma: ``LUMA`` and ``luma`` (of encoded values, a display's luma; of linear light, its relative luminance).
- sRGB's transfer (IEC 61966-2-1): ``linear_light`` (encoded values to linear light) and ``encoded`` (linear light to
  encoded values, clamped to 0..1 unless asked not to), their linear segments meeting at ``SRGB_LINEAR_EDGE``.
- CIE XYZ and Lab of linear-light sRGB under D65's 2-degree white: ``xyz``, ``lab`` and ``linear_from_lab``, which
  clamps nothing (a colour outside sRGB's gamut leaves 0..1, the caller decides how to clip and report it).
- The 8-bit normal-map texel codec: ``normal_from_texel`` (0..255 to -1..1, unnormalised) and ``texel_from_normal``.

A float32 array stays float32 through luma and the transfer; Lab and the texel codec work in float64. A scalar comes back
as a 0-d array, ``float()`` of it a number.

Owns: colour's arithmetic over arrays: Rec. 709 luma (LUMA, luma), sRGB's transfer (linear_light, encoded,
SRGB_LINEAR_EDGE), CIE XYZ and Lab under D65 (xyz, lab, linear_from_lab) and the 8-bit normal texel codec
(normal_from_texel, texel_from_normal).
"""
from __future__ import annotations

import numpy as np

# Rec. 709's (and sRGB's) weights of red, green and blue
LUMA = (0.2126, 0.7152, 0.0722)

# sRGB's transfer: the encoded value at and below which it is linear, the linear segment's slope, and the power
# segment's offset, scale and exponent
SRGB_LINEAR_THRESHOLD = 0.04045
SRGB_LINEAR_SCALE = 12.92
SRGB_POWER_OFFSET = 0.055
SRGB_POWER_SCALE = 1.055
SRGB_POWER = 2.4
# the linear light at which encoding's power segment begins: decoding's threshold through the linear segment
SRGB_LINEAR_EDGE = SRGB_LINEAR_THRESHOLD / SRGB_LINEAR_SCALE

# linear-light sRGB to CIE XYZ and back, and D65's 2-degree white in XYZ
SRGB_TO_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                        [0.2126729, 0.7151522, 0.0721750],
                        [0.0193339, 0.1191920, 0.9503041]])
XYZ_TO_SRGB = np.linalg.inv(SRGB_TO_XYZ)
D65_WHITE = np.array([0.95047, 1.0, 1.08883])
SRGB_TO_XYZ.flags.writeable = XYZ_TO_SRGB.flags.writeable = D65_WHITE.flags.writeable = False
# Lab's knee: below LAB_KNEE ** 3 of the white, its cube root gives way to a line
LAB_KNEE = 6 / 29


def luma(rgb):
    """Rec. 709 luma of red, green and blue on the last axis; anything indexed as an array (a torch tensor) works."""
    if not hasattr(rgb, 'shape'):
        rgb = np.asarray(rgb)
    return LUMA[0] * rgb[..., 0] + LUMA[1] * rgb[..., 1] + LUMA[2] * rgb[..., 2]


def linear_light(values):
    """sRGB-encoded values (0..1) to linear light."""
    values = np.asarray(values)
    # the power segment is taken only above the threshold, so a value below it is never raised (no NaN warned)
    return np.where(values <= SRGB_LINEAR_THRESHOLD, values / SRGB_LINEAR_SCALE,
                    ((np.maximum(values, SRGB_LINEAR_THRESHOLD) + SRGB_POWER_OFFSET) / SRGB_POWER_SCALE) ** SRGB_POWER)


def encoded(values, *, clamp=True):
    """Linear light to sRGB-encoded values, clamped to 0..1 first unless ``clamp`` is false."""
    values = np.clip(values, 0., 1.) if clamp else np.asarray(values)
    return np.where(values <= SRGB_LINEAR_EDGE, values * SRGB_LINEAR_SCALE,
                    SRGB_POWER_SCALE * np.maximum(values, SRGB_LINEAR_EDGE) ** (1 / SRGB_POWER) - SRGB_POWER_OFFSET)


def xyz(linear):
    """Linear-light sRGB as CIE XYZ under D65, Y its relative luminance."""
    return np.asarray(linear, dtype=np.float64) @ SRGB_TO_XYZ.T


def lab(linear):
    """Linear-light sRGB as CIE Lab under D65's 2-degree white: L* (0 to 100), a* and b*."""
    t = xyz(linear) / D65_WHITE
    f = np.where(t > LAB_KNEE ** 3, np.cbrt(t), t / (3 * LAB_KNEE ** 2) + 4 / 29)
    return np.stack((116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])), axis=-1)


def linear_from_lab(values):
    """CIE Lab under D65's 2-degree white back to linear-light sRGB, the inverse of ``lab``, unclamped."""
    values = np.asarray(values, dtype=np.float64)
    fy = (values[..., 0] + 16) / 116
    f = np.stack((fy + values[..., 1] / 500, fy, fy - values[..., 2] / 200), axis=-1)
    t = np.where(f > LAB_KNEE, f ** 3, 3 * LAB_KNEE ** 2 * (f - 4 / 29))
    return (t * D65_WHITE) @ XYZ_TO_SRGB.T


def normal_from_texel(texels):
    """8-bit normal-map texels (0..255 a channel) as vectors in -1..1: 0 reads -1 and 255 reads 1, unnormalised."""
    return np.asarray(texels, dtype=np.float64) / 127.5 - 1.


def texel_from_normal(normals):
    """Vectors in -1..1 as 8-bit normal-map texels, each channel at its nearest code and clipped to 0..255."""
    return np.clip(np.rint((np.asarray(normals, dtype=np.float64) + 1.) * 127.5), 0, 255).astype(np.uint8)
