from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
import sys
import tracemalloc

import numpy as np
import pytest
import torch

from modules.nodes.image.view_images import LF_ViewImages
from modules.nodes.motion import motion_to_video
from modules.nodes.motion.motion_to_video import LF_MotionToVideo
from modules.tests.nodes.motion.still_mannequin import SOLE, StillBody, still_motion
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node
from modules.utils.constants import Input
from modules.utils.helpers.motion import render
from modules.utils.helpers.motion.format import JOINT_NAMES, POSE_WIDTHS, read_motion, write_motion


@pytest.fixture
def synthetic_motion(monkeypatch, tmp_path):
    """Exercise real skinning batches/raster/encoding without licensed weights."""
    def create(count=3, fps=30, vertex_count=4):
        camera = {key: np.zeros((count, width), dtype=np.float32).tolist() for key, width in POSE_WIDTHS.items()}
        camera["transl"] = [[index / count * 0.2, 0, 0] for index in range(count)]
        motion = {"schema": "lf.motion.v1", "fps": fps, "joint_names": JOINT_NAMES, "camera": camera, "world": camera}
        path = tmp_path / f"motion-{count}.json"
        write_motion(path, motion)
        calls = []

        class Body:
            faces = np.array([[0, 1, 2], [0, 3, 1], [1, 3, 2], [2, 3, 0]], dtype=np.int32)
            def __init__(self, *args, **kwargs):
                pass
            def eval(self):
                return self
            def __call__(self, **kwargs):
                count = len(kwargs["body_pose"])
                calls.append(count)
                vertices = torch.zeros(count, vertex_count, 3)
                vertices[:, :4] = torch.tensor([[-0.5, -1, 2], [0.5, -1, 2], [0, 1, 2], [0, 0, 3]])
                vertices += kwargs["transl"][:, None, :]
                joints = (kwargs["transl"][:, None, :] + torch.tensor([0, 0, 2])).expand(-1, 55, -1)
                return SimpleNamespace(vertices=vertices, joints=joints)

        monkeypatch.setitem(sys.modules, "smplx", SimpleNamespace(SMPLX=Body))
        return path, motion, Body, calls
    return create


def legacy_preview(motion, body_type, width, height):
    """Frozen all-at-once framing/composition from the published renderer."""
    from PIL import Image, ImageDraw, ImageFont

    parameters = {key: torch.tensor(motion["camera"][key]) for key in POSE_WIDTHS}
    meshes = body_type()(**parameters).vertices.numpy()
    origin = (meshes.min(axis=(0, 1)) + meshes.max(axis=(0, 1))) / 2
    angle = np.deg2rad(45)
    turn = np.array([[np.cos(angle), 0, np.sin(angle)], [0, 1, 0], [-np.sin(angle), 0, np.cos(angle)]], dtype=np.float32)
    views = (meshes, (meshes - origin) @ turn.T + origin)
    bounds = [(view.min(axis=(0, 1)), view.max(axis=(0, 1))) for view in views]
    scale = min(min(width / (high[0] - low[0]), (height - 24) / (high[1] - low[1])) for low, high in bounds) / 1.12
    centres = [(low + high) / 2 for low, high in bounds]
    frames = []
    for index in range(len(meshes)):
        canvas = Image.new("RGB", (width * 2, height), (238, 239, 242))
        for panel, (view, centre) in enumerate(zip(views, centres)):
            pixels = render._rasterize(view[index], body_type.faces, centre, scale * 2, width * 2, height * 2)
            canvas.paste(Image.fromarray(pixels).resize((width, height), Image.Resampling.LANCZOS), (panel * width, 0))
        draw = ImageDraw.Draw(canvas)
        for panel, label in enumerate(["Camera", "Turned 45 degrees"]):
            draw.rectangle((panel * width, 0, (panel + 1) * width, 22), fill=(238, 239, 242))
            draw.text((panel * width + 7, 4), label, fill=(45, 46, 50), font=ImageFont.load_default(size=13))
        frames.append(np.asarray(canvas))
    return np.stack(frames)


def test_motion_to_video_snapshots_public_schema_and_mapped_execution() -> None:
    schema = LF_MotionToVideo.INPUT_TYPES()
    assert {
        group: {
            key: (spec[0], spec[1].get("default"))
            for key, spec in values.items()
        }
        for group, values in schema.items() if group != "hidden"
    } == {
        "required": {
            "motion_file": (Input.STRING, ""),
            "body": ("COMBO", "female"),
            "betas": (Input.STRING, "0.5,-1.5"),
            "width": (Input.INTEGER, 320),
            "height": (Input.INTEGER, 560),
        },
        "optional": {"source_video": (Input.STRING, ""), "ui_widget": (Input.LF_CODE, ""), "image_frame_limit": (Input.INTEGER, 32), "body_glb": (Input.STRING, ""), "ground": (Input.BOOLEAN, False)},
    }
    # LF's widget saves its value after the node's own widgets: a new widget would take an older workflow's.
    assert schema["optional"]["ground"][1]["forceInput"] is True
    assert schema["required"]["body"][1]["options"] == ["female", "neutral", "male"]
    assert schema["hidden"] == {"unique_id": ("UNIQUE_ID",), "prompt": ("PROMPT",),
                                "extra_pnginfo": ("EXTRA_PNGINFO",)}
    assert LF_MotionToVideo.INPUT_IS_LIST is False
    assert LF_MotionToVideo.OUTPUT_NODE is True
    assert tuple(LF_MotionToVideo.RETURN_TYPES) == (Input.STRING, Input.IMAGE, Input.IMAGE)
    assert tuple(LF_MotionToVideo.RETURN_NAMES) == ("video_file", "frames", "frame_list")
    assert tuple(LF_MotionToVideo.OUTPUT_IS_LIST) == (False, False, True)
    assert motion_to_video.NODE_CLASS_MAPPINGS == {"LF_MotionToVideo": LF_MotionToVideo}
    assert motion_to_video.NODE_DISPLAY_NAME_MAPPINGS == {"LF_MotionToVideo": "Motion to video"}


