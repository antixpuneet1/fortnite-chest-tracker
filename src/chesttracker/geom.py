"""Screen-region math for calibration crops."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Region:
    left: int
    top: int
    width: int
    height: int

    def as_mss(self) -> dict[str, int]:
        return {
            "left": int(self.left),
            "top": int(self.top),
            "width": int(self.width),
            "height": int(self.height),
        }

    def to_dict(self) -> dict[str, int]:
        return {
            "left": int(self.left),
            "top": int(self.top),
            "width": int(self.width),
            "height": int(self.height),
        }

    @classmethod
    def from_dict(cls, raw: object) -> Region | None:
        if not isinstance(raw, dict):
            return None
        try:
            region = cls(
                left=int(raw["left"]),
                top=int(raw["top"]),
                width=int(raw["width"]),
                height=int(raw["height"]),
            )
        except (KeyError, TypeError, ValueError):
            return None
        if region.width < 1 or region.height < 1:
            return None
        return region


def clamp_crop(
    x: int,
    y: int,
    width: int,
    height: int,
    image_width: int,
    image_height: int,
    min_size: int = 12,
) -> tuple[int, int, int, int] | None:
    x = max(0, int(x))
    y = max(0, int(y))
    if image_width < 1 or image_height < 1 or x >= image_width or y >= image_height:
        return None
    width = min(int(width), image_width - x)
    height = min(int(height), image_height - y)
    if width < min_size or height < min_size:
        return None
    return x, y, width, height


def selection_from_points(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    image_width: int,
    image_height: int,
) -> tuple[int, int, int, int] | None:
    left, right = sorted((int(x0), int(x1)))
    top, bottom = sorted((int(y0), int(y1)))
    return clamp_crop(left, top, right - left, bottom - top, image_width, image_height)


def screen_region(origin: tuple[int, int], x: int, y: int, width: int, height: int) -> Region:
    return Region(origin[0] + x, origin[1] + y, width, height)


def fit_scale(image_width: int, image_height: int, view_width: int, view_height: int) -> float:
    if image_width <= 0 or image_height <= 0 or view_width <= 0 or view_height <= 0:
        return 1.0
    return min(view_width / image_width, view_height / image_height, 1.0)


def format_region(region: Region | None) -> str:
    if region is None:
        return "Not set"
    return f"{region.width}×{region.height} at ({region.left}, {region.top})"
