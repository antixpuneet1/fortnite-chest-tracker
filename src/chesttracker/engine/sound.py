"""Chest-sound fingerprinting on audio the PC is already playing.

A calibrated chest open or break becomes a short log-frequency spectrogram.
Later audio is scored with normalized cross-correlation against that
template. A sustained golden-chest hum has almost no onset, and a short ammo
click does not share the template's shape, so neither one counts.

The capture side is a WASAPI speaker loopback. This module never opens a
microphone and never touches the game process.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_LOG = logging.getLogger(__name__)

SAMPLE_RATE = 16000
N_FFT = 512
HOP = 128
N_BANDS = 24
TEMPLATE_FRAMES = 36
TEMPLATE_VERSION = 1
# Same chest: the sound, the Chest XP popup, and a +1 tap land together.
SOUND_DEDUPE_S = 2.5
DETECTOR_COOLDOWN_S = 1.15
# Ignore near-silence so the match work stays idle between fights.
MIN_RMS = 0.008

TEMPLATE_SECONDS = TEMPLATE_FRAMES * HOP / SAMPLE_RATE


def threshold_for_sensitivity(sensitivity: float) -> float:
    """Map a 0–1 sensitivity slider onto a correlation threshold.

    Higher sensitivity accepts a weaker match. 0 is strict, 1 is loose.
    """
    level = min(1.0, max(0.0, float(sensitivity)))
    return round(0.84 - level * 0.26, 3)


def detection_enabled(*, enabled: bool, calibrated: bool) -> bool:
    """Sound detection stays off until a template exists and the user opts in."""
    return bool(enabled) and bool(calibrated)


def _band_edges() -> list[tuple[int, int]]:
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / SAMPLE_RATE)
    edges = np.geomspace(110.0, 6200.0, N_BANDS + 1)
    slices: list[tuple[int, int]] = []
    for low, high in zip(edges[:-1], edges[1:], strict=True):
        indexes = np.nonzero((freqs >= low) & (freqs < high))[0]
        if indexes.size == 0:
            center = int(np.argmin(np.abs(freqs - (low + high) / 2.0)))
            slices.append((center, center + 1))
        else:
            slices.append((int(indexes[0]), int(indexes[-1]) + 1))
    return slices


_BANDS = _band_edges()
_WINDOW = np.hanning(N_FFT)


def as_mono(samples: np.ndarray) -> np.ndarray:
    array = np.asarray(samples, dtype=np.float64)
    if array.ndim == 2:
        array = array.mean(axis=1)
    elif array.ndim != 1:
        raise ValueError("audio must be mono or a frame of channels")
    return np.nan_to_num(array, nan=0.0, posinf=0.0, neginf=0.0)


def resample_mono(samples: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Resample a mono signal. Integer ratios are decimated, others interpolated."""
    audio = as_mono(samples)
    if audio.size == 0 or src_rate <= 0 or dst_rate <= 0:
        return np.zeros(0, dtype=np.float32)
    if src_rate == dst_rate:
        return audio.astype(np.float32)
    if src_rate % dst_rate == 0:
        return audio[:: src_rate // dst_rate].astype(np.float32)
    dst_count = int(round(audio.size * dst_rate / src_rate))
    if dst_count <= 1 or audio.size <= 1:
        return np.zeros(0, dtype=np.float32)
    source_x = np.arange(audio.size, dtype=np.float64)
    dest_x = np.linspace(0.0, audio.size - 1, dst_count)
    return np.interp(dest_x, source_x, audio).astype(np.float32)


def pcm16_to_mono_float(raw: bytes, channels: int) -> np.ndarray:
    if channels < 1:
        raise ValueError("channels must be positive")
    pcm = np.frombuffer(raw, dtype="<i2")
    usable = pcm.size - (pcm.size % channels)
    if usable <= 0:
        return np.zeros(0, dtype=np.float32)
    audio = pcm[:usable].astype(np.float32) / 32768.0
    if channels == 1:
        return audio
    return audio.reshape(-1, channels).mean(axis=1).astype(np.float32)


def _rms(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples))))