@pytest.mark.parametrize("node_id", [None, "render-node", ["render-node"]])
def test_motion_to_video_preserves_frame_order_and_final_event_history(monkeypatch, tmp_path, heard, node_id, synthetic_motion) -> None:
    output = tmp_path / "motion" / "preview_00001.mp4"
    output.parent.mkdir()
    model = tmp_path / "SMPLX_FEMALE.npz"
    path, motion, body_type, _ = synthetic_motion()
    raw = legacy_preview(motion, body_type, 64, 64)
    monkeypatch.setattr(motion_to_video, "resolve_body_model", lambda body: model)
    monkeypatch.setattr(motion_to_video.folder_paths, "get_output_directory", lambda: str(tmp_path))

    def resolve(**kwargs):
        assert kwargs == {
            "filename_prefix": "LF_Nodes/Motion/preview", "base_output_path": str(tmp_path.resolve()),
            "extension": "mp4", "add_counter": True,
        }
        return str(output), None, None

    monkeypatch.setattr(motion_to_video, "resolve_filepath", resolve)

    response = run_node(
        LF_MotionToVideo, motion_file=str(path), body="female", betas="0.2,-0.4", width=64, height=64, node_id=node_id,
    )

    path, batch, frames = response["result"]
    assert path == str(output)
    assert batch.dtype == torch.float32
    assert batch.shape == (3, 64, 128, 3)
    assert isinstance(frames, list)
    assert [tuple(frame.shape) for frame in frames] == [(1, 64, 128, 3)] * 3
    torch.testing.assert_close(batch, torch.from_numpy(raw).float() / 255)
    for index, frame in enumerate(frames):
        torch.testing.assert_close(frame, batch[index:index + 1])
        assert frame.untyped_storage().data_ptr() == batch.untyped_storage().data_ptr()
    payload = response["ui"]["lf_output"][0]
    named = {} if node_id is None else {"node": "render-node"}
    assert heard == [("lf-motiontovideo", {**payload, **named})]
    assert heard[0][1]["json"] is payload["json"]
    assert payload["file_names"] == ["motion/preview_00001.mp4"]
    assert payload["json"] == {
        "video_file": "motion/preview_00001.mp4", "frames": 3, "image_frames": 3,
        "frame_indices": [0, 1, 2], "fps": 30, "body": "female", "betas": "0.2,-0.4",
    }
    assert json.loads(payload["value"]) == payload["json"]


def test_motion_to_video_does_not_publish_failed_render(monkeypatch, tmp_path, heard, synthetic_motion) -> None:
    path, _, _, _ = synthetic_motion()
    monkeypatch.setattr(motion_to_video, "resolve_body_model", lambda _: tmp_path / "model.npz")
    monkeypatch.setattr(motion_to_video.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(motion_to_video, "resolve_filepath", lambda **_: (str(tmp_path / "preview.mp4"), None, None))

    def fail(*_args, **_kwargs):
        raise RuntimeError("Synthetic encode failure")

    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(open=fail))
    with pytest.raises(RuntimeError, match="Synthetic encode failure"):
        run_node(LF_MotionToVideo, motion_file=str(path), width=64, height=64)
    assert not heard


@pytest.mark.parametrize("body", ["female", "neutral", "male"])
def test_renderer_resolves_models_by_registered_name(monkeypatch, tmp_path, body) -> None:
    filename = f"SMPLX_{body.upper()}.npz"
    model = tmp_path / filename
    model.touch()
    registered, looked_up = [], []
    monkeypatch.setattr(motion_to_video.folder_paths, "models_dir", str(tmp_path))
    monkeypatch.setattr(motion_to_video.folder_paths, "add_model_folder_path", lambda *args: registered.append(args), raising=False)
    monkeypatch.setattr(motion_to_video.folder_paths, "get_full_path", lambda *args: looked_up.append(args) or str(model))
    assert render.resolve_body_model(body) == model
    assert looked_up == [("smplx", filename)]
    assert registered == [("smplx", str(tmp_path / "smplx"))]


