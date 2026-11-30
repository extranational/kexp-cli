import subprocess

import pytest

from kexp_cli import player as player_mod
from kexp_cli.player import FfplayNotFound, FfplayPlayer, build_command, find_ffplay

URL = "https://kexp.streamguys1.com/kexp160.aac"


class FakeProc:
    def __init__(self, alive=True):
        self.code = None if alive else 1
        self.terminated = False
        self.killed = False
        self.wait_times_out = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        if self.wait_times_out:
            raise subprocess.TimeoutExpired("ffplay", timeout)
        self.code = 0
        return 0

    def kill(self):
        self.killed = True
        self.code = -9


class FakePopen:
    def __init__(self, alive=True):
        self.alive = alive
        self.calls = []
        self.procs = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        proc = FakeProc(alive=self.alive)
        self.procs.append(proc)
        return proc


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def vol(argv):
    return argv[argv.index("-volume") + 1]


def make(alive=True, volume=100):
    popen, clock = FakePopen(alive=alive), Clock()
    p = FfplayPlayer(URL, volume=volume, ffplay="ffplay", popen=popen, clock=clock)
    return p, popen, clock


def test_build_command():
    assert build_command("ffplay", URL, 70) == [
        "ffplay", "-nodisp", "-autoexit", "-rw_timeout", "15000000",
        "-loglevel", "fatal", "-volume", "70", URL,
    ]


def test_build_command_with_audio_filter():
    argv = build_command("ffplay", URL, 70, audio_filter="volume=-3dB")
    assert argv[-3:] == ["-af", "volume=-3dB", URL]


def test_build_command_without_filter_has_no_af():
    assert "-af" not in build_command("ffplay", URL, 70, audio_filter=None)


def test_command_exits_on_stream_end_and_stalls():
    # Without -autoexit ffplay sits silent forever after the stream drops, and
    # without a read timeout a half-open connection blocks forever, so the
    # restart logic would never run.
    argv = build_command("ffplay", URL, 70)
    assert "-autoexit" in argv
    assert argv[argv.index("-rw_timeout") + 1] == "15000000"


def test_start_uses_devnull_stdin():
    p, popen, _ = make()
    p.start()
    argv, kwargs = popen.calls[0]
    assert argv == build_command("ffplay", URL, 100)
    assert kwargs["stdin"] is subprocess.DEVNULL


def test_volume_is_clamped():
    p, popen, _ = make(volume=250)
    p.start()
    assert vol(popen.calls[0][0]) == "100"


def test_stop_terminates_and_waits():
    p, popen, _ = make()
    p.start()
    p.stop()
    proc = popen.procs[0]
    assert proc.terminated and not proc.killed


def test_stop_kills_if_wait_times_out():
    p, popen, _ = make()
    p.start()
    popen.procs[0].wait_times_out = True
    p.stop()
    assert popen.procs[0].killed


def test_stop_before_start_is_noop():
    p, popen, _ = make()
    p.stop()
    assert popen.calls == []


def test_check_leaves_healthy_process_alone():
    p, popen, clock = make()
    p.start()
    for t in range(1, 100):
        clock.t = t
        p.check()
    assert len(popen.calls) == 1


def test_check_restarts_dead_process_after_backoff():
    p, popen, clock = make(alive=False)
    p.start()
    p.check()  # notices death at t=0
    clock.t = 0.5
    p.check()
    assert len(popen.calls) == 1
    clock.t = 1.0
    p.check()
    assert len(popen.calls) == 2


def _gaps_for_instant_deaths(p, popen, clock, n):
    """Drive repeated instant deaths; return the delay before each restart."""
    gaps = []
    p.start()
    p.check()  # notice first death
    died = clock.t
    for _ in range(n):
        before = len(popen.calls)
        # Step forward in small increments until a restart happens.
        while len(popen.calls) == before:
            clock.t = round(clock.t + 0.5, 3)
            p.check()
        gaps.append(clock.t - died)
        p.check()  # notice the new process died instantly
        died = clock.t
    return gaps


def test_backoff_doubles_and_caps_at_30():
    p, popen, clock = make(alive=False)
    assert _gaps_for_instant_deaths(p, popen, clock, 7) == [1, 2, 4, 8, 16, 30, 30]


def test_backoff_resets_after_60s_healthy():
    p, popen, clock = make(alive=False)
    _gaps_for_instant_deaths(p, popen, clock, 3)  # delay is now up to 8
    # Next process runs healthily for 61s.
    popen.alive = True
    while len(popen.calls) == 4:
        clock.t += 0.5
        p.check()
    started = clock.t
    clock.t = started + 61
    p.check()
    assert len(popen.calls) == 5
    popen.alive = False
    popen.procs[-1].code = 1  # dies now
    p.check()
    died = clock.t
    clock.t = died + 1
    p.check()
    assert len(popen.calls) == 6


def test_check_after_stop_does_not_restart():
    p, popen, clock = make()
    p.start()
    p.stop()
    clock.t = 100
    p.check()
    assert len(popen.calls) == 1


def test_set_volume_restarts_with_new_volume():
    p, popen, _ = make()
    p.start()
    p.set_volume(40)
    assert popen.procs[0].terminated
    argv = popen.calls[1][0]
    assert vol(argv) == "40"


def test_restart_keeps_audio_filter():
    popen, clock = FakePopen(), Clock()
    p = FfplayPlayer(URL, ffplay="ffplay", audio_filter="volume=-3dB", popen=popen, clock=clock)
    p.start()
    p.set_volume(40)
    for argv, _ in popen.calls:
        assert argv[argv.index("-af") + 1] == "volume=-3dB"


def test_set_volume_before_start_does_not_spawn():
    p, popen, _ = make()
    p.set_volume(40)
    assert popen.calls == []
    p.start()
    assert vol(popen.calls[0][0]) == "40"


