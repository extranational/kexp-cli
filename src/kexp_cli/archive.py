"""KEXP's two-week archive: which shows are in it, and where to stream them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from urllib.parse import quote

from kexp_cli.nowplaying import API_BASE, Fetch, NowPlayingError, fetch_json

ARCHIVE_DAYS = 14


@dataclass(frozen=True)
class ArchiveShow:
    id: int
    program_name: str
    host_names: tuple[str, ...]
    start: datetime
    end: datetime


def iso(when: datetime) -> str:
    """A timestamp ready for a query string."""
    return quote(when.isoformat(timespec="seconds"))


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
