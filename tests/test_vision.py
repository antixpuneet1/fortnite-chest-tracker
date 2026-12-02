import math

import numpy as np
import pytest

from chesttracker.engine.vision import (
    crop_image,
    decode_image,
    encode_png,
    is_match,
    score_template,
)


def _badge() -> np.ndarray:
    image = np.zeros((24, 48, 3), dtype=np.uint8)
    image[:, :] = (18, 18, 22)
    image[4:20, 4:44] = (40, 170, 230)
    image[8:16, 10:18] = (250, 250, 250)
    image[7:12, 24:40] = (20, 20, 20)
    return image


def test_template_is_found_inside_a_larger_frame_and_rejected_on_noise():
    template = _badge()
    frame = np.zeros((160, 240, 3), dtype=np.uint8)
    frame[:, :] = (12, 12, 14)
    frame[90:114, 150:198] = template
    hit = score_template(frame, template)
    assert hit > 0.95
    assert is_match(frame, template, 0.9)
    rng = np.random.default_rng(4)
    noise = rng.integers(0, 40, size=frame.shape, dtype=np.uint8)
    assert score_template(noise, template) < 0.8


def test_brightness_shift_and_bgra_still_match():
    template = _badge()
    brighter = np.clip(template.astype(np.int16) + 15, 0, 255).astype(np.uint8)
    assert score_template(brighter, template) > 0.9
    bgra = cv_bgra(template)
    assert score_template(bgra, template) > 0.95


def test_flat_images_do_not_produce_nan():
    frame = np.full((30, 40, 3), 20, dtype=np.uint8)
    template = np.full((10, 12, 3), 20, dtype=np.uint8)
    score = score_template(frame, template)
    assert math.isfinite(score)
    assert score == 0.0


def test_oversized_template_does_not_crash():
    template = _badge()
    big = np.repeat(np.repeat(template, 3, axis=0), 3, axis=1)
    frame = template.copy()
    score = score_template(frame, big)
    assert math.isfinite(score)


def test_png_roundtrip_and_crop():
    template = _badge()
    restored = decode_image(encode_png(template))
    assert restored.shape == template.shape
    assert score_template(restored, template) > 0.99
    frame = np.zeros((80, 90, 3), dtype=np.uint8)
    frame[10:34, 20:68] = template
    cropped = crop_image(frame, 20, 10, 48, 24)
    assert cropped.shape == (24, 48, 3)
    assert score_template(cropped, template) > 0.99


def test_empty_image_is_rejected():
    with pytest.raises(ValueError):
        score_template(np.zeros((0, 10, 3), dtype=np.uint8), _badge())


def cv_bgra(image: np.ndarray) -> np.ndarray:
    alpha = np.full(image.shape[:2] + (1,), 255, dtype=np.uint8)
    return np.concatenate([image, alpha], axis=2)
