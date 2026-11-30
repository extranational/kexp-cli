import io
import json
import urllib.error
from pathlib import Path

import pytest

from kexp_cli import nowplaying
from kexp_cli.nowplaying import (
    NowPlayingError,
    Play,
    Show,
    fetch_json,
    get_show,
    latest_play,
    parse_play,
    parse_show,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_parse_trackplay():
    raw = load("plays.json")["results"][0]
    play = parse_play(raw)
    assert isinstance(play, Play)
    assert play.id == raw["id"]
    assert play.play_type == "trackplay"
    assert play.artist == "The Impossibles"
    assert play.song == "Give It Up"
    assert play.album == "Hot Pepper"
    assert play.show_id == raw["show"]
    assert play.airdate.tzinfo is not None
    assert play.airdate.isoformat() == "2026-11-29T18:50:12-08:00"


def test_parse_trackplay_null_album():
    play = parse_play(load("plays.json")["results"][1])
    assert play.album is None
    assert play.artist == "Impressions"


def test_parse_airbreak():
    # Air breaks omit artist/song/album keys entirely.
    play = parse_play(load("plays.json")["results"][2])
    assert play.play_type == "airbreak"
    assert play.artist is None
    assert play.song is None
    assert play.album is None


def test_parse_show():
    raw = load("show.json")
    show = parse_show(raw)
    assert isinstance(show, Show)
    assert show.id == raw["id"]
    assert show.program_name == raw["program_name"]
    assert isinstance(show.host_names, tuple)
    assert show.host_names == tuple(raw["host_names"])


def test_latest_play_empty_results_returns_none():
    assert latest_play(fetch=lambda url: {"results": []}) is None


def test_latest_play_uses_limit_1_url():
    seen = []

    def fetch(url):
        seen.append(url)
        return load("plays.json")

    play = latest_play(fetch=fetch)
    assert seen == ["https://api.kexp.org/v2/plays/?limit=1"]
    assert play.artist == "The Impossibles"


def test_get_show_uses_show_url():
    seen = []

    def fetch(url):
        seen.append(url)
        return load("show.json")

    get_show(68452, fetch=fetch)
    assert seen == ["https://api.kexp.org/v2/shows/68452/"]


def test_parse_play_missing_key_raises():
    with pytest.raises(NowPlayingError):
        parse_play({})


def test_latest_play_malformed_response_raises():
    with pytest.raises(NowPlayingError):
        latest_play(fetch=lambda url: {"unexpected": 1})


def test_fetch_json_wraps_url_error(monkeypatch):
    def boom(*a, **k):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(nowplaying.urllib.request, "urlopen", boom)
    with pytest.raises(NowPlayingError):
        fetch_json("https://api.kexp.org/v2/plays/?limit=1")


def test_fetch_json_wraps_bad_json(monkeypatch):
    monkeypatch.setattr(
        nowplaying.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"<html>")
    )
    with pytest.raises(NowPlayingError):
        fetch_json("https://api.kexp.org/v2/plays/?limit=1")


def test_fetch_json_sends_user_agent_and_timeout(monkeypatch):
    seen = {}

    def fake(req, timeout=None):
        seen["ua"] = req.get_header("User-agent")
        seen["timeout"] = timeout
        return io.BytesIO(b'{"ok": true}')

    monkeypatch.setattr(nowplaying.urllib.request, "urlopen", fake)
    assert fetch_json("https://example.invalid/") == {"ok": True}
    assert seen == {"ua": "kexp-cli", "timeout": 10}


class _Truncated(io.BytesIO):
    def read(self, *a):
        import http.client
        raise http.client.IncompleteRead(b"{\"res", 500)


def test_fetch_json_wraps_truncated_response(monkeypatch):
    # The connection dropping mid-response raises http.client.IncompleteRead,
    # which is neither OSError nor ValueError.
    monkeypatch.setattr(nowplaying.urllib.request, "urlopen", lambda *a, **k: _Truncated())
    with pytest.raises(NowPlayingError):
        fetch_json("https://api.kexp.org/v2/plays/?limit=1")


def test_latest_play_results_not_a_list_raises():
    with pytest.raises(NowPlayingError):
        latest_play(fetch=lambda url: {"results": {"a": 1}})


def test_play_at_requests_airdate_before():
    from datetime import datetime, timedelta, timezone
    from urllib.parse import quote

    from kexp_cli.nowplaying import play_at

    when = datetime(2026, 11, 29, 19, 0, tzinfo=timezone(timedelta(hours=-8)))
    urls = []

    def fetch(url):
        urls.append(url)
        return load("plays.json")

    play = play_at(when, fetch=fetch)
    (url,) = urls
    assert url.startswith("https://api.kexp.org/v2/plays/?")
    assert "limit=1" in url
    assert "airdate_before=" + quote("2026-11-29T19:00:00-08:00") in url
    assert play.id == 3738623


def test_play_at_empty_returns_none():
    from datetime import datetime, timezone

    from kexp_cli.nowplaying import play_at

    assert play_at(datetime(2026, 11, 29, tzinfo=timezone.utc), fetch=lambda u: {"results": []}) is None
