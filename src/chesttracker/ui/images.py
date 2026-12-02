"""Convert captured frames into Qt images."""

from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtGui import QImage


def numpy_to_qimage(image: np.ndarray) -> QImage:
    array = np.asarray(image)
    if array.ndim == 2:
        gray = np.ascontiguousarray(array)
        height, width = gray.shape
        raw = gray.tobytes()
        qt_image = QImage(
            raw,
            width,
            height,
            int(gray.strides[0]),
            QImage.Format.Format_Grayscale8,
        )
        return qt_image.copy()
    if array.ndim != 3 or array.shape[2] not in (3, 4):
        raise ValueError("image must be gray, BGR, or BGRA")
    if array.shape[2] == 4:
        converted = cv2.cvtColor(array, cv2.COLOR_BGRA2RGBA)
        fmt = QImage.Format.Format_RGBA8888
    else:
        converted = cv2.cvtColor(array, cv2.COLOR_BGR2RGB)
        fmt = QImage.Format.Format_RGB888
    pixels = np.ascontiguousarray(converted)
    height, width = pixels.shape[:2]
    raw = pixels.tobytes()
    qt_image = QImage(raw, width, height, int(pixels.strides[0]), fmt)
    return qt_image.copy()
