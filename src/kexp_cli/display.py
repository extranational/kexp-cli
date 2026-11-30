"""Turn now-playing data into terminal lines."""

from __future__ import annotations

from datetime import tzinfo

from kexp_cli.nowplaying import Play, Show


def format_play(play: Play, tz: tzinfo | None = None) -> str:
    stamp = play.airdate.astimezone(tz).strftime("%H:%M")
    if play.play_type != "trackplay":
        return f"{stamp}  — air break —"
    text = " – ".join(part for part in (play.artist, play.song) if part)
    if play.album:
        text += f" ({play.album})"
    return f"{stamp}  {text}"


def format_show(show: Show) -> str:
    line = f"On air: {show.program_name}"
    if show.host_names:
        line += " with " + " & ".join(show.host_names)
    return line