def spectrogram(samples: np.ndarray) -> np.ndarray:
    """Log-band spectrogram, peak-normalized so loudness does not decide the match."""
    audio = as_mono(samples)
    if audio.size < N_FFT or _rms(audio) < MIN_RMS:
        return np.zeros((0, N_BANDS), dtype=np.float64)
    emphasized = np.empty_like(audio)
    emphasized[0] = audio[0]
    emphasized[1:] = audio[1:] - 0.97 * audio[:-1]
    peak = float(np.max(np.abs(emphasized)))
    if peak < 1e-8:
        return np.zeros((0, N_BANDS), dtype=np.float64)
    emphasized /= peak
    rows: list[np.ndarray] = []
    for start in range(0, emphasized.size - N_FFT + 1, HOP):
        frame = emphasized[start : start + N_FFT] * _WINDOW
        magnitude = np.abs(np.fft.rfft(frame))
        bands = np.empty(N_BANDS, dtype=np.float64)
        for index, (low, high) in enumerate(_BANDS):
            bands[index] = float(magnitude[low:high].mean()) if high > low else 0.0
        rows.append(np.log1p(bands))
    if not rows:
        return np.zeros((0, N_BANDS), dtype=np.float64)
    return np.stack(rows)


def _profile(bands: np.ndarray) -> dict[str, float]:
    """Onset shape of one spectrogram slice.

    A chest is loud at the attack and then falls away. A golden-chest hum
    stays flat, and an ammo click is gone within a few frames.
    """
    empty = {
        "depth": 0.0,
        "sustain": 0.0,
        "peak_at": 0.0,
        "flux_peak": 0.0,
        "flux_median": 0.0,
        "flux_at": 0.0,
        "frames": float(bands.shape[0]),
    }
    if bands.shape[0] < 2:
        return empty
    energy = bands.mean(axis=1)
    peak = float(energy.max())
    floor = float(np.percentile(energy, 20))
    # How long the loud part lasts. A hum stays near its peak the whole time.
    sustain_floor = peak - 0.75
    delta = np.diff(bands, axis=0)
    np.maximum(delta, 0.0, out=delta)
    flux = delta.mean(axis=1)
    return {
        "depth": peak - floor,
        "sustain": float(np.count_nonzero(energy >= sustain_floor)),
        "peak_at": float(np.argmax(energy)),
        "flux_peak": float(flux.max()),
        "flux_median": float(np.median(flux)),
        "flux_at": float(int(np.argmax(flux)) + 1),
        "frames": float(bands.shape[0]),
    }


def _ncc(left: np.ndarray, right: np.ndarray) -> float:
    a = left.ravel().astype(np.float64)
    b = right.ravel().astype(np.float64)
    if a.size == 0 or a.size != b.size:
        return 0.0
    a = a - a.mean()
    b = b - b.mean()
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-8:
        return 0.0
    return float(np.dot(a, b) / denom)


def _has_chest_onset(profile: dict[str, float], template: SoundTemplate) -> bool:
    """Reject the steady golden hum and short ammo-box clicks."""
    frames = profile["frames"]
    if frames < 8 or profile["depth"] < 0.42:
        return False
    sustain = profile["sustain"]
    if sustain < 6 or sustain > frames * 0.80:
        return False
    if template.span >= 6 and sustain < max(5.0, template.span * 0.45):
        return False
    onset_near_front = profile["peak_at"] <= max(8.0, frames / 5.0)
    flux_ok = profile["flux_peak"] >= 0.08 and profile["flux_peak"] >= profile["flux_median"] * 2.0
    return onset_near_front or flux_ok


@dataclass
class SoundTemplate:
    bands: np.ndarray
    onset_flux: float
    span: int

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp.npz")
        np.savez_compressed(
            temporary,
            version=np.int32(TEMPLATE_VERSION),
            bands=np.asarray(self.bands, dtype=np.float32),
            onset_flux=np.float32(self.onset_flux),
            span=np.int32(self.span),
        )
        temporary.replace(path)

    @classmethod
    def load(cls, path: Path) -> SoundTemplate | None:
        if not path.exists():
            return None
        try:
            with np.load(path) as data:
                if int(data["version"]) != TEMPLATE_VERSION:
                    return None
                bands = np.asarray(data["bands"], dtype=np.float32)
                if bands.ndim != 2 or bands.shape[1] != N_BANDS or bands.shape[0] < 8:
                    return None
                return cls(
                    bands=bands,
                    onset_flux=float(data["onset_flux"]),
                    span=int(data["span"]),
                )
        except Exception:
            _LOG.warning("chest sound template was unreadable: %s", path.name)
            return None


