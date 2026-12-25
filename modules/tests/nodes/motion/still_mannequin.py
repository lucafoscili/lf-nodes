"""A made-up mannequin that stands still on a level floor, and the cameras that look at it.

In a tunic, it stands in for the licensed SMPL-X body in tests: rigid, about 1.7 m tall, in SMPL-X's rest axes (+Y up, +Z ahead)
with a pelvis off the origin, as the real one has. Its soles are flat, so where it stands is one known height.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from modules.utils.helpers.motion import retarget as core
from modules.utils.helpers.motion.format import JOINT_NAMES, POSE_WIDTHS, SCHEMA


SOLE = -1.30  # the soles' height in the rest pose
PELVIS = np.array([0.0, -0.35, 0.02], dtype=np.float32)


def _limb(start, end, start_radius, end_radius, sides=16, cap=5, hem=False):
    """A tapered limb with round ends, or with a flat one where a garment ends in a hem."""
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    along = (end - start) / np.linalg.norm(end - start)
    across = np.cross(along, [0, 0, 1] if abs(along[2]) < 0.9 else [1, 0, 0])
    across /= np.linalg.norm(across)
    other = np.cross(along, across)
    bend = np.linspace(0, np.pi / 2, cap)
    stations = [(start - along * start_radius * np.cos(a), start_radius * np.sin(a)) for a in bend]
    stations += [(end + along * end_radius * np.sin(a) * (not hem), end_radius * np.cos(a)) for a in bend]
    turns = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    rings = [centre + radius * (np.cos(turns)[:, None] * across + np.sin(turns)[:, None] * other)
             for centre, radius in stations]
    faces = []
    for ring in range(len(rings) - 1):
        for side in range(sides):
            a, b = ring * sides + side, ring * sides + (side + 1) % sides
            faces += [[a, b, a + sides], [b, b + sides, a + sides]]
    return np.concatenate(rings), np.array(faces)


def mannequin():
    """Vertices in the rest pose and outward faces."""
    parts = [
        _limb((0, 1.56, 0.01), (0, 1.60, 0.01), 0.085, 0.095),  # head
        _limb((0, 1.38, 0), (0, 1.48, 0), 0.05, 0.045),  # neck
        _limb((0, 1.02, 0), (0, 1.27, 0), 0.115, 0.135),  # chest
        _limb((0, 0.93, 0), (0, 1.05, 0), 0.13, 0.11),  # hips
        _limb((0, 1.30, 0), (0, 1.06, 0), 0.17, 0.15),  # a tunic, belted
        _limb((0, 1.06, 0), (0, 0.42, 0), 0.15, 0.27, hem=True),
    ]
    for side in (1, -1):
        parts += [
            _limb((0.15 * side, 1.35, 0), (0.22 * side, 1.09, 0), 0.075, 0.07),  # its sleeve
            _limb((0.22 * side, 1.09, 0), (0.25 * side, 0.86, 0.05), 0.038, 0.028),
            _limb((0.25 * side, 0.83, 0.06), (0.255 * side, 0.74, 0.08), 0.032, 0.02),
            _limb((0.08 * side, 0.90, 0), (0.095 * side, 0.50, 0.01), 0.08, 0.052),
            _limb((0.095 * side, 0.50, 0.01), (0.10 * side, 0.09, -0.01), 0.05, 0.035),
        ]
        foot, faces = _limb((0.10 * side, 0.02, -0.03), (0.12 * side, 0.01, 0.14), 0.05, 0.042)
        parts.append((np.maximum(foot, [-np.inf, 0, -np.inf]), faces))
    vertices, faces, first = [], [], 0
    for points, triangles in parts:
        vertices.append(points)
        faces.append(triangles + first)
        first += len(points)
    vertices = np.concatenate(vertices) + [0, SOLE, 0]
    return vertices.astype(np.float32), np.concatenate(faces).astype(np.int32)


class StillBody:
    """Answers as ``smplx.SMPLX`` does for a body that never bends: the root turns it about its pelvis.

    The first shape coefficient makes it taller, by 3% each, so its pelvis and soles sit elsewhere in the rest pose.
    """

    rest, faces = mannequin()

    def __init__(self, *args, **kwargs):
        pass

    def eval(self):
        return self

    def __call__(self, global_orient, transl, betas=None, **kwargs):
        import torch

        size = 1 if betas is None else 1 + 0.03 * betas.numpy()[:, :1, None]
        turn = core.quaternion_to_matrix(core.axis_angle_to_quaternion(global_orient.numpy()))
        root = PELVIS * size + transl.numpy()[:, None]
        placed = np.einsum("fij,fvj->fvi", turn, np.broadcast_to((self.rest - PELVIS) * size, (len(turn), *self.rest.shape))) + root
        joints = np.repeat(root, 55, axis=1)
        return SimpleNamespace(vertices=torch.from_numpy(placed.astype(np.float32)),
                               joints=torch.from_numpy(joints.astype(np.float32)))


def camera_looking_down(pitch, distance=4.0):
    """World to camera (right, down, forward) for a camera that looks at the mannequin's middle from the front, down
    on it by ``pitch`` degrees."""
    sine, cosine = np.sin(np.deg2rad(pitch)), np.cos(np.deg2rad(pitch))
    rotation = np.array([[1, 0, 0], [0, -cosine, sine], [0, -sine, -cosine]])
    return rotation, np.array([0, 0, distance]) - rotation @ [0, 0.85, 0]


def _axis_angle(rotation):
    *axis, w = core.quaternion_from_matrix(rotation)
    size = np.linalg.norm(axis)
    return np.asarray(axis) / max(size, 1e-12) * 2 * np.arctan2(size, w)


def still_motion(pitches, heading=20, floor=0.0, stride=0.0, fps=30):
    """One frame a pitch, as ``lf.motion.v1``: the mannequin stands on ``floor`` and turns ``heading`` from the camera.

    ``stride`` carries it sideways by that many metres a frame, for the framing that follows a body.
    """
    turn = core.quaternion_to_matrix(core.axis_angle_to_quaternion([0, np.deg2rad(heading), 0]))
    pelvis = PELVIS.astype(float)
    spaces = {space: {key: np.zeros((len(pitches), width)).tolist() for key, width in POSE_WIDTHS.items()}
              for space in ("world", "camera")}
    for frame, pitch in enumerate(pitches):
        stood = np.array([frame * stride, floor - SOLE, 0])
        rotation, translation = camera_looking_down(pitch)
        spaces["world"]["global_orient"][frame] = _axis_angle(turn).tolist()
        spaces["world"]["transl"][frame] = stood.tolist()
        spaces["camera"]["global_orient"][frame] = _axis_angle(rotation @ turn).tolist()
        spaces["camera"]["transl"][frame] = (rotation @ (stood + pelvis) + translation - pelvis).tolist()
    return {"schema": SCHEMA, "fps": fps, "joint_names": JOINT_NAMES, **spaces}
