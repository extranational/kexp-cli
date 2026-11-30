from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import pytest

from kexp_cli.archive import ArchiveShow, filter_shows, list_archive
from kexp_cli.nowplaying import NowPlayingError

PST = timezone(timedelta(hours=-8))
NOW = datetime(2026, 11, 29, 21, 30, tzinfo=PST)


def raw_show(id, program, hosts, start):
    return {"id": id, "program_name": program, "host_names": hosts, "start_time": start}


SHOWS = {
    "results": [  # newest first, as the API returns them
        raw_show(3, "Expansions", ["DJ Riz"], "2026-11-29T21:01:03-08:00"),
        raw_show(2, "Sunday Soul", ["Supreme La Rock"], "2026-11-29T18:00:21-08:00"),
        raw_show(1, "Variety Mix", ["Kevin Cole"], "2026-11-29T15:00:00-08:00"),
    ]
}


class FakeFetch:
    def __init__(self, response):
        self.response = response
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        return self.response


def shows():
    return list_archive(NOW, fetch=FakeFetch(SHOWS))


# --- list_archive -----------------------------------------------------------

def test_list_requests_window():
    fetch = FakeFetch(SHOWS)
    list_archive(NOW, fetch=fetch)
    (url,) = fetch.urls
    assert url.startswith("https://api.kexp.org/v2/shows/?")
    assert "limit=200" in url
    assert "start_time_after=" + quote("2026-11-15T21:30:00-08:00") in url


def test_list_oldest_first_with_ends():
    result = shows()
    assert [s.id for s in result] == [1, 2]
    assert result[0].end == result[1].start
    assert result[1].end == datetime(2026, 11, 29, 21, 1, 3, tzinfo=PST)


def test_list_drops_on_air_show():
    assert 3 not in [s.id for s in shows()]


def test_list_parses_fields():
    s = shows()[1]
    assert s == ArchiveShow(
        id=2,
        program_name="Sunday Soul",
        host_names=("Supreme La Rock",),
        start=datetime(2026, 11, 29, 18, 0, 21, tzinfo=PST),
        end=datetime(2026, 11, 29, 21, 1, 3, tzinfo=PST),
    )


def test_list_bad_response_raises():
    with pytest.raises(NowPlayingError):
        list_archive(NOW, fetch=FakeFetch({"oops": 1}))


def test_list_bad_show_raises():
    bad = {"results": [{"id": 1, "program_name": "X", "start_time": "nope"}]}
    with pytest.raises(NowPlayingError):
        list_archive(NOW, fetch=FakeFetch(bad))


# --- filter_shows -----------------------------------------------------------

def test_filter_by_program_any_case():
    assert [s.id for s in filter_shows(shows(), text="sunday SOUL")] == [2]


def test_filter_by_host_fragment_any_case():
    assert [s.id for s in filter_shows(shows(), text="LA ROCK")] == [2]


def test_filter_by_local_date():
    assert [s.id for s in filter_shows(shows(), on=date(2026, 11, 29), tz=PST)] == [1, 2]
    assert filter_shows(shows(), on=date(2026, 11, 28), tz=PST) == []


def test_filter_date_and_text_combine():
    assert filter_shows(shows(), on=date(2026, 11, 28), text="kevin", tz=PST) == []
    assert [s.id for s in filter_shows(shows(), on=date(2026, 11, 29), text="kevin", tz=PST)] == [1]


def test_filter_none_keeps_all():
    assert filter_shows(shows()) == shows()


# --- stream_at --------------------------------------------------------------

from kexp_cli.archive import StreamLocation, archive_play, stream_at  # noqa: E402
from kexp_cli.nowplaying import Play  # noqa: E402


def test_stream_at_parses():
    fetch = FakeFetch({"sg-url": "https://x/a.mp3", "sg-url-next": None, "sg-offset": 614})
    when = datetime(2026, 11, 29, 18, 0, 21, tzinfo=PST)
    assert stream_at(when, fetch=fetch) == StreamLocation("https://x/a.mp3", 614.0)
    (url,) = fetch.urls
    assert url.startswith("https://api.kexp.org/get_streaming_url/?")
    assert "bitrate=128" in url and "location=1" in url
    assert "timestamp=" + quote("2026-11-29T18:00:21-08:00") in url


def test_stream_at_outside_archive():
    fetch = FakeFetch({"sg-url": None, "sg-url-next": None, "sg-offset": None})
    assert stream_at(NOW, fetch=fetch) is None


def test_stream_at_bad_response_raises():
    with pytest.raises(NowPlayingError):
        stream_at(NOW, fetch=FakeFetch({"sg-url": "u", "sg-offset": "x"}))
    with pytest.raises(NowPlayingError):
        stream_at(NOW, fetch=FakeFetch(["not", "a", "dict"]))


# --- archive_play -----------------------------------------------------------

def _play_response(show_id):
    return {"results": [{
        "id": 7, "play_type": "trackplay", "airdate": "2026-11-29T18:02:00-08:00",
        "artist": "A", "song": "S", "album": None, "show": show_id,
    }]}


def test_archive_play_ignores_other_show():
    assert archive_play(NOW, show_id=2, fetch=FakeFetch(_play_response(99))) is None


def test_archive_play_returns_play_in_show():
    play = archive_play(NOW, show_id=2, fetch=FakeFetch(_play_response(2)))
    assert isinstance(play, Play) and play.id == 7


def test_archive_play_none_when_no_plays():
    assert archive_play(NOW, show_id=2, fetch=FakeFetch({"results": []})) is None
