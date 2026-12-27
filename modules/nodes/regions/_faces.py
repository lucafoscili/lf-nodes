"""What the two face nodes share: the settings of the detector they both run."""

from comfy_api.latest import io


def detector_inputs(det_size: int) -> tuple[io.Input, io.Input]:
    """The detector's canvas, ``det_size`` unless said otherwise, and the confidence it asks for."""

    return (
        io.Int.Input("det_size", default=det_size, min=160, max=2048, step=32,
                     tooltip="Detector canvas; raise it for small faces in large frames."),
        io.Float.Input("score_threshold", default=0.5, min=0.05, max=0.99, step=0.01,
                       tooltip="Minimum detector confidence."),
    )
