"""Audio playback. A `Player` hides how the stream is actually played."""

from __future__ import annotations

import shutil
import subprocess
import time
from datetime import datetime, timedelta
from typing import Callable, Protocol

from kexp_cli.archive import StreamLocation
from kexp_cli.nowplaying import NowPlayingError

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
    ffplay: str,
    url: str,
    volume: int,
    audio_filter: str | None = None,
    start_at: float | None = None,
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
    if start_at is not None:
        argv += ["-ss", f"{start_at:g}"]
    return argv + [url]


def _terminate(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        proc.kill()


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
        _terminate(proc)


class ArchiveUnavailable(Exception):
    """The requested moment is not (or no longer) in the archive."""


class ArchivePlayer:
    """Plays a stretch of the archive, from `start` to `end` in broadcast time.

    It keeps track of where it is in the broadcast. Whenever ffplay exits (the
    file ended or the connection dropped) it looks up the file for that moment
    and carries on there, and it stops once it reaches `end`.
    """

    def __init__(
        self,
        start: datetime,
        end: datetime,
        locate: Callable[[datetime], StreamLocation | None],
        volume: int = 100,
        ffplay: str | None = None,
        audio_filter: str | None = None,
        popen: Callable[..., subprocess.Popen] = subprocess.Popen,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.start_time = start
        self.end_time = end
        self._locate = locate
        self._volume = _clamp(volume)
        self._ffplay = ffplay or "ffplay"
        self._audio_filter = audio_filter
        self._popen = popen
        self._clock = clock
        self._proc = None
        self._running = False
        self.finished = False
        self._loc: StreamLocation | None = None
        self._spawn_pos = start  # broadcast time at the last spawn
        self._spawned_at = 0.0
        self._frozen: datetime | None = start  # set while not playing
        self._retry_at = 0.0
        self._delay = INITIAL_BACKOFF

    def start(self) -> None:
        loc = self._locate(self.start_time)
        if loc is None:
            raise ArchiveUnavailable(f"{self.start_time} is not in the archive")
        self._running = True
        self._spawn(loc, self.start_time)

    def stop(self) -> None:
        self._frozen = self.position()
        self._running = False
        self._kill_proc()

    def set_volume(self, volume: int) -> None:
        self._volume = _clamp(volume)
        if self._running and self._frozen is None and self._loc is not None:
            now = self._clock()
            here = StreamLocation(self._loc.url, self._loc.offset + now - self._spawned_at)
            pos = self.position()
            self._kill_proc()
            self._spawn(here, pos)

    def position(self) -> datetime:
        if self._frozen is not None:
            return self._frozen
        played = timedelta(seconds=self._clock() - self._spawned_at)
        return min(self._spawn_pos + played, self.end_time)

    def check(self) -> None:
        if not self._running:
            return
        if self.position() >= self.end_time:
            self.stop()
            self.finished = True
            return
        now = self._clock()
        if self._frozen is None:
            if self._proc is None or self._proc.poll() is None:
                return
            if now - self._spawned_at >= HEALTHY_SECONDS:
                self._delay = INITIAL_BACKOFF
            self._frozen = self.position()
            self._retry_at = now + self._delay
            return
        if now < self._retry_at:
            return
        pos = self._frozen
        self._delay = min(self._delay * 2, MAX_BACKOFF)
        try:
            loc = self._locate(pos)
        except NowPlayingError:
            self._retry_at = now + self._delay
            return
        if loc is None:
            self.stop()
            self.finished = True
        else:
            self._spawn(loc, pos)

    def _spawn(self, loc: StreamLocation, pos: datetime) -> None:
        self._loc = loc
        self._proc = self._popen(
            build_command(self._ffplay, loc.url, self._volume, self._audio_filter,
                          start_at=loc.offset),
            stdin=subprocess.DEVNULL,
        )
        self._spawn_pos = pos
        self._spawned_at = self._clock()
        self._frozen = None

    def _kill_proc(self) -> None:
        proc, self._proc = self._proc, None
        _terminate(proc)
