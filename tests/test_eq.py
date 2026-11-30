import pytest

from kexp_cli.eq import (
    BANDS_HZ, DEFAULT_PRESET, PARTIAL_CUT, PRESETS, EqError, build_filter, parse_eq, peak_db, response_db,
)


def test_bands_are_iso_octaves():
    assert BANDS_HZ == (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)


def test_default_preset_is_the_chosen_curve():
    assert DEFAULT_PRESET == "default"
    assert PRESETS["default"] == (5, 8, 7, 6, 4, 5, 6, 10, 9, 7)


def test_every_preset_has_one_gain_per_band():
    for name, gains in PRESETS.items():
        assert len(gains) == len(BANDS_HZ), name


def test_flat_is_all_zero():
    assert set(PRESETS["flat"]) == {0}


# --- parse_eq ---------------------------------------------------------------

@pytest.mark.parametrize("name", ["bass", "BASS", " bass "])
def test_parse_preset_name(name):
    assert parse_eq(name) == PRESETS["bass"]


def test_parse_custom_gains():
    assert parse_eq("1,2,3,4,5,-1,-2,-3,0.5,0") == (1, 2, 3, 4, 5, -1, -2, -3, 0.5, 0)


@pytest.mark.parametrize("bad", [
    "loud",                       # unknown preset
    "1,2,3",                      # too few bands
    "1,2,3,4,5,6,7,8,9,10,11",    # too many bands
    "1,2,3,4,5,6,7,8,9,x",        # not a number
    "1,2,3,4,5,6,7,8,9,21",       # above +20 dB
    "1,2,3,4,5,6,7,8,9,-21",      # below -20 dB
    "1,2,3,4,5,6,7,8,9,nan",
    "1,2,3,4,5,6,7,8,9,inf",
])
def test_parse_rejects_bad_values(bad):
    with pytest.raises(EqError):
        parse_eq(bad)


def test_parse_error_names_the_presets():
    with pytest.raises(EqError, match="bass"):
        parse_eq("loud")


# --- response ---------------------------------------------------------------

def test_single_band_peaks_at_its_gain_at_its_centre():
    gains = (0, 0, 0, 0, 0, 6, 0, 0, 0, 0)
    assert response_db(gains, 1000) == pytest.approx(6, abs=0.01)
    assert abs(response_db(gains, 62)) < 0.1  # far away: untouched


def test_flat_response_is_zero():
    assert peak_db(PRESETS["flat"]) == 0


def test_overlapping_bands_peak_above_the_largest_single_gain():
    # Neighbouring octave bands overlap, so the default curve's real peak is
    # well above its biggest band (+10 dB). Headroom must cover the real peak.
    assert peak_db(PRESETS["default"]) > 12


def test_all_cuts_need_no_headroom():
    assert peak_db((-3,) * 10) == 0


# --- build_filter -----------------------------------------------------------

def test_flat_builds_no_filter():
    assert build_filter(PRESETS["flat"]) is None


def test_filter_chain_order_and_bands():
    gains = (0, 0, 0, 0, 0, 6, 0, 0, 0, 0)
    parts = build_filter(gains).split(",")
    assert parts[0].startswith("volume=-")
    assert parts[1] == "equalizer=f=1000:t=o:w=1:g=6"
    assert parts[-1] == "alimiter=level=0"
    assert len(parts) == 3  # zero-gain bands are left out


def test_cut_is_half_the_peak():
    # A full cut (the whole peak boost) was too quiet, so the signal is turned
    # down by half of it and the limiter handles what is left.
    assert PARTIAL_CUT == 0.5
    f = build_filter(PRESETS["default"])
    cut = float(f.split(",")[0].removeprefix("volume=-").removesuffix("dB"))
    half = peak_db(PRESETS["default"]) / 2
    assert half <= cut < half + 0.11
    assert cut == 7.1


def test_all_cuts_have_no_volume_stage():
    parts = build_filter((-3,) * 10).split(",")
    assert not parts[0].startswith("volume")
    assert len([p for p in parts if p.startswith("equalizer=")]) == 10


def test_limiter_does_not_auto_level():
    # alimiter's default level=1 would also raise quiet passages, so it must
    # be turned off.
    assert build_filter(PRESETS["default"]).endswith("alimiter=level=0")
