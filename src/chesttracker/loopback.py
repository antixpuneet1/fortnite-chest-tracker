"""WASAPI speaker loopback. This opens the playback tap, never a microphone."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable, Mapping, Sequence

import numpy as np

from chesttracker.engine.sound import SAMPLE_RATE, pcm16_to_mono_float, resample_mono

_LOG = logging.getLogger(__name__)


class LoopbackError(RuntimeError):
    pass


def _as_int(value: object, default: int = 0) -> int:
    try:
        return int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def choose_loopback_device(
    devices: Sequence[Mapping[str, object]],
    default_output_index: int,
) -> dict[str, object]:
    """Pick the default speakers' loopback endpoint.

    A capture device that is not marked as loopback is a microphone and is
    never returned, even when its name matches the speakers.
    """
    by_index: dict[int, Mapping[str, object]] = {}
    for device in devices:
        try:
            by_index[_as_int(device["index"], -1)] = device
        except KeyError:
            continue
    default = by_index.get(int(default_output_index))
    if default is None:
        raise LoopbackError("Couldn't find the default speakers.")
    candidates = [
        device
        for device in by_index.values()
        if device.get("isLoopbackDevice") and _as_int(device.get("maxInputChannels")) > 0
    ]
    if default.get("isLoopbackDevice"):
        return dict(default)
    speaker_name = str(default.get("name", ""))
    for device in candidates:
        if speaker_name and speaker_name in str(device.get("name", "")):
            return dict(device)
    if len(candidates) == 1:
        return dict(candidates[0])
    raise LoopbackError(
        "Couldn't find the speaker loopback. "
        "Sound detection listens to game audio, not the microphone."
    )


class WasapiLoopback:
    """Reads the default output device through WASAPI loopback, as 16 kHz mono."""

    def __init__(self) -> None:
        self._pa = None
        self._stream = None
        self.rate = 0
        self.channels = 0
        self._frames = 0

    def open(self) -> None:
        if sys.platform != "win32":
            raise LoopbackError(
                "Sound detection listens to speaker output with WASAPI and only runs on Windows."
            )
        try:
            import pyaudiowpatch as pyaudio
        except Exception as exc:
            raise LoopbackError(
                "The Windows speaker loopback library is missing. Reinstall Chest Tracker."
            ) from exc
        pa = pyaudio.PyAudio()
        self._pa = pa
        try:
            wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            devices = [pa.get_device_info_by_index(index) for index in range(pa.get_device_count())]
            try:
                devices.extend(list(pa.get_loopback_device_info_generator()))
            except Exception:
                _LOG.exception("could not list WASAPI loopback devices")
            chosen = choose_loopback_device(devices, _as_int(wasapi["defaultOutputDevice"], -1))
            if not chosen.get("isLoopbackDevice"):
                raise LoopbackError(
                    "Refusing to open a microphone. "
                    "Sound detection only listens to speaker loopback."
                )
            channels = _as_int(chosen.get("maxInputChannels"))
            rate = _as_int(chosen.get("defaultSampleRate"))
            if channels < 1 or rate < 8000:
                raise LoopbackError(
                    "Couldn't open the speaker loopback. "
                    "Sound detection listens to game audio, not the microphone."
                )
            self.channels = channels
            self.rate = rate
            self._frames = max(256, int(rate * 0.08))
            self._stream = pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=rate,
                input=True,
                frames_per_buffer=self._frames,
                input_device_index=int(chosen["index"]),  # type: ignore[arg-type]
            )
        except LoopbackError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise LoopbackError(
                "Couldn't open the speaker loopback. "
                "Sound detection listens to game audio, not the microphone."
            ) from exc

    def read(self) -> np.ndarray:
        stream = self._stream
        if stream is None or self._frames <= 0:
            return np.zeros(0, dtype=np.float32)
        raw = stream.read(self._frames, exception_on_overflow=False)
        mono = pcm16_to_mono_float(raw, self.channels)
        return resample_mono(mono, self.rate, SAMPLE_RATE)

    def close(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            for closer in (stream.stop_stream, stream.close):
                try:
                    closer()
                except Exception:
                    _LOG.debug("loopback stream close failed", exc_info=True)
        pa = self._pa
        self._pa = None
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                _LOG.debug("loopback audio close failed", exc_info=True)


class LoopbackListener:
    """Background reader. Callbacks run on the audio thread, not the UI thread."""

    def __init__(
        self,
        on_audio: Callable[[np.ndarray], None],
        on_error: Callable[[str], None],
    ) -> None:
        self._on_audio = on_audio
        self._on_error = on_error
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._capture: WasapiLoopback | None = None
        self._guard = threading.Lock()

    def start(self) -> None:
        with self._guard:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="chest-loopback", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        capture = self._capture
        if capture is not None:
            capture.close()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _run(self) -> None:
        capture = WasapiLoopback()
        self._capture = capture
        try:
            capture.open()
            while not self._stop.is_set():
                chunk = capture.read()
                if chunk.size and not self._stop.is_set():
                    self._on_audio(chunk)
        except LoopbackError as exc:
            if not self._stop.is_set():
                self._on_error(str(exc))
        except Exception:
            if not self._stop.is_set():
                _LOG.exception("speaker loopback stopped")
                self._on_error(
                    "Game-audio listening stopped. Screen detection and the +1 key still work."
                )
        finally:
            capture.close()
            if self._capture is capture:
                self._capture = None