def test_renderer_missing_model_and_unknown_body_fail_clearly(monkeypatch) -> None:
    monkeypatch.setattr(motion_to_video.folder_paths, "add_model_folder_path", lambda *_: None, raising=False)
    monkeypatch.setattr(motion_to_video.folder_paths, "get_full_path", lambda *_: None)
    with pytest.raises(FileNotFoundError, match="SMPLX_NEUTRAL.npz"):
        render.resolve_body_model("neutral")
    with pytest.raises(ValueError, match="Unknown SMPL-X body"):
        render.resolve_body_model("unsupported")


@pytest.mark.parametrize("value", ["", "a", "nan", "inf", "1,,2", ",".join(["1"] * 11), None])
def test_renderer_rejects_invalid_betas(value) -> None:
    with pytest.raises(ValueError, match="Betas"):
        render.parse_betas(value)


def test_renderer_zero_pads_explicit_shape_coefficients() -> None:
    np.testing.assert_array_equal(render.parse_betas(" 0.5, -1.5 "), [0.5, -1.5] + [0] * 8)


@pytest.mark.parametrize("width,height", [(63, 64), (64, 63), (65, 64), (64, 65), (2050, 64), (64, 2050), (64.0, 64), (64, 64.0), (True, 64), ("64", 64)])
def test_renderer_rejects_invalid_dimensions_before_model_work(monkeypatch, tmp_path, width, height) -> None:
    monkeypatch.setattr(render, "read_motion", lambda _: pytest.fail("Invalid dimensions reached motion loading"))
    with pytest.raises(ValueError, match="width and height"):
        render.render_motion("clip.json", "model.npz", "female", "0", width, height, tmp_path / "out.mp4")


def test_renderer_rejects_absent_source_before_body_evaluation(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(render, "read_motion", lambda _: {"fps": 30})
    monkeypatch.setattr(render, "pose_meshes", lambda *_: pytest.fail("Missing source reached body evaluation"))
    with pytest.raises(FileNotFoundError, match="Source video is missing"):
        render.render_motion("clip.json", "model.npz", "female", "0", 64, 64, tmp_path / "out.mp4", str(tmp_path / "missing.mp4"))


def test_source_decoder_reports_source_ending_before_motion(monkeypatch) -> None:
    from PIL import Image

    frame = SimpleNamespace(time=0, duration=1, time_base=1 / 30, to_image=lambda: Image.new("RGB", (4, 4)))

    class Container:
        streams = SimpleNamespace(video=[SimpleNamespace(average_rate=30)])
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def decode(self, _):
            return iter([frame])

    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(open=lambda _: Container()))
    with pytest.raises(RuntimeError, match="Source video ends before motion frame"):
        list(render._source_frames("synthetic.mp4", 30, 5))


@pytest.mark.parametrize("with_source,failure", [(False, None), (True, None), (True, "encode"), (True, "flush"), (True, "mux")])
def test_renderer_composes_source_and_body_views_and_wraps_encoder_failures(monkeypatch, tmp_path, with_source, failure, synthetic_motion) -> None:
    from PIL import Image

    inference_mode = torch.is_inference_mode_enabled()
    path, _, _, _ = synthetic_motion(count=2, fps=29.97)
    source = tmp_path / "source.mp4"
    source.touch()
    closed, encoded, packets = [], [], []

    class Sources:
        def __init__(self):
            self.frames = iter([Image.new("RGB", (32, 32), "red"), Image.new("RGB", (32, 32), "blue")])
        def __next__(self):
            return next(self.frames)
        def close(self):
            closed.append(True)

    monkeypatch.setattr(render, "_source_frames", lambda *_: Sources())

    class Stream:
        def encode(self, frame=None):
            if failure == "encode" and frame is not None:
                raise ValueError("Synthetic encoder failure")
            if failure == "flush" and frame is None:
                raise ValueError("Synthetic flush failure")
            if frame is not None:
                encoded.append(frame.copy())
            return ["packet"]

    stream = Stream()

    class Container:
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def add_stream(self, codec, rate):
            assert codec == "libx264"
            assert float(rate) == pytest.approx(29.97)
            return stream
        def mux(self, packet):
            if failure == "mux":
                raise ValueError("Synthetic mux failure")
            packets.append(packet)

    def from_ndarray(frame, format):
        assert format == "rgb24"
        return frame

    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(
        open=lambda *args, **kwargs: Container(),
        VideoFrame=SimpleNamespace(from_ndarray=from_ndarray),
    ))
    output = tmp_path / "preview.mp4"
    source_path = str(source) if with_source else ""
    if failure:
        with pytest.raises(RuntimeError, match="Motion video render/encode failed") as caught:
            render.render_motion(path, "model.npz", "female", "0", 64, 64, output, source_path)
        assert isinstance(caught.value.__cause__, ValueError)
        assert f"Synthetic {failure}" in str(caught.value)
    else:
        frames, timing = render.render_motion(path, "model.npz", "female", "0", 64, 64, output, source_path)
        assert timing == {"frames": 2, "image_frames": 2, "frame_indices": [0, 1], "fps": 29.97}
        total_width = 192 if with_source else 128
        assert frames.shape == (2, 64, total_width, 3)
        assert frames.dtype == np.uint8
        if with_source:
            np.testing.assert_array_equal(frames[0, 40, 32], [255, 0, 0])
            np.testing.assert_array_equal(frames[1, 40, 32], [0, 0, 255])
        np.testing.assert_array_equal(np.stack(encoded), frames)
        assert len(packets) == 3  # Two frame packets, then encoder flush.
        assert stream.width == total_width and stream.height == 64
    assert closed == ([True] if with_source else [])
    assert torch.is_inference_mode_enabled() is inference_mode