def test_find_ffplay_missing_raises(monkeypatch):
    monkeypatch.setattr(player_mod.shutil, "which", lambda name: None)
    with pytest.raises(FfplayNotFound):
        find_ffplay()


def test_find_ffplay_returns_path(monkeypatch):
    monkeypatch.setattr(player_mod.shutil, "which", lambda name: r"C:\bin\ffplay.exe")
    assert find_ffplay() == r"C:\bin\ffplay.exe"


# --- archive ------------------------------------------------------------------

from datetime import datetime, timedelta, timezone  # noqa: E402

from kexp_cli.archive import StreamLocation  # noqa: E402
from kexp_cli.nowplaying import NowPlayingError  # noqa: E402
from kexp_cli.player import ArchivePlayer, ArchiveUnavailable  # noqa: E402

PST = timezone(timedelta(hours=-8))
START = datetime(2026, 11, 29, 18, 0, 21, tzinfo=PST)
END = START + timedelta(hours=3)
A = StreamLocation("https://x/a.mp3", 614.0)
B = StreamLocation("https://x/b.mp3", 10.0)


def seek(argv):
    return argv[argv.index("-ss") + 1]


def test_build_command_seeks_before_url():
    argv = build_command("ffplay", URL, 70, start_at=614.0)
    assert argv[-3:] == ["-ss", "614", URL]


def test_build_command_without_seek_unchanged():
    assert "-ss" not in build_command("ffplay", URL, 70)


class Locate:
    """Fake stream lookup: returns (or raises) successive values, records calls."""

    def __init__(self, *values):
        self.values = list(values)
        self.calls = []

    def __call__(self, when):
        self.calls.append(when)
        v = self.values[min(len(self.calls), len(self.values)) - 1]
        if isinstance(v, Exception):
            raise v
        return v


def make_archive(*locations):
    popen, clock, locate = FakePopen(), Clock(), Locate(*locations)
    p = ArchivePlayer(START, END, locate, volume=50, ffplay="ffplay",
                      audio_filter="volume=-3dB", popen=popen, clock=clock)
    return p, popen, clock, locate


def die(popen):
    popen.procs[-1].code = 1


def test_archive_start_seeks_to_offset():
    p, popen, _, locate = make_archive(A)
    p.start()
    argv = popen.calls[0][0]
    assert locate.calls == [START]
    assert argv[-1] == A.url and seek(argv) == "614"
    assert vol(argv) == "50" and "volume=-3dB" in argv


def test_archive_start_unavailable_raises():
    p, popen, _, _ = make_archive(None)
    with pytest.raises(ArchiveUnavailable):
        p.start()
    assert popen.calls == []


def test_position_advances_with_clock():
    p, _, clock, _ = make_archive(A)
    p.start()
    clock.t = 100
    assert p.position() == START + timedelta(seconds=100)


def test_exit_relocates_at_position():
    p, popen, clock, locate = make_archive(A, B)
    p.start()
    clock.t = 3000
    die(popen)
    p.check()  # notices the exit
    clock.t = 3000 + player_mod.INITIAL_BACKOFF
    p.check()
    assert locate.calls[-1] == START + timedelta(seconds=3000)
    argv = popen.calls[-1][0]
    assert argv[-1] == B.url and seek(argv) == "10"
    assert not p.finished


def test_position_frozen_while_dead():
    p, popen, clock, _ = make_archive(A, B)
    p.start()
    clock.t = 3000
    die(popen)
    p.check()
    clock.t = 3000.5
    assert p.position() == START + timedelta(seconds=3000)


def test_relocate_error_retries_without_advancing():
    p, popen, clock, locate = make_archive(A, NowPlayingError("down"), B)
    p.start()
    clock.t = 3000
    die(popen)
    p.check()
    clock.t += player_mod.INITIAL_BACKOFF
    p.check()  # lookup fails; no exception escapes
    assert len(popen.calls) == 1
    clock.t += 2 * player_mod.INITIAL_BACKOFF
    p.check()
    assert locate.calls[1] == locate.calls[2] == START + timedelta(seconds=3000)
    assert popen.calls[-1][0][-1] == B.url


def test_playing_on_after_relocate_advances_from_new_spawn():
    p, popen, clock, _ = make_archive(A, B)
    p.start()
    clock.t = 3000
    die(popen)
    p.check()
    clock.t = 3010
    p.check()  # respawned at broadcast 3000 s
    clock.t = 3110
    assert p.position() == START + timedelta(seconds=3100)


def test_finishes_at_end():
    p, popen, clock, _ = make_archive(A)
    p.start()
    clock.t = (END - START).total_seconds() + 1
    p.check()
    assert p.finished
    assert popen.procs[0].terminated
    assert p.position() == END


def test_relocate_none_finishes():
    p, popen, clock, _ = make_archive(A, None)
    p.start()
    clock.t = 3000
    die(popen)
    p.check()
    clock.t += player_mod.INITIAL_BACKOFF
    p.check()
    assert p.finished
    assert len(popen.calls) == 1


def test_archive_stop_kills_and_does_not_restart():
    p, popen, clock, locate = make_archive(A, B)
    p.start()
    p.stop()
    assert popen.procs[0].terminated
    clock.t = 100
    p.check()
    assert len(popen.calls) == 1 and len(locate.calls) == 1
    assert not p.finished


def test_archive_set_volume_resumes_where_it_was():
    p, popen, clock, _ = make_archive(A)
    p.start()
    clock.t = 100
    p.set_volume(20)
    argv = popen.calls[-1][0]
    assert vol(argv) == "20" and argv[-1] == A.url and seek(argv) == "714"
    assert popen.procs[0].terminated
