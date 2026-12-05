"""CameraNode abre la cámara por ruta (no por índice), así acepta alias de udev."""

import cv2
import pytest

from agent.camera import camera_node
from agent.camera.camera_node import CameraNode
from agent.domain.publisher_info import TopicInfo


class _FakeCapture:
    def __init__(self, opened: bool) -> None:
        self.opened = opened
        self.args: tuple[object, ...] = ()

    def isOpened(self) -> bool:  # noqa: N802 (API de OpenCV)
        return self.opened

    def release(self) -> None:
        pass


def _patch_capture(monkeypatch: pytest.MonkeyPatch, *, opened: bool) -> _FakeCapture:
    fake = _FakeCapture(opened)

    def factory(*args: object) -> _FakeCapture:
        fake.args = args
        return fake

    monkeypatch.setattr(camera_node.cv2, "VideoCapture", factory)
    return fake


@pytest.mark.parametrize(
    "device",
    ["/dev/webcam", "/dev/video0", "/dev/v4l/by-id/usb-046d_HD_Pro_Webcam_C920_X-video-index0"],
)
def test_abre_la_ruta_tal_cual_con_v4l2(monkeypatch: pytest.MonkeyPatch, device: str) -> None:
    fake = _patch_capture(monkeypatch, opened=True)

    _ = CameraNode(camera_device=device, publisher_info=TopicInfo(topic="t", qos_profile=10))

    assert fake.args == (device, cv2.CAP_V4L2)


def test_falla_si_la_camara_no_abre(monkeypatch: pytest.MonkeyPatch) -> None:
    _ = _patch_capture(monkeypatch, opened=False)

    with pytest.raises(RuntimeError, match="/dev/webcam"):
        _ = CameraNode(camera_device="/dev/webcam", publisher_info=TopicInfo(topic="t", qos_profile=10))
