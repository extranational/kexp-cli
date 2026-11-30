# kexp-cli — design (short)

## Intent
Listen to KEXP's live stream from a terminal without opening a browser. Version A is a minimal player. Version B, a full-screen interactive UI, comes later, so A's structure should leave room for it.

## Goals
- `kexp` starts playback of the live stream.
- Prints the current show and host when it starts, then one line per new track: `14:54  Artist – Song (Album)`. Air breaks show as `14:58  — air break —`.
- Ctrl+C stops it cleanly.

## Non-goals (for A)
- Interactive keys, live volume changes, a scrolling playlist UI (these are B).
- Archive/on-demand streams, history browsing, scrobbling.

## Anti-goals
- A window popping up (ffplay must run headless: `-nodisp`).
- An orphaned ffplay process left playing after the CLI exits.
- A metadata/network hiccup stopping the music.

## Approaches
1. **Python + ffplay subprocess** — chosen. Stdlib only, ffplay already installed. Volume changes need an ffplay restart (~1s gap); acceptable for A.
2. Python decoding in-process (PyAV + sounddevice) — instant volume, better for B, but heavier deps and more audio code than A needs. Kept as a later swap-in.
3. Go binary — no good AAC decoder, so it would still shell out to ffplay; no gain.

## Design
- Package `kexp_cli` (src layout, `pyproject.toml`, console script `kexp`), installed with `uv tool install`.
- `player.py`: a small `Player` interface (`start()`, `stop()`, `set_volume()`), with `FfplayPlayer` as the implementation (`ffplay -nodisp -autoexit -rw_timeout 15000000 -loglevel fatal -volume N <url>` (`-autoexit` and `-rw_timeout` make ffplay exit on a dropped or stalled stream so it can be restarted; `fatal` hides harmless AAC decoder warnings)). If ffplay exits unexpectedly, it restarts with backoff.
- `nowplaying.py`: fetches `api.kexp.org/v2/plays/?limit=1` and the show from `/v2/shows/<id>/`, and parses them into plain dataclasses (`Play`, `Show`).
- `cli.py`: argparse with `--quality high|low` (160 kbps / 64 kbps AAC) and `--volume 0-100` (default 100). Starts the player, polls every ~30s, prints only on change, and prints the show line again when the show changes. Network errors are swallowed, with a single warning until it recovers.
- Tests (pytest): API parsing from fixture JSON, line formatting, change detection, and the CLI loop with a fake player and fake fetcher.

## My calls (correct any)
- Times are shown in your local time.
- 30s poll interval (your call).
- Fails with a clear message if ffplay isn't on PATH.
- Lives in this folder; I'll `git init` it so the spec and code are committed.