def test_raster_depth_occlusion_survives_face_order_and_chunk_boundary() -> None:
    near = np.array([[-1, -1, 1], [1, -1, 1], [0, 1, 1]], dtype=np.float32)
    far = near.copy()
    far[:, 2] = 3
    vertices = np.concatenate([near, far])
    near_face = np.array([[0, 1, 2]], dtype=np.int32)
    far_face = np.array([[3, 5, 4]], dtype=np.int32)
    centre = np.array([0, 0, 0], dtype=np.float32)
    expected = render._rasterize(vertices, near_face, centre, 12, 32, 32)
    far_image = render._rasterize(vertices, far_face, centre, 12, 32, 32)
    assert not np.array_equal(expected[16, 16], far_image[16, 16])
    for faces in (
        np.concatenate([near_face, far_face]),
        np.concatenate([far_face, near_face]),
        np.concatenate([near_face, np.repeat(far_face, 512, axis=0)]),
    ):
        actual = render._rasterize(vertices, faces, centre, 12, 32, 32)
        np.testing.assert_array_equal(actual, expected)


def test_raster_draws_given_normals_across_a_split_seam() -> None:
    # Two triangles of one bent surface, split at their shared edge: each copy of the edge
    # smooths over its own face only, unless the author's normals are given.
    vertices = np.array([[-1, -1, 1], [0, -1, 1.5], [0, 1, 1.5], [0, -1, 1.5], [1, -1, 1], [0, 1, 1.5]],
                        dtype=np.float32)
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int32)
    centre = np.zeros(3, dtype=np.float32)
    computed = render._rasterize(vertices, faces, centre, 12, 32, 32)
    left, right = computed[16, 14].astype(int), computed[16, 18].astype(int)
    assert np.abs(left - right).max() > 10
    welded = np.tile(np.array([[0, 0, -1]], dtype=np.float32), (6, 1))
    given = render._rasterize(vertices, faces, centre, 12, 32, 32, welded)
    np.testing.assert_array_equal(given[16, 14], given[16, 18])
    with pytest.raises(ValueError, match="one VEC3 per vertex"):
        render._rasterize(vertices, faces, centre, 12, 32, 32, welded[:3])


@pytest.mark.parametrize("limit,expected", [(0, list(range(7))), (1, [0]), (3, [0, 3, 6]), (32, list(range(7)))])
def test_image_frame_selection_is_explicit_and_ordered(limit, expected) -> None:
    assert render.select_image_frames(7, 128, 64, limit).tolist() == expected


@pytest.mark.parametrize("limit", [-1, 1.5, True, "32", None])
def test_image_frame_selection_rejects_invalid_controls(limit) -> None:
    with pytest.raises(ValueError, match="image_frame_limit must be a non-negative integer"):
        render.select_image_frames(7, 128, 64, limit)


@pytest.mark.parametrize("limit,with_source", [(0, False), (1800, False), (0, True)])
def test_image_budget_fails_before_body_evaluation_or_output(monkeypatch, tmp_path, synthetic_motion, limit, with_source) -> None:
    path, _, _, calls = synthetic_motion(count=1800)
    output = tmp_path / "too-large.mp4"
    source = tmp_path / "source.mp4"
    source.touch()
    size = "13842.8" if with_source else "9228.5"
    with pytest.raises(ValueError, match=f"{size} MiB.*budget is 256 MiB"):
        render.render_motion(path, "model.npz", "female", "0", 320, 560, output, str(source) if with_source else "", image_frame_limit=limit)
    assert calls == []
    assert not output.exists()


