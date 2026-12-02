"""Template match scores for a small HUD crop.

Matching uses pixels the OS already composited. Nothing here attaches to a
game process.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

# Scores at or above this count as the calibrated chest cue.
DEFAULT_THRESHOLD = 0.80
# An ammo-box sample this close to the chest score rejects the frame.
DEFAULT_IGNORE_MARGIN = 0.05


def to_gray(image: np.ndarray) -> np.ndarray:
    array = np.asarray(image)
    if array.size == 0:
        raise ValueError("empty image")
    if array.ndim == 2:
        return array
    if array.ndim != 3 or array.shape[2] not in (3, 4):
        raise ValueError("image must be gray, BGR, or BGRA")
    if array.shape[2] == 4:
        return cv2.cvtColor(array, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(array, cv2.COLOR_BGR2GRAY)


def to_bgr(image: np.ndarray) -> np.ndarray:
    array = np.asarray(image)
    if array.ndim == 2:
        return cv2.cvtColor(array, cv2.COLOR_GRAY2BGR)
    if array.ndim != 3 or array.shape[2] not in (3, 4):
        raise ValueError("image must be gray, BGR, or BGRA")
    if array.shape[2] == 4:
        return cv2.cvtColor(array, cv2.COLOR_BGRA2BGR)
    return array


def _fit_template(frame: np.ndarray, template: np.ndarray) -> np.ndarray:
    frame_h, frame_w = frame.shape[:2]
    template_h, template_w = template.shape[:2]
    if template_h <= frame_h and template_w <= frame_w:
        return template
    scale = min(frame_h / template_h, frame_w / template_w)
    if scale <= 0:
        raise ValueError("empty frame")
    width = max(1, min(frame_w, int(template_w * scale)))
    height = max(1, min(frame_h, int(template_h * scale)))
    return cv2.resize(template, (width, height), interpolation=cv2.INTER_AREA)


def score_template(frame: np.ndarray, template: np.ndarray) -> float:
    """Return the best normalized correlation of template inside frame, from -1 to 1."""
    if frame is None or template is None:
        raise ValueError("frame and template are required")
    gray_frame = to_gray(frame)
    gray_template = to_gray(template)
    if gray_frame.size == 0 or gray_template.size == 0:
        raise ValueError("empty image")
    # A flat crop correlates with everything. Treat it as no match.
    if float(np.std(gray_template)) < 1.0:
        return 0.0
    fitted = _fit_template(gray_frame, gray_template)
    result = cv2.matchTemplate(gray_frame, fitted, cv2.TM_CCOEFF_NORMED)
    if result.size == 0:
        return 0.0
    score = float(result.max())
    if score != score:  # NaN from a flat template against a flat frame
        return 0.0
    return score


def is_match(frame: np.ndarray, template: np.ndarray, threshold: float = DEFAULT_THRESHOLD) -> bool:
    return score_template(frame, template) >= threshold


def best_ignore_score(frame: np.ndarray, templates: list[np.ndarray]) -> float:
    """Highest ammo-box / ignore score, or -1 when there is no ignore sample."""
    if not templates:
        return -1.0
    return max(score_template(frame, template) for template in templates)


def classify_cue(
    chest_score: float,
    ignore_score: float,
    threshold: float = DEFAULT_THRESHOLD,
    margin: float = DEFAULT_IGNORE_MARGIN,
) -> str:
    """Return ``chest``, ``ignore``, or ``none``.

    An ignore sample that matches, and is better than the chest sample or
    within ``margin`` of it, rejects the frame. A chest cue does not require
    an interact-key hold.
    """
    chest = chest_score if math.isfinite(chest_score) and chest_score > 0 else 0.0
    ignore = ignore_score if math.isfinite(ignore_score) and ignore_score > 0 else 0.0
    ignore_matches = ignore >= threshold
    ignore_competes = ignore + margin >= chest
    if ignore_matches and ignore_competes:
        return "ignore"
    if chest >= threshold:
        return "chest"
    return "none"


def decode_image(data: bytes) -> np.ndarray:
    array = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError("could not read image")
    return image


def encode_png(image: np.ndarray) -> bytes:
    ok, buffer = cv2.imencode(".png", to_bgr(image))
    if not ok:
        raise ValueError("could not encode image")
    return buffer.tobytes()


def crop_image(image: np.ndarray, x: int, y: int, width: int, height: int) -> np.ndarray:
    return image[y : y + height, x : x + width].copy()
