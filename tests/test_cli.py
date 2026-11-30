import io
import sys
from datetime import datetime, timedelta, timezone

import pytest

from kexp_cli import cli
from kexp_cli.cli import POLL_SECONDS, STREAMS, Tracker, main, parse_args, run
from kexp_cli.eq import PRESETS, build_filter
from kexp_cli.nowplaying import NowPlayingError, Play, Show
from kexp_cli.player import FfplayNotFound

PST = timezone(timedelta(hours=-8))
WARNING = "(can't reach KEXP for track info — still playing)"


def play(id=1, show_id=10, artist="James Brown", song="Get Up", album=None):
    return Play(
        id=id,
        play_type="trackplay",
        airdate=datetime(2026, 11, 26, 14, 54, tzinfo=PST),
        artist=artist,
        song=song,
        album=album,
        show_id=show_id,
    )


SHOW = Show(id=10, program_name="The Afternoon Show", host_names=("Larry",))


class FakePlayer:
    def __init__(self, *args, **kwargs):
        self.args, self.kwargs = args, kwargs
        self.started = self.stopped = False
        self.checks = 0

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def set_volume(self, volume):
        pass

    def check(self):
        self.checks += 1


class Seq:
    """Callable returning (or raising) successive values."""

    def __init__(self, *values):
        self.values = list(values)
        self.calls = 0

    def __call__(self, *args):
        self.calls += 1
        v = self.values[min(self.calls, len(self.values)) - 1]
        if isinstance(v, Exception):
            raise v
        return v


# --- Tracker ---------------------------------------------------------------

def test_tracker_first_poll_prints_show_then_track():
    t = Tracker(get_play=Seq(play()), get_show=Seq(SHOW), tz=PST)
    assert t.poll() == [
        "On air: The Afternoon Show with Larry",
        "14:54  James Brown – Get Up",
    ]


def test_tracker_same_play_prints_nothing():
    get_show = Seq(SHOW)
    t = Tracker(get_play=Seq(play(), play()), get_show=get_show, tz=PST)
    t.poll()
    assert t.poll() == []
    assert get_show.calls == 1


def test_tracker_new_track_same_show_prints_only_track():
    t = Tracker(get_play=Seq(play(id=1), play(id=2, song="Sex Machine")), get_show=Seq(SHOW), tz=PST)
    t.poll()
    assert t.poll() == ["14:54  James Brown – Sex Machine"]


def test_tracker_new_show_reprints_show_line():
    other = Show(id=11, program_name="Midnight in a Perfect World", host_names=())
    t = Tracker(
        get_play=Seq(play(id=1, show_id=10), play(id=2, show_id=11)),
        get_show=Seq(SHOW, other),
        tz=PST,
    )
    t.poll()
    assert t.poll() == ["On air: Midnight in a Perfect World", "14:54  James Brown – Get Up"]


def test_tracker_show_fetch_fails_still_prints_track_and_retries():
    get_show = Seq(NowPlayingError("down"), SHOW)
    t = Tracker(get_play=Seq(play(), play()), get_show=get_show, tz=PST)
    assert t.poll() == ["14:54  James Brown – Get Up"]
    assert t.poll() == ["On air: The Afternoon Show with Larry"]


def test_tracker_none_play_prints_nothing():
    t = Tracker(get_play=Seq(None), get_show=Seq(SHOW), tz=PST)
    assert t.poll() == []


def test_tracker_play_error_propagates():
    t = Tracker(get_play=Seq(NowPlayingError("down")), get_show=Seq(SHOW), tz=PST)
    with pytest.raises(NowPlayingError):
        t.poll()


# --- run loop ---------------------------------------------------------------

def test_poll_interval_is_30():
    assert POLL_SECONDS == 30


def test_run_polls_on_tick_0_and_every_30():
    get_play = Seq(play())
    player, out = FakePlayer(), []
    run(player, Tracker(get_play=get_play, get_show=Seq(SHOW), tz=PST),
        out=out.append, sleep=lambda s: None, max_ticks=61)
    assert get_play.calls == 3
    assert player.checks == 61


def test_run_sleeps_one_second_per_tick():
    slept = []
    run(FakePlayer(), Tracker(get_play=Seq(None), get_show=Seq(SHOW)),
        out=lambda l: None, sleep=slept.append, max_ticks=5)
    assert slept == [1, 1, 1, 1, 1]


def test_run_warns_once_while_api_down_then_recovers():
    err = NowPlayingError("down")
    out = []
    run(FakePlayer(), Tracker(get_play=Seq(err, err, play()), get_show=Seq(SHOW), tz=PST),
        out=out.append, sleep=lambda s: None, poll_every=1, max_ticks=3)
    assert out == [WARNING, "On air: The Afternoon Show with Larry", "14:54  James Brown – Get Up"]