@pytest.mark.parametrize("limit", [0, 5])
def test_real_pyav_preserves_legacy_pixels_and_all_frame_timing(tmp_path, synthetic_motion, limit) -> None:
    import av
    from fractions import Fraction

    path, motion, body_type, calls = synthetic_motion(count=35, fps=29.97)
    expected = legacy_preview(motion, body_type, 64, 64)
    calls.clear()
    output = tmp_path / "streamed.mp4"
    actual, timing = render.render_motion(path, "model.npz", "female", "0", 64, 64, output, image_frame_limit=limit)
    indices = timing["frame_indices"]
    np.testing.assert_array_equal(actual, expected[indices])
    assert calls == [16, 16, 3] * 3
    assert timing["frames"] == 35
    assert timing["image_frames"] == (35 if limit == 0 else 5)
    assert indices[0] == 0 and indices[-1] == 34

    # Re-encode the frozen legacy RGB frames using its exact published options.
    legacy = tmp_path / "legacy.mp4"
    with av.open(str(legacy), mode="w") as container:
        stream = container.add_stream("libx264", rate=Fraction("29.97"))
        stream.width, stream.height, stream.pix_fmt = 128, 64, "yuv420p"
        stream.options = {"crf": "20", "preset": "fast"}
        for pixels in expected:
            for packet in stream.encode(av.VideoFrame.from_ndarray(pixels, format="rgb24")):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    assert output.read_bytes() == legacy.read_bytes()
    def decoded(video):
        with av.open(str(video)) as container:
            rate = container.streams.video[0].average_rate
            frames = [(frame.pts, frame.time_base, frame.to_ndarray(format="rgb24")) for frame in container.decode(video=0)]
        return rate, frames
    rate, streamed = decoded(output)
    legacy_rate, previous = decoded(legacy)
    assert rate == legacy_rate == Fraction("29.97")
    assert len(streamed) == len(previous) == 35
    for new, old in zip(streamed, previous):
        assert new[:2] == old[:2]
        np.testing.assert_array_equal(new[2], old[2])


def test_long_clip_bounds_mesh_and_image_memory_through_real_node(monkeypatch, tmp_path, synthetic_motion) -> None:
    monkeypatch.setattr(motion_to_video, "resolve_body_model", lambda _: tmp_path / "model.npz")
    monkeypatch.setattr(motion_to_video.folder_paths, "get_output_directory", lambda: str(tmp_path))
    peaks = []
    for count in (32, 600):
        path, _, _, calls = synthetic_motion(count=count, vertex_count=10475)
        output = tmp_path / f"memory-{count}.mp4"
        monkeypatch.setattr(motion_to_video, "resolve_filepath", lambda **_: (str(output), None, None))
        tracemalloc.start()
        try:
            response = run_node(LF_MotionToVideo, motion_file=str(path), width=64, height=64)
            peaks.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
        assert response["result"][1].shape == (32, 64, 128, 3)
        assert len(response["result"][2]) == 32
        assert response["ui"]["lf_output"][0]["json"]["frames"] == count
        assert max(calls) <= 16 and sum(calls) == count * 3
        del response
    # Includes JSON parsing, bounded mesh passes, rasterization and node output
    # conversion/list creation. tracemalloc excludes native torch storage.
    assert peaks[1] < 40 * 1024**2
    assert peaks[1] < peaks[0] + 20 * 1024**2


