"""10-band equalizer: presets, and the ffmpeg audio filter that applies them."""

from __future__ import annotations

import cmath
import math

# ISO octave-band centres, in Hz.
BANDS_HZ = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
MIN_GAIN_DB = -20.0
MAX_GAIN_DB = 20.0
# KEXP's AAC streams are 44.1 kHz. Only used to work out headroom.
SAMPLE_RATE = 44100
# Share of the curve's peak boost to turn the signal down by before the EQ.
# 1.0 never clips but is too quiet; 0 is loud but leans hard on the limiter.
PARTIAL_CUT = 0.5

Gains = tuple[float, ...]  # one gain in dB per band in BANDS_HZ

DEFAULT_PRESET = "default"
PRESETS: dict[str, Gains] = {
    "default": (5, 8, 7, 6, 4, 5, 6, 10, 9, 7),
    "flat": (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    "bass": (5, 6, 5, 2, 0, 0, 0, 0, 0, 0),
    "vocal": (0, 0, 0, -2, 0, 2, 3, 3, 1, 0),
    "treble": (0, 0, 0, 0, 0, 0, 1, 2, 4, 4),
}


class EqError(ValueError):
    """An --eq value that is neither a preset nor a valid list of gains."""


def parse_eq(value: str) -> Gains:
    """A preset name, or one comma-separated gain in dB per band."""
    name = value.strip().lower()
    if name in PRESETS:
        return PRESETS[name]
    parts = value.split(",")
    if len(parts) != len(BANDS_HZ):
        raise EqError(
            f"use a preset ({', '.join(PRESETS)}) or {len(BANDS_HZ)} "
            f"comma-separated gains in dB, one per band "
            f"({', '.join(_hz(f) for f in BANDS_HZ)})"
        )
    gains = []
    for part in parts:
        try:
            g = float(part)
        except ValueError:
            raise EqError(f"not a number: {part.strip()!r}") from None
        if not math.isfinite(g) or not MIN_GAIN_DB <= g <= MAX_GAIN_DB:
            raise EqError(f"gains must be between {MIN_GAIN_DB:g} and {MAX_GAIN_DB:g} dB")
        gains.append(g)
    return tuple(gains)


def _hz(f: int) -> str:
    return f"{f // 1000}k" if f >= 1000 else str(f)


def _band_db(centre: float, gain: float, freq: float, rate: int) -> float:
    # Magnitude of the peaking biquad ffmpeg's `equalizer` builds for
    # t=o:w=1 (one-octave width), from its own coefficient formulas.
    w0 = 2 * math.pi * centre / rate
    a = 10 ** (gain / 40)
    alpha = math.sin(w0) * math.sinh(math.log(2) / 2 * w0 / math.sin(w0))
    cos = math.cos(w0)
    z = cmath.exp(-2j * math.pi * freq / rate)
    num = (1 + alpha * a) - 2 * cos * z + (1 - alpha * a) * z * z
    den = (1 + alpha / a) - 2 * cos * z + (1 - alpha / a) * z * z
    return 20 * math.log10(abs(num / den))


def response_db(gains: Gains, freq: float, rate: int = SAMPLE_RATE) -> float:
    """Combined gain of all bands at one frequency."""
    return sum(_band_db(c, g, freq, rate) for c, g in zip(BANDS_HZ, gains) if g)


def peak_db(gains: Gains, rate: int = SAMPLE_RATE) -> float:
    """Largest boost anywhere from 20 Hz to 20 kHz (0 if the curve only cuts).

    Neighbouring bands overlap, so this is usually more than the largest gain.
    """
    steps = 600
    freqs = [20 * 1000 ** (i / steps) for i in range(steps + 1)]
    return max(0.0, max(response_db(gains, f, rate) for f in freqs))


def build_filter(gains: Gains) -> str | None:
    """ffmpeg `-af` chain for these gains, or None when the curve is flat.

    Live radio is mastered close to full scale, so boosts would clip. The
    signal is first turned down by part of the curve's peak boost (see
    PARTIAL_CUT), then the bands are applied, then a limiter pulls peaks
    that would still go past full scale back down instead of letting them clip.
    """
    if not any(gains):
        return None
    parts = []
    cut = math.ceil(peak_db(gains) * PARTIAL_CUT * 10) / 10
    if cut > 0:
        parts.append(f"volume=-{cut:g}dB")
    parts += [
        f"equalizer=f={c}:t=o:w=1:g={g:g}" for c, g in zip(BANDS_HZ, gains) if g
    ]
    # level=0: alimiter's auto-level would also raise quiet passages.
    parts.append("alimiter=level=0")
    return ",".join(parts)