def test_run_warns_again_after_recovering_then_failing():
    err = NowPlayingError("down")
    out = []
    run(FakePlayer(), Tracker(get_play=Seq(err, play(), err), get_show=Seq(SHOW), tz=PST),
        out=out.append, sleep=lambda s: None, poll_every=1, max_ticks=3)
    assert out.count(WARNING) == 2


# --- args -------------------------------------------------------------------

def test_parse_args_defaults():
    args = parse_args([])
    assert args.quality == "high"
    assert args.volume == 100
    assert args.eq == ("default", PRESETS["default"])


def test_parse_args_eq_preset():
    assert parse_args(["--eq", "flat"]).eq == ("flat", PRESETS["flat"])


def test_parse_args_eq_custom_gains():
    args = parse_args(["--eq", "1,2,3,4,5,6,7,8,9,10"])
    assert args.eq == ("custom", (1, 2, 3, 4, 5, 6, 7, 8, 9, 10))


@pytest.mark.parametrize("bad", ["loud", "1,2,3"])
def test_parse_args_bad_eq_exits(bad):
    with pytest.raises(SystemExit):
        parse_args(["--eq", bad])


def test_parse_args_low_quality_and_volume():
    args = parse_args(["--quality", "low", "--volume", "30"])
    assert (args.quality, args.volume) == ("low", 30)


@pytest.mark.parametrize("bad", ["-1", "101", "loud"])
def test_parse_args_volume_out_of_range_exits(bad):
    with pytest.raises(SystemExit):
        parse_args(["--volume", bad])


def test_streams():
    assert STREAMS == {
        "high": "https://kexp.streamguys1.com/kexp160.aac",
        "low": "https://kexp.streamguys1.com/kexp64.aac",
    }


# --- main -------------------------------------------------------------------

@pytest.fixture
def fake_env(monkeypatch):
    made = []

    def factory(*args, **kwargs):
        p = FakePlayer(*args, **kwargs)
        made.append(p)
        return p

    monkeypatch.setattr(cli, "find_ffplay", lambda: "ffplay")
    monkeypatch.setattr(cli, "FfplayPlayer", factory)
    return made


def test_main_ffplay_missing_returns_1(monkeypatch, capsys):
    def missing():
        raise FfplayNotFound("nope")

    monkeypatch.setattr(cli, "find_ffplay", missing)
    assert main([]) == 1
    err = capsys.readouterr().err
    assert "ffplay" in err
    assert "winget install ffmpeg" in err


def test_main_builds_player_from_args(monkeypatch, fake_env):
    monkeypatch.setattr(cli, "run", lambda *a, **k: None)
    assert main(["--quality", "low", "--volume", "30"]) == 0
    p = fake_env[0]
    assert p.args == (STREAMS["low"],)
    assert p.kwargs["volume"] == 30
    assert p.kwargs["ffplay"] == "ffplay"
    assert p.kwargs["audio_filter"] == build_filter(PRESETS["default"])
    assert p.started and p.stopped


def test_main_eq_flat_passes_no_filter(monkeypatch, fake_env):
    monkeypatch.setattr(cli, "run", lambda *a, **k: None)
    main(["--eq", "flat"])
    assert fake_env[0].kwargs["audio_filter"] is None


def test_main_ctrl_c_stops_player_and_returns_0(monkeypatch, fake_env, capsys):
    def interrupted(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run", interrupted)
    assert main([]) == 0
    assert fake_env[0].stopped
    out = capsys.readouterr().out
    assert "Playing KEXP (high, EQ default) — Ctrl+C to stop" in out
    assert out.rstrip().endswith("Stopped.")


def test_main_reconfigures_stdout_errors_replace(monkeypatch, fake_env):
    buf = io.BytesIO()
    stream = io.TextIOWrapper(buf, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stream)

    def fake_run(player, tracker, out, **k):
        out("17:04  someshiit 山姆 – Close Your Eyes")

    monkeypatch.setattr(cli, "run", fake_run)
    assert main([]) == 0
    stream.flush()
    assert b"someshiit ??" in buf.getvalue()


def test_run_survives_unexpected_poll_error():
    # Metadata must never stop the music: any error from a poll is a warning.
    out = []
    player = FakePlayer()
    run(player, Tracker(get_play=Seq(RuntimeError("weird"), play()), get_show=Seq(SHOW), tz=PST),
        out=out.append, sleep=lambda s: None, poll_every=1, max_ticks=2)
    assert out == [WARNING, "On air: The Afternoon Show with Larry", "14:54  James Brown – Get Up"]
    assert player.checks == 2