def test_off_axis_depth_jump_follows_body_and_warns_once_in_node_history(monkeypatch, tmp_path, synthetic_motion, caplog):
    path, motion, _, _ = synthetic_motion(count=5)
    depths = [1, 1, 26, 26, 26]
    motion["camera"]["transl"] = [[0.8 * z, 0.4 * z, z - 2] for z in depths]
    write_motion(path, motion)
    output = tmp_path / "following.mp4"
    monkeypatch.setattr(motion_to_video, "resolve_body_model", lambda _: tmp_path / "model.npz")
    monkeypatch.setattr(motion_to_video.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(motion_to_video, "resolve_filepath", lambda **_: (str(output), None, None))
    response = run_node(LF_MotionToVideo, motion_file=str(path), width=128, height=192)
    summary = response["ui"]["lf_output"][0]["json"]
    assert summary["framing"] == "following"
    assert summary["warnings"] == [
        "Motion motion-5.json: camera root depth speed 750.00 m/s at frame 2; near 1.00 m, far 26.00 m (limit 10 m/s)."
    ]
    assert [record.message for record in caplog.records] == summary["warnings"]
    pixels = response["result"][1].mul(255).round().byte().numpy()
    for frame in pixels:
        for panel in (frame[:, :128], frame[:, 128:]):
            # Exclude the label strip; count the actual shaded body, not its bounds.
            rows = np.where(np.any(np.max(np.abs(panel[24:].astype(int) - [238, 239, 242]), axis=2) > 30, axis=1))[0]
            assert rows[-1] - rows[0] + 1 >= 192 / 2
    assert read_motion(path) == motion


def test_body_glb_uses_camera_transform_and_its_own_scaled_pelvis(monkeypatch, tmp_path, synthetic_motion):
    import runpy
    from pathlib import Path
    from modules.utils.helpers.motion.retarget import world_to_local_rotations
    from modules.utils.helpers.motion.retarget_glb import load_glb_target, append_glb_animation, glb_meshes
    from PIL import Image

    path, motion, _, _ = synthetic_motion()
    # Camera faces the opposite Y/Z axes. J0 is [0, 0, 2], not zero.
    motion["world"] = {key: np.zeros((3, width)).tolist() for key, width in POSE_WIDTHS.items()}
    motion["world"]["transl"] = [[1, 0, 0]] * 3
    motion["camera"]["transl"] = [[2, 0, 5]] * 3
    motion["camera"]["global_orient"] = [[np.pi, 0, 0]] * 3
    write_motion(path, motion)
    generate = runpy.run_path(str(Path(__file__).resolve().parents[4] / "scripts/quality/update_titanic_motion_coverage.py"))["synthetic_assets"]
    target = load_glb_target(generate()["rig.glb"])
    skeleton = target["skeleton"]
    local = world_to_local_rotations(skeleton["rest_rotations"], skeleton["parents"])
    solved = {"local_rotations": np.repeat(local[None], 3, axis=0),
              "root_positions": np.repeat([[0, 1, 0]], 3, axis=0), "scale": 2}
    glb_path = tmp_path / "body.glb"
    glb_path.write_bytes(append_glb_animation(target, solved, 30, "pelvis"))
    meshes, faces = render.pose_glb_meshes(motion, tmp_path / "model.npz", "female", glb_path)
    raw, _, _ = glb_meshes(glb_path)
    expected = next(raw()) / 2 * [1, -1, -1] + [1, 0, 9]
    np.testing.assert_allclose(next(meshes()), expected, atol=1e-6)
    np.testing.assert_allclose(meshes.root_positions, [[1, -.5, 9]] * 3, atol=1e-6)
    assert not np.allclose(meshes.root_positions, meshes.depth_positions)
    assert faces.shape == (1, 3)
    monkeypatch.setattr(render, "pose_meshes", lambda *_: pytest.fail("GLB override used sample body"))
    source = tmp_path / "source.mp4"
    source.touch()
    def source_frames(*_):
        yield from (Image.new("RGB", (64, 64), "red") for _ in range(3))
    monkeypatch.setattr(render, "_source_frames", source_frames)
    frames, timing = render.render_motion(path, tmp_path / "model.npz", "female", "0", 64, 64,
                                          tmp_path / "glb-preview.mp4", str(source), body_glb=str(glb_path))
    assert frames.shape == (3, 64, 192, 3) and timing["frames"] == 3
    assert timing["normals"] == ("stored" if raw.normals == "stored" else "faces")
    np.testing.assert_array_equal(frames[:, 40, 32], [[255, 0, 0]] * 3)
    assert "ground" not in timing
    grounded, timing = render.render_motion(path, tmp_path / "model.npz", "female", "0", 64, 64,
                                            tmp_path / "glb-ground.mp4", body_glb=str(glb_path), ground=True)
    assert timing["ground"] == {"camera_pitch_degrees": [0.0, 0.0], "feet_from_floor_m": [0.0, 0.0]}
    assert np.any(grounded[0, :, :, 2].astype(int) - grounded[0, :, :, 0] > 10)  # the disc's cool grey
    assert np.any(frames[:, 24:, 64:] != [238, 239, 242])


def test_failed_glb_override_never_falls_back(monkeypatch, tmp_path, synthetic_motion):
    path, _, _, _ = synthetic_motion()
    monkeypatch.setattr(render, "pose_meshes", lambda *_: pytest.fail("Failed override used sample body"))
    with pytest.raises(ValueError, match="Body GLB.*missing.glb"):
        render.render_motion(path, tmp_path / "model.npz", "female", "0", 64, 64,
                             tmp_path / "failed.mp4", body_glb=str(tmp_path / "missing.glb"))
    assert not (tmp_path / "failed.mp4").exists()


@pytest.mark.parametrize("asked", [
    {},
    {"body": "male", "betas": "1", "width": 66, "height": 68, "source_video": "clip.mp4", "image_frame_limit": 7,
     "body_glb": "rig.glb", "ground": True, "ui_widget": "ignored"},
])
def test_node_hands_the_renderer_every_setting_and_gives_and_sends_what_it_drew(monkeypatch, tmp_path, heard,
                                                                                 asked) -> None:
    import folder_paths

    drawn = np.arange(2 * 4 * 6 * 3, dtype=np.uint8).reshape(2, 4, 6, 3)
    calls = []
    monkeypatch.setattr(motion_to_video, "resolve_body_model", lambda body: tmp_path / f"{body}.npz")
    monkeypatch.setattr(motion_to_video.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(motion_to_video, "resolve_filepath", lambda **_: (str(tmp_path / "preview.mp4"), None, None))
    monkeypatch.setattr(motion_to_video, "render_motion", lambda *args: calls.append(args) or (drawn, {"frames": 9}))
    response = run_node(LF_MotionToVideo, motion_file="motion.json", node_id="6", **asked)

    given = Path(folder_paths.get_input_directory()).resolve()
    body, betas = asked.get("body", "female"), asked.get("betas", "0.5,-1.5")
    source = str(given / "clip.mp4") if asked else ""
    glb = str(given / "rig.glb") if asked else ""
    assert calls == [(str(given / "motion.json"), tmp_path / f"{body}.npz", body, betas, asked.get("width", 320),
                      asked.get("height", 560), str(tmp_path / "preview.mp4"), source,
                      asked.get("image_frame_limit", 32), glb, asked.get("ground", False))]
    summary = {"video_file": "preview.mp4", "frames": 9, "body": body, "betas": betas, **({"body_glb": glb} if glb else {})}
    payload = {"value": json.dumps(summary), "json": summary, "file_names": ["preview.mp4"]}
    assert response["ui"] == {"lf_output": [payload]}
    video, batch, frames = response["result"]
    assert video == str(tmp_path / "preview.mp4")
    assert batch.dtype == torch.float32 and torch.equal(batch, torch.from_numpy(drawn.copy()).float() / 255)
    assert len(frames) == 2 and all(torch.equal(frame, batch[at:at + 1]) for at, frame in enumerate(frames))
    assert heard == [("lf-motiontovideo", {**payload, "node": "6"})]


@pytest.mark.parametrize("name", ["motion_file", "source_video", "body_glb"])
def test_a_path_outside_the_roots_is_refused_before_rendering(monkeypatch, tmp_path, tmp_path_factory, name) -> None:
    from modules.utils.allowed_path import PathOutsideRoots

    outside = tmp_path_factory.mktemp("outside") / "file"
    outside.write_bytes(b"x")
    (tmp_path / "motion.json").write_bytes(b"x")
    monkeypatch.setattr(motion_to_video, "resolve_body_model", lambda _: tmp_path / "model.npz")
    monkeypatch.setattr(motion_to_video.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(motion_to_video, "resolve_filepath", lambda **_: (str(tmp_path / "preview.mp4"), None, None))
    monkeypatch.setattr(motion_to_video, "render_motion", lambda *_: pytest.fail("an outside path reached the renderer"))
    inputs = {"motion_file": str(tmp_path / "motion.json"), name: str(outside)}
    with pytest.raises(PathOutsideRoots, match=rf"^{name}: .*lf_nodes_roots"):
        run_node(LF_MotionToVideo, **inputs)


@pytest.fixture
def mannequin_preview(monkeypatch, tmp_path):
    """Render the still mannequin, and keep what each view drew: the body, the floor under it and the raw pixels."""
    def preview(pitches, ground=True, betas="0", **motion):
        monkeypatch.setitem(sys.modules, "smplx", SimpleNamespace(SMPLX=StillBody))
        path = tmp_path / "still.json"
        write_motion(path, still_motion(pitches, **motion))
        drawn, rasterize = [], render._rasterize

        def draw(view, faces, centre, scale, width, height, normals=None, scenery=None):
            pixels = rasterize(view, faces, centre, scale, width, height, normals, scenery)
            column = ((view[:, 0] - centre[0]) * scale + width / 2).astype(int)
            drawn.append(SimpleNamespace(body=view, floor=scenery and scenery[0], pixels=pixels.astype(int), column=column))
            return pixels

        with monkeypatch.context() as patched:
            patched.setattr(render, "_rasterize", draw)
            frames, timing = render.render_motion(path, "made-up.npz", "female", betas, 160, 280, tmp_path / "still.mp4", ground=ground)
        return drawn, frames, timing
    return preview


def lean(view):
    """Degrees the mannequin's own upright tips sideways in the picture."""
    rest = np.column_stack([StillBody.rest, np.ones(len(StillBody.rest))]).astype(float)
    across, down, _ = np.linalg.lstsq(rest, view.body.astype(float), rcond=None)[0][1]
    return np.degrees(np.arctan2(across, -down))


def stands_on_the_disc(view, pitch):
    """Both soles lie in the disc's plane and inside its rim, nothing is under it, and the picture shows no gap."""
    rim = view.floor[:render._Ground.SIDES].astype(float)
    middle = rim.mean(axis=0)
    up = np.cross(rim[18] - middle, rim[0] - middle)
    up /= np.linalg.norm(up)
    # Level: a camera looking down by ``pitch`` sees the floor's upright tilted toward it by that much and no way else.
    np.testing.assert_allclose(up, [0, -np.cos(np.deg2rad(pitch)), -np.sin(np.deg2rad(pitch))], atol=1e-5)
    heights = (view.body - middle) @ up
    assert heights.min() > -1e-4
    # The body is warm grey and the disc cool: under the flat of each sole, the next pixel down is the disc.
    body = view.pixels[:, :, 0] - view.pixels[:, :, 2] > 3
    disc = view.pixels[:, :, 2] - view.pixels[:, :, 0] > 6
    lowest = body.shape[0] - 1 - body[::-1].argmax(axis=0)
    for side in (1, -1):
        sole = (StillBody.rest[:, 1] == np.float32(SOLE)) & (StillBody.rest[:, 0] * side > 0)
        assert sole.any()
        np.testing.assert_allclose(heights[sole], 0, atol=1e-4)
        assert np.linalg.norm(view.body[sole] - middle, axis=1).max() < np.linalg.norm(rim[0] - middle)
        columns = np.arange(view.column[sole].min() + 1, view.column[sole].max())
        assert len(columns) > 10
        assert disc[lowest[columns] + 1, columns].all()


@pytest.mark.parametrize("pitch", [0, 3, 12])
def test_the_mannequin_stands_on_its_floor_whatever_the_camera_looks_down_by(mannequin_preview, pitch) -> None:
    drawn, _, timing = mannequin_preview([pitch, pitch])
    assert len(drawn) == 4  # two frames, each as the camera sees it and turned by 45 degrees
    for view in drawn:
        stands_on_the_disc(view, pitch)
        assert abs(lean(view)) < 0.01
    assert timing["ground"] == {"camera_pitch_degrees": [pitch, pitch], "feet_from_floor_m": [0.0, 0.0]}


def test_the_floor_is_off_until_asked_and_then_the_preview_is_the_published_one(mannequin_preview) -> None:
    drawn, frames, timing = mannequin_preview([12, 12], ground=False)
    np.testing.assert_array_equal(frames, legacy_preview(still_motion([12, 12]), StillBody, 160, 280))
    assert "ground" not in timing
    assert all(view.floor is None for view in drawn)
    # What the floor is for: today's turned view goes around the camera's vertical, so the mannequin tips over.
    assert abs(lean(drawn[0])) < 0.01
    assert abs(lean(drawn[1])) == pytest.approx(8.55, abs=0.01)


def test_the_floor_follows_a_camera_that_tilts_and_a_body_of_another_shape(mannequin_preview) -> None:
    pitches = [0, 3, 12]
    drawn, _, timing = mannequin_preview(pitches, betas="2", floor=0.4)
    for index, view in enumerate(drawn):
        stands_on_the_disc(view, pitches[index // 2])
    assert timing["ground"] == {"camera_pitch_degrees": [0.0, 12.0], "feet_from_floor_m": [0.0, 0.0]}


def test_the_floor_reaches_under_a_body_that_travels(mannequin_preview) -> None:
    drawn, _, timing = mannequin_preview([12] * 4, stride=2.0)
    assert timing["framing"] == "following"
    for view in drawn:
        stands_on_the_disc(view, 12)
        assert abs(lean(view)) < 0.01


def test_a_camera_that_looks_up_sees_the_feet_through_the_floor(mannequin_preview) -> None:
    drawn, _, timing = mannequin_preview([-12])
    bare, _, _ = mannequin_preview([-12], ground=False)
    assert timing["ground"]["camera_pitch_degrees"] == [-12.0, -12.0]
    for view in drawn:
        assert abs(lean(view)) < 0.01
        body = view.pixels[:, :, 0] - view.pixels[:, :, 2] > 3
        disc = view.pixels[:, :, 2] - view.pixels[:, :, 0] > 6
        soles = np.flatnonzero(body.any(axis=1)).max()
        assert disc[soles + 1:].any() and disc[:soles].any()
    # As much of the body as without a floor, drawn a little smaller to make room for the disc.
    seen = [(view.pixels[:, :, 0] - view.pixels[:, :, 2] > 3).sum() for view in (drawn[0], bare[0])]
    height = [np.ptp(np.flatnonzero((view.pixels[:, :, 0] - view.pixels[:, :, 2] > 3).any(axis=1))) for view in (drawn[0], bare[0])]
    assert seen[0] / height[0] ** 2 == pytest.approx(seen[1] / height[1] ** 2, rel=0.02)


def test_a_hop_and_a_dip_leave_the_floor_where_the_mannequin_stands(mannequin_preview, monkeypatch) -> None:
    motion = still_motion([3] * 5)
    for frame, height in ((3, 0.05), (4, -0.04)):
        moved = still_motion([3] * 5, floor=height)
        for space in ("world", "camera"):
            motion[space]["transl"][frame] = moved[space]["transl"][frame]
    monkeypatch.setitem(globals(), "still_motion", lambda *_: motion)
    drawn, _, timing = mannequin_preview([3] * 5)
    for view in drawn[:6]:
        stands_on_the_disc(view, 3)
    assert timing["ground"]["feet_from_floor_m"] == [-0.04, 0.05]


def test_the_node_shows_the_floor_in_its_widget_and_its_frames_in_view_images(monkeypatch, tmp_path) -> None:
    monkeypatch.setitem(sys.modules, "smplx", SimpleNamespace(SMPLX=StillBody))
    path = tmp_path / "still.json"
    write_motion(path, still_motion([0, 3, 12]))
    monkeypatch.setattr(motion_to_video, "resolve_body_model", lambda _: tmp_path / "made-up.npz")
    monkeypatch.setattr(motion_to_video.folder_paths, "get_output_directory", lambda: str(tmp_path))
    monkeypatch.setattr(motion_to_video, "resolve_filepath", lambda **_: (str(tmp_path / "preview.mp4"), None, None))
    response = run_node(LF_MotionToVideo, motion_file=str(path), width=128, height=192, ground=True)
    payload = response["ui"]["lf_output"][0]
    assert json.loads(payload["value"])["ground"] == {"camera_pitch_degrees": [0.0, 12.0], "feet_from_floor_m": [0.0, 0.0]}
    shown = []
    monkeypatch.setattr("modules.nodes.image.view_images.create_cached_masonry_node",
                        lambda image, index, label: shown.append(image) or {"id": str(index), "value": label})
    run_node(LF_ViewImages, image=response["result"][2])
    assert len(shown) == 3
    torch.testing.assert_close(torch.cat([image.reshape(1, 192, 256, 3) for image in shown]), response["result"][1])
