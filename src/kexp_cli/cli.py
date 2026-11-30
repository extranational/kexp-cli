"""`kexp` command: play the live stream and print what's on."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import tzinfo
from typing import Callable

from kexp_cli.display import format_play, format_show
from kexp_cli.eq import DEFAULT_PRESET, PRESETS, EqError, Gains, build_filter, parse_eq
from kexp_cli.nowplaying import NowPlayingError, Play, Show, get_show, latest_play
from kexp_cli.player import FfplayNotFound, FfplayPlayer, Player, find_ffplay

STREAMS = {
    "high": "https://kexp.streamguys1.com/kexp160.aac",
    "low": "https://kexp.streamguys1.com/kexp64.aac",
}
POLL_SECONDS = 30
API_DOWN_WARNING = "(can't reach KEXP for track info — still playing)"


class Tracker:
    """Polls now-playing and returns only the lines that are new."""

    def __init__(
        self,
        get_play: Callable[[], Play | None] = latest_play,
        get_show: Callable[[int], Show] = get_show,
        tz: tzinfo | None = None,
    ) -> None:
        self._get_play = get_play
        self._get_show = get_show
        self._tz = tz
        self._play_id: int | None = None
        self._show_id: int | None = None

    def poll(self) -> list[str]:
        play = self._get_play()
        if play is None:
            return []
        lines = []
        if play.show_id is not None and play.show_id != self._show_id:
            try:
                lines.append(format_show(self._get_show(play.show_id)))
                self._show_id = play.show_id
            except NowPlayingError:
                pass  # try again next poll
        if play.id != self._play_id:
            lines.append(format_play(play, tz=self._tz))
            self._play_id = play.id
        return lines


def run(
    player: Player,
    tracker: Tracker,
    out: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
    poll_every: int = POLL_SECONDS,
    max_ticks: int | None = None,
) -> None:
    tick = 0
    warned = False
    while max_ticks is None or tick < max_ticks:
        if tick % poll_every == 0:
            try:
                lines = tracker.poll()
            except Exception:  # track info is never worth stopping the music
                if not warned:
                    out(API_DOWN_WARNING)
                    warned = True
            else:
                warned = False
                for line in lines:
                    out(line)
        player.check()
        sleep(1)
        tick += 1


def _volume(value: str) -> int:
    try:
        v = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {value!r}")
    if not 0 <= v <= 100:
        raise argparse.ArgumentTypeError("must be between 0 and 100")
    return v


def _eq(value: str) -> tuple[str, Gains]:
    """(label, gains): the preset's name, or "custom" for a list of gains."""
    try:
        gains = parse_eq(value)
    except EqError as e:
        raise argparse.ArgumentTypeError(str(e))
    name = value.strip().lower()
    return (name if name in PRESETS else "custom", gains)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="kexp", description="Play the KEXP live stream.")
    p.add_argument("--quality", choices=sorted(STREAMS), default="high",
                   help="high = 160 kbps, low = 64 kbps (default: high)")
    p.add_argument("--volume", type=_volume, default=100, help="0-100 (default: 100)")
    p.add_argument(
        "--eq", type=_eq, default=DEFAULT_PRESET, metavar="PRESET|GAINS",
        help=f"equalizer preset ({', '.join(PRESETS)}), or 10 comma-separated "
             f"gains in dB for 31 Hz to 16 kHz (default: {DEFAULT_PRESET})",
    )
    return p.parse_args(argv)


def _say(line: str) -> None:
    print(line, flush=True)


def _make_output_safe() -> None:
    # Titles can contain characters the console encoding can't show (e.g. cp1252
    # when piped on Windows). Replace them rather than crash.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _make_output_safe()
    args = parse_args(argv)
    try:
        ffplay = find_ffplay()
    except FfplayNotFound:
        print(
            "kexp: ffplay not found. Install ffmpeg (winget install ffmpeg) "
            "and make sure ffplay is on your PATH.",
            file=sys.stderr,
        )
        return 1

    eq_label, eq_gains = args.eq
    player = FfplayPlayer(
        STREAMS[args.quality], volume=args.volume, ffplay=ffplay,
        audio_filter=build_filter(eq_gains),
    )
    _say(f"Playing KEXP ({args.quality}, EQ {eq_label}) — Ctrl+C to stop")
    try:
        player.start()
        run(player, Tracker(), out=_say)
    except KeyboardInterrupt:
        pass
    finally:
        player.stop()
    _say("Stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
