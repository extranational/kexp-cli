"""Audio playback. A `Player` hides how the stream is actually played."""

from __future__ import annotations

import shutil
import subprocess
import time
from typing import Callable, Protocol

INITIAL_BACKOFF = 1.0
MAX_BACKOFF = 30.0
HEALTHY_SECONDS = 60.0
STOP_TIMEOUT = 3.0
RW_TIMEOUT_US = 15_000_000


class Player(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def set_volume(self, volume: int) -> None: ...
    def check(self) -> None: ...


class FfplayNotFound(Exception):
    """ffplay is not on PATH."""


def find_ffplay() -> str:
    path = shutil.which("ffplay")
    if not path:
        raise FfplayNotFound("ffplay not found on PATH")
    return path


def build_command(
    ffplay: str, url: str, volume: int, audio_filter: str | None = None
) -> list[str]:
    # -autoexit: exit when the stream ends or errors, so check() can restart it.
    # -rw_timeout (microseconds): give up on a stalled connection instead of
    # blocking forever (ffmpeg's default is no timeout).
    argv = [
        ffplay, "-nodisp", "-autoexit", "-rw_timeout", str(RW_TIMEOUT_US),
        "-loglevel", "fatal", "-volume", str(volume),
    ]
    if audio_filter:
        argv += ["-af", audio_filter]
    return argv + [url]


def _clamp(volume: int) -> int:
    return max(0, min(100, int(volume)))


class FfplayPlayer:
    """Plays a stream with a headless ffplay, restarting it if it dies."""

    def __init__(
        self,
        url: str,
        volume: int = 100,
        ffplay: str | None = None,
        audio_filter: str | None = None,
        popen: Callable[..., subprocess.Popen] = subprocess.Popen,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.url = url
        self._volume = _clamp(volume)
        self._ffplay = ffplay or "ffplay"
        self._audio_filter = audio_filter
        self._popen = popen
        self._clock = clock
        self._proc = None
        self._running = False
        self._started_at = 0.0
        self._died_at: float | None = None
        self._delay = INITIAL_BACKOFF

    def start(self) -> None:
        self._running = True
        self._spawn()

    def stop(self) -> None:
        self._running = False
        self._kill_proc()

    def set_volume(self, volume: int) -> None:
        self._volume = _clamp(volume)
        if self._running:
            self._kill_proc()
            self._spawn()

    def check(self) -> None:
        if not self._running or self._proc is None:
            return
        now = self._clock()
        if self._died_at is None:
            if self._proc.poll() is None:
                return
            if now - self._started_at >= HEALTHY_SECONDS:
                self._delay = INITIAL_BACKOFF
            self._died_at = now
            return
        if now - self._died_at >= self._delay:
            self._spawn()
            self._delay = min(self._delay * 2, MAX_BACKOFF)

    def _spawn(self) -> None:
        self._proc = self._popen(
            build_command(self._ffplay, self.url, self._volume, self._audio_filter),
            stdin=subprocess.DEVNULL,
        )
        self._started_at = self._clock()
        self._died_at = None

    def _kill_proc(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
