from datetime import datetime, timedelta, timezone

from kexp_cli.archive import ArchiveShow
from kexp_cli.display import format_archive_show, format_play, format_show
from kexp_cli.nowplaying import Play, Show

PST = timezone(timedelta(hours=-8))


def play(**kw):
    base = dict(
        id=1,
        play_type="trackplay",
        airdate=datetime(2026, 11, 26, 14, 54, 17, tzinfo=PST),
        artist="James Brown",
        song="Get Up",
        album="In the Jungle Groove",
        show_id=68424,
    )
    base.update(kw)
    return Play(**base)


def test_format_trackplay():
    assert format_play(play(), tz=PST) == "14:54  James Brown – Get Up (In the Jungle Groove)"


def test_format_trackplay_no_album():
    p = play(
        airdate=datetime(2026, 11, 29, 18, 50, tzinfo=PST),
        artist="Impossibles",
        song="Give It Up",
        album=None,
    )
    assert format_play(p, tz=PST) == "18:50  Impossibles – Give It Up"


def test_format_trackplay_no_artist():
    p = play(airdate=datetime(2026, 11, 29, 18, 50, tzinfo=PST), artist=None, song="Give It Up", album=None)
    assert format_play(p, tz=PST) == "18:50  Give It Up"


def test_format_trackplay_artist_only():
    p = play(song=None, album=None)
    assert format_play(p, tz=PST) == "14:54  James Brown"


def test_format_airbreak():
    p = play(
        play_type="airbreak",
        airdate=datetime(2026, 11, 29, 18, 43, tzinfo=PST),
        artist=None,
        song=None,
        album=None,
    )
    assert format_play(p, tz=PST) == "18:43  — air break —"


def test_format_converts_timezone():
    assert format_play(play(), tz=timezone.utc).startswith("22:54  ")


def test_format_show_two_hosts():
    s = Show(id=1, program_name="The Afternoon Show", host_names=("A", "B"))
    assert format_show(s) == "On air: The Afternoon Show with A & B"


def test_format_show_one_host():
    s = Show(id=1, program_name="The Afternoon Show", host_names=("Larry Mizell, Jr.",))
    assert format_show(s) == "On air: The Afternoon Show with Larry Mizell, Jr."


def test_format_show_no_hosts():
    s = Show(id=1, program_name="The Afternoon Show", host_names=())
    assert format_show(s) == "On air: The Afternoon Show"


def archive_show(hosts=("Supreme La Rock",)):
    return ArchiveShow(
        id=2,
        program_name="Sunday Soul",
        host_names=hosts,
        start=datetime(2026, 11, 29, 18, 0, 21, tzinfo=PST),
        end=datetime(2026, 11, 29, 21, 1, 3, tzinfo=PST),
    )


def test_format_archive_show():
    assert format_archive_show(archive_show(), tz=PST) == (
        "Sun 2026-11-29  18:00–21:01  Sunday Soul with Supreme La Rock"
    )


def test_format_archive_show_no_hosts():
    assert format_archive_show(archive_show(hosts=()), tz=PST) == (
        "Sun 2026-11-29  18:00–21:01  Sunday Soul"
    )
