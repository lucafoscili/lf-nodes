from __future__ import annotations

import torch

from modules.nodes.image import multiple_image_resize_for_web
from modules.tests.page import heard  # noqa: F401
from modules.tests.run_node import run_node


def test_multiple_resize_returns_scalar_name_list_companion_and_history(
    monkeypatch,
    heard,
) -> None:
    monkeypatch.setattr(
        multiple_image_resize_for_web.Image.Image,
        "resize",
        lambda self, *_args, **_kwargs: self.copy(),
    )
    response = run_node(
        multiple_image_resize_for_web.LF_MultipleImageResizeForWeb,
        image=[torch.zeros((1, 2, 3, 3), dtype=torch.float32)],
        file_name=["sample.png"],
        node_id="resize-web",
    )
    result = response["result"]

    assert isinstance(result[2], str)
    assert result[2] == "sample"
    assert isinstance(result[3], list)
    assert result[3][0] == "sample"
    assert len(result[1]) == len(result[3]) == 9
    [payload] = response["ui"]["lf_output"]
    assert heard == [("lf-multipleimageresizeforweb", {**payload, "node": "resize-web"})]


def test_multiple_resize_rejects_filename_mismatch() -> None:
    try:
        run_node(
            multiple_image_resize_for_web.LF_MultipleImageResizeForWeb,
            image=[torch.zeros((2, 2, 3, 3), dtype=torch.float32)],
            file_name=["only-one.png"],
        )
    except ValueError as error:
        assert "exactly one name" in str(error)
    else:
        raise AssertionError("filename mismatch should fail before resizing")
