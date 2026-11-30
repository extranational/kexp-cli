"""Turn now-playing data into terminal lines."""

from __future__ import annotations

from datetime import tzinfo
from typing import TYPE_CHECKING

from kexp_cli.nowplaying import Play, Show

if TYPE_CHECKING:
    from kexp_cli.archive import ArchiveShow


def format_play(play: Play, tz: tzinfo | None = None) -> str:
    stamp = play.airdate.astimezone(tz).strftime("%H:%M")
    if play.play_type != "trackplay":
        return f"{stamp}  — air break —"
    text = " – ".join(part for part in (play.artist, play.song) if part)
    if play.album:
        text += f" ({play.album})"
    return f"{stamp}  {text}"


def show_title(program_name: str, host_names: tuple[str, ...]) -> str:
    if host_names:
        return f"{program_name} with " + " & ".join(host_names)
    return program_name


def format_show(show: Show) -> str:
    return f"On air: {show_title(show.program_name, show.host_names)}"


def format_archive_show(show: ArchiveShow, tz: tzinfo | None = None) -> str:
    start, end = show.start.astimezone(tz), show.end.astimezone(tz)
    slot = f"{start:%a %Y-%m-%d  %H:%M}–{end:%H:%M}"
    return f"{slot}  {show_title(show.program_name, show.host_names)}"
