"""Client for KEXP's public now-playing API."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from urllib.parse import quote

API_BASE = "https://api.kexp.org/v2"
USER_AGENT = "kexp-cli"
TIMEOUT_SECONDS = 10

Fetch = Callable[[str], dict]


class NowPlayingError(Exception):
    """Track info could not be fetched or understood."""


@dataclass(frozen=True)
class Play:
    id: int
    play_type: str
    airdate: datetime
    artist: str | None
    song: str | None
    album: str | None
    show_id: int | None


@dataclass(frozen=True)
class Show:
    id: int
    program_name: str
    host_names: tuple[str, ...]


def iso(when: datetime) -> str:
    """A timestamp ready for a query string."""
    return quote(when.isoformat(timespec="seconds"))


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            return json.loads(resp.read())
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        raise NowPlayingError(str(e)) from e


def parse_play(d: dict) -> Play:
    try:
        return Play(
            id=int(d["id"]),
            play_type=str(d["play_type"]),
            airdate=datetime.fromisoformat(d["airdate"]),
            artist=d.get("artist") or None,
            song=d.get("song") or None,
            album=d.get("album") or None,
            show_id=d.get("show"),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise NowPlayingError(f"unexpected play data: {e!r}") from e


def parse_show(d: dict) -> Show:
    try:
        return Show(
            id=int(d["id"]),
            program_name=str(d["program_name"]),
            host_names=tuple(d.get("host_names") or ()),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise NowPlayingError(f"unexpected show data: {e!r}") from e


def latest_play(fetch: Fetch = fetch_json) -> Play | None:
    return _first_play(fetch(f"{API_BASE}/plays/?limit=1"))


def play_at(when: datetime, fetch: Fetch = fetch_json) -> Play | None:
    """The play on air at `when` (the latest one before it)."""
    return _first_play(fetch(f"{API_BASE}/plays/?limit=1&airdate_before={iso(when)}"))


def _first_play(data: dict) -> Play | None:
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise NowPlayingError("unexpected plays response")
    if not results:
        return None
    return parse_play(results[0])


def get_show(show_id: int, fetch: Fetch = fetch_json) -> Show:
    return parse_show(fetch(f"{API_BASE}/shows/{show_id}/"))
