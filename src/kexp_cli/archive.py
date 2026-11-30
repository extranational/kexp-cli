"""KEXP's two-week archive: which shows are in it, and where to stream them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo

from kexp_cli.nowplaying import (
    API_BASE, Fetch, NowPlayingError, Play, fetch_json, iso, play_at,
)

ARCHIVE_DAYS = 14
STREAM_URL = "https://api.kexp.org/get_streaming_url/"


@dataclass(frozen=True)
class ArchiveShow:
    id: int
    program_name: str
    host_names: tuple[str, ...]
    start: datetime
    end: datetime


@dataclass(frozen=True)
class StreamLocation:
    url: str
    offset: float  # seconds into the file


def _parse(d: dict) -> tuple[int, str, tuple[str, ...], datetime]:
    try:
        return (
            int(d["id"]),
            str(d["program_name"]),
            tuple(d.get("host_names") or ()),
            datetime.fromisoformat(d["start_time"]),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise NowPlayingError(f"unexpected show data: {e!r}") from e


def list_archive(now: datetime, fetch: Fetch = fetch_json) -> list[ArchiveShow]:
    """Shows in the archive window, oldest first. The show on air is left out:
    it has no end yet, and KEXP only publishes its file after it finishes."""
    since = now - timedelta(days=ARCHIVE_DAYS)
    data = fetch(f"{API_BASE}/shows/?start_time_after={iso(since)}&limit=200")
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise NowPlayingError("unexpected shows response")
    parsed = sorted((_parse(d) for d in results), key=lambda s: s[3])
    return [
        ArchiveShow(id, name, hosts, start, end=nxt[3])
        for (id, name, hosts, start), nxt in zip(parsed, parsed[1:])
    ]


def filter_shows(
    shows: list[ArchiveShow],
    on: date | None = None,
    text: str | None = None,
    tz: tzinfo | None = None,
) -> list[ArchiveShow]:
    """`on` matches the local start date; `text` is a case-insensitive
    fragment of the program name or any host's name."""
    needle = text.casefold() if text else None

    def keep(s: ArchiveShow) -> bool:
        if on is not None and s.start.astimezone(tz).date() != on:
            return False
        if needle is not None:
            names = (s.program_name, *s.host_names)
            if not any(needle in n.casefold() for n in names):
                return False
        return True

    return [s for s in shows if keep(s)]


def stream_at(when: datetime, fetch: Fetch = fetch_json) -> StreamLocation | None:
    """The archive file covering broadcast moment `when`, or None if it's
    outside the archive."""
    data = fetch(f"{STREAM_URL}?bitrate=128&timestamp={iso(when)}&location=1")
    if not isinstance(data, dict):
        raise NowPlayingError("unexpected stream response")
    url = data.get("sg-url")
    if not url:
        return None
    try:
        return StreamLocation(str(url), float(data["sg-offset"]))
    except (KeyError, TypeError, ValueError) as e:
        raise NowPlayingError(f"unexpected stream data: {e!r}") from e


def archive_play(when: datetime, show_id: int, fetch: Fetch = fetch_json) -> Play | None:
    """The play at `when`, but only if it belongs to show `show_id` (at the very
    start of a show the latest play is still the previous show's)."""
    play = play_at(when, fetch=fetch)
    return play if play is not None and play.show_id == show_id else None
