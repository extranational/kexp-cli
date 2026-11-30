# kexp-cli

Listen to [KEXP](https://www.kexp.org)'s live stream, or any show from the last two weeks, from your terminal, without a browser.

```
> kexp
Playing KEXP (high) — Ctrl+C to stop
On air: The Afternoon Show with Larry Mizell, Jr.
14:54  James Brown – Get Up, Get Into It and Get Involved (In the Jungle Groove)
14:58  — air break —
```

It checks for new tracks every 30 seconds. If the stream drops, playback restarts on its own.

## Requirements

- Python 3.10+
- `ffplay`, which comes with ffmpeg: `winget install ffmpeg` (or `brew install ffmpeg`, `apt install ffmpeg`)

## Install

From this folder:

```
uv tool install --editable .
```

The `kexp` command is then available in any terminal.

## Usage

```
kexp                     # 160 kbps AAC
kexp --quality low       # 64 kbps AAC
kexp --volume 40         # 0-100, default 100
kexp --eq bass           # equalizer preset (see below)
kexp --eq flat           # equalizer off
kexp --eq 0,3,3,0,0,0,0,2,2,0   # your own gains in dB, -20 to 20
```

Press Ctrl+C to stop.

### Archive

KEXP keeps the last two weeks of shows. The show that's on air now isn't included yet, because KEXP adds each show once it has finished.

```
kexp --list-archives                          # every show in the archive
kexp --list-archives --show "kevin cole"      # just that DJ
kexp --list-archives --date 2026-11-28        # one day
kexp --stream-archive --show "kevin cole" --date 2026-11-29
```

```
> kexp --list-archives --show "kevin cole"
Sun 2026-11-22  15:00–18:00  Variety Mix with Kevin Cole
Sun 2026-11-29  15:00–18:00  Variety Mix with Kevin Cole
```

`--show` matches the program name or the DJ's name. Case doesn't matter, and part of a name is enough: `--show "la rock"` finds Sunday Soul. `--date` is a day in your local time.

`--stream-archive` plays only when the filters match exactly one show. If several match, it lists them so you can narrow it down. Playback starts at the beginning of the show, prints each track as it comes up, and stops at the end. If the connection drops, it picks up where it left off. `--volume` and `--eq` work the same as for the live stream. `--quality` doesn't apply, because the archive has only one 128 kbps MP3 per show.

### Equalizer

There are 10 bands, at 31, 62, 125, 250, 500 Hz and 1k, 2k, 4k, 8k, 16k Hz. The `default` preset is on unless you choose another one.

| Preset    | 31 | 62 | 125 | 250 | 500 | 1k | 2k | 4k | 8k | 16k |
|-----------|----|----|-----|-----|-----|----|----|----|----|-----|
| `default` | 5  | 8  | 7   | 6   | 4   | 5  | 6  | 10 | 9  | 7   |
| `flat`    | 0  | 0  | 0   | 0   | 0   | 0  | 0  | 0  | 0  | 0   |
| `bass`    | 5  | 6  | 5   | 2   | 0   | 0  | 0  | 0  | 0  | 0   |
| `vocal`   | 0  | 0  | 0   | -2  | 0   | 2  | 3  | 3  | 1  | 0   |
| `treble`  | 0  | 0  | 0   | 0   | 0   | 0  | 1  | 2  | 4  | 4   |

The stream is already near full volume, so boosting would distort it. To prevent that, the whole signal is first turned down by half of the curve's biggest boost, and then a limiter pulls down any peaks that would still distort. With the `default` preset, that plays slightly louder than `flat`.

## Development

```
uv run pytest
```

## License

MIT. See [LICENSE](LICENSE).
