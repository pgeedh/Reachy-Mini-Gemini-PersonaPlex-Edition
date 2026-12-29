"""Face detection for the real camera: pixels in, angular offset out."""

from __future__ import annotations

import numpy as np


class FaceDetector:
    """OpenCV's bundled Haar cascade. Small and dependency-free, not state of the art."""

    def __init__(self, half_fov=(35.0, 22.0), width: int = 640):
        import cv2

        self.cv2 = cv2
        self.half_fov = half_fov  # approximate; calibrate for your lens
        self.width = width
        self.cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )

    def offset(self, frame: np.ndarray) -> np.ndarray | None:
        """(yaw, pitch) in degrees of the largest face from the image centre, or None."""
        scale = self.width / frame.shape[1]
        small = self.cv2.resize(frame, None, fx=scale, fy=scale)
        gray = self.cv2.cvtColor(small, self.cv2.COLOR_BGR2GRAY)
        faces = self.cascade.detectMultiScale(gray, 1.1, 5, minSize=(40, 40))
        if len(faces) == 0:
            return None
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        height, width = gray.shape
        return pixel_to_offset((x + w / 2, y + h / 2), (width, height), self.half_fov)


def pixel_to_offset(pixel, size, half_fov) -> np.ndarray:
    """Pinhole model. Image right is negative yaw, image down is positive pitch."""
    u = 2 * pixel[0] / size[0] - 1
    v = 2 * pixel[1] / size[1] - 1
    tan = np.tan(np.deg2rad(half_fov))
    return np.rad2deg([-np.arctan(u * tan[0]), np.arctan(v * tan[1])])
