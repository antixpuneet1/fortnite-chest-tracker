"""A short two-note chime played when the chest goal is reached."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path


def synthesize_chime(path: Path) -> None:
    framerate = 22050

    def tone(frequency: float, seconds: float, volume: float) -> list[int]:
        count = int(framerate * seconds)
        samples: list[int] = []
        attack = framerate * 0.015
        release = framerate * 0.06
        for index in range(count):
            envelope = min(1.0, index / attack) * min(1.0, (count - index) / release)
            value = math.sin(2 * math.pi * frequency * index / framerate) * volume * envelope
            samples.append(int(max(-1.0, min(1.0, value)) * 32767))
        return samples

    samples = tone(784.0, 0.12, 0.22) + tone(1174.0, 0.22, 0.18)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(framerate)
        handle.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))


class Chime:
    def __init__(self, path: Path) -> None:
        self.path = path
        if not path.exists():
            synthesize_chime(path)
        self._effect = None

    def play(self) -> None:
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect
        except Exception:
            self._play_winsound()
            return
        if self._effect is None:
            effect = QSoundEffect()
            effect.setSource(QUrl.fromLocalFile(str(self.path)))
            effect.setVolume(0.28)
            self._effect = effect
        self._effect.play()

    def _play_winsound(self) -> None:
        try:
            import winsound

            winsound.PlaySound(  # type: ignore[attr-defined]
                str(self.path),
                winsound.SND_FILENAME | winsound.SND_ASYNC,  # type: ignore[attr-defined]
            )
        except Exception:
            return