def extract_chest_template(
    samples: np.ndarray, sample_rate: int = SAMPLE_RATE
) -> SoundTemplate | None:
    """Cut the strongest transient out of a calibration take.

    A take that is only hum, silence, or a short click does not become a template.
    A short silence is assumed before the take so a chest at the first sample
    still has an onset inside the fingerprint.
    """
    audio = resample_mono(samples, sample_rate, SAMPLE_RATE)
    if audio.size == 0:
        return None
    lead = np.zeros(int(SAMPLE_RATE * 0.10), dtype=np.float32)
    bands = spectrogram(np.concatenate((lead, audio)))
    if bands.shape[0] < TEMPLATE_FRAMES + 4:
        return None
    whole = _profile(bands)
    if whole["flux_peak"] < 0.12 or whole["flux_peak"] < whole["flux_median"] * 2.4 + 0.02:
        return None
    attack = int(whole["flux_at"])
    start = min(max(0, attack - 3), bands.shape[0] - TEMPLATE_FRAMES)
    clip = bands[start : start + TEMPLATE_FRAMES]
    if clip.shape[0] != TEMPLATE_FRAMES:
        return None
    shape = _profile(clip)
    if shape["sustain"] < 6 or shape["sustain"] > TEMPLATE_FRAMES * 0.80:
        return None
    if shape["depth"] < 0.42:
        return None
    return SoundTemplate(
        bands=clip.astype(np.float32),
        onset_flux=float(shape["flux_peak"]),
        span=int(shape["sustain"]),
    )


class SoundDetector:
    """Sliding fingerprint match with a cooldown so one chest rings once."""

    def __init__(
        self,
        template: SoundTemplate | None = None,
        sensitivity: float = 0.5,
        cooldown_s: float = DETECTOR_COOLDOWN_S,
    ) -> None:
        self.template = template
        buffer_s = TEMPLATE_SECONDS + 0.18
        # The cooldown outlasts the audio kept in memory, so one chest
        # cannot slide back into view and count a second time.
        self.cooldown_s = max(float(cooldown_s), buffer_s + 0.35)
        self._sensitivity = 0.5
        self.threshold = threshold_for_sensitivity(0.5)
        self._buffer = np.zeros(0, dtype=np.float64)
        self._max = int(SAMPLE_RATE * buffer_s)
        self._last_hit: float | None = None
        self._lock = threading.Lock()
        self.set_sensitivity(sensitivity)

    def set_template(self, template: SoundTemplate | None) -> None:
        with self._lock:
            self.template = template
            self._buffer = np.zeros(0, dtype=np.float64)
            self._last_hit = None

    def set_sensitivity(self, sensitivity: float) -> None:
        with self._lock:
            self._sensitivity = min(1.0, max(0.0, float(sensitivity)))
            self.threshold = threshold_for_sensitivity(self._sensitivity)

    def score(self, samples: np.ndarray) -> float:
        """Best correlation of ``samples`` against the template, or 0 when rejected."""
        template = self.template
        if template is None:
            return 0.0
        bands = spectrogram(samples)
        width = int(template.bands.shape[0])
        if bands.shape[0] < width:
            return 0.0
        best = 0.0
        stored = np.asarray(template.bands, dtype=np.float64)
        limit = bands.shape[0] - width + 1
        for start in range(limit):
            window = bands[start : start + width]
            if not _has_chest_onset(_profile(window), template):
                continue
            best = max(best, _ncc(window, stored))
        return best

    def feed(self, samples: np.ndarray, now: float) -> bool:
        """Push new mono samples. True once per chest sound, after the cooldown."""
        audio = as_mono(samples)
        with self._lock:
            if audio.size:
                if self._buffer.size:
                    self._buffer = np.concatenate((self._buffer, audio))
                else:
                    self._buffer = audio
                if self._buffer.size > self._max:
                    self._buffer = self._buffer[-self._max :]
            if self.template is None:
                return False
            if self._last_hit is not None and (now - self._last_hit) < self.cooldown_s:
                return False
            if self._buffer.size < int(SAMPLE_RATE * TEMPLATE_SECONDS):
                return False
            if self.score(self._buffer) < self.threshold:
                return False
            self._last_hit = now
            return True
