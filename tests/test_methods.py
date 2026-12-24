"""Offline checks, including the published Vallado et al. satellite 00005 case."""
from collections import Counter
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from sgp4.io import fix_checksum

from src import catalog, data, forecast, risk

# AIAA 2006-6753 verification materials SGP4-VER.TLE and tcppver.out
L1 = "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753"
L2 = "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"


@pytest.mark.parametrize("minutes, expected", [
    (0, [7022.46529266, -1400.08296755, 0.03995155]),
    (360, [-7154.03120202, -3783.17682504, -3536.19412294])
])
def test_published_sgp4(minutes, expected):
    [(epoch, sat)], _ = data.parse_tles([L1, L2], 5)
    assert epoch.microsecond == 78495062*864 % 1000000
    target = SimpleNamespace(jdsatepoch=sat.jdsatepoch, jdsatepochF=sat.jdsatepochF+minutes/1440)
    r, _ = forecast.state(sat, target, Counter())
    assert np.linalg.norm(r-expected) < .001


def test_tle_validation():
    records, counts = data.parse_tles([L1, L2, L1, L2, L1, fix_checksum(L2.replace("34.", "35.")),
                                      L1, L2[:-1]+"0", L1, L2.replace("00005", "00006")], 5)
    assert len(records) == 1
    assert counts == dict(rows=5, duplicates=2, conflicts=1, bad_checksum=1, bad_pair=1)


def test_propagation_errors():
    counts = Counter()
    for code in (6, 0):
        sat = SimpleNamespace(sgp4=lambda *_: (code, [np.nan]*3, [0.]*3), jdsatepoch=1, jdsatepochF=0)
        assert forecast.state(sat, sat, counts) is None
    assert counts == {"sgp4_6": 1, "nonfinite": 1}


def test_basis_and_sign():
    r = np.array([7000., 0., 0.])
    b = forecast.basis(r, [2., 4., 3.])
    np.testing.assert_allclose(b @ b.T, np.eye(3), atol=1e-14)
    np.testing.assert_array_equal(forecast.correct(r, b[1], 0), r)
    np.testing.assert_allclose(forecast.correct(r, b[1], 2), [7000., 1.6, 1.2])


def test_causal_predictors():
    times = pd.date_range("2001-01-01", periods=6, tz="UTC")
    df = pd.DataFrame(dict(norad=[1, 1, 2], origin=[times[2], times[3], times[3]],
                           reference=[times[3], times[4], times[4]], target_km=[2., 8., 1.]))
    w = pd.DataFrame({"ap": np.arange(6)}, index=times)
    original = forecast.features(df, w, 2)
    assert original.previous_km.isna().tolist() == [True, False, True]
    assert original.previous_km.iloc[1] == 2
    assert original.ap.tolist() == [0, 1, 1]
    w.loc[times[2]:, "ap"] = 800
    df.loc[df.reference > times[3], "target_km"] = -400
    altered = forecast.features(df, w, 2)
    cols = ["previous_km", "no_history", "ap"]
    pd.testing.assert_frame_equal(original[cols], altered[cols])


def test_message_cutoff():
    msg = pd.DataFrame(dict(event_id=9, time_to_tca=[4, 2.3, 1.2, .4, -.1], risk=[-9, -7, -5, -6, -8],
                            miss_distance=10., t_sigma_r=1., c_sigma_r=1.,
                            **{k: v for k, v in zip(risk.VELOCITY, [3, 4, 0])}))
    cfg = dict(early_days=2, final_days=1, log10_threshold=-6)
    df, _ = risk.events(msg, cfg)
    assert df.loc[9, ["early_risk", "available", "final_risk", "high_risk", "speed_ms"]].tolist() == [-7, 2, -6, 1, 5]
    msg.loc[2, ["risk", "miss_distance"]] = [-20, 30]
    pd.testing.assert_frame_equal(df, risk.events(msg, cfg)[0])
    msg.loc[3, "risk"] = -30
    altered = risk.events(msg, cfg)[0]
    pd.testing.assert_frame_equal(df[risk.FEATURES], altered[risk.FEATURES])
    assert altered.loc[9, "high_risk"] == 0


def test_no_alerts_and_f2():
    y, p = np.array([1, 0, 1]), np.array([.9, .5, .4])
    assert risk.cutoff(y, p) == .4
    assert risk.evaluate(y, p, 1.)["precision"] is None
    assert risk.evaluate(y, p, .4)["f2"] == pytest.approx(10/11)


def test_boundary_bins():
    sample = pd.DataFrame(dict(group=list(data.GROUPS), altitude_km=[249.99, 250.00]))
    b = catalog.bands(sample, [200, 2000, 50])
    assert b.total.sum() == 2 and len(b) == 36
    assert b.active.iloc[0] == b.debris.iloc[1] == 1


def test_between_grid_crossing():
    def relative(t):
        return [12*(t-10), 3, 0], [12, 0, 0]
    for t in (0, 20):
        r = np.array([relative(t)[0]])
        assert not list(catalog.candidates(r, np.zeros_like(r), 10))
        assert list(catalog.candidates(r, np.zeros_like(r), 180)) == [(0, 0)]
    t, miss, speed = catalog.refine(relative, 0, 20, .0001)
    assert abs(t-10) < .1 and abs(miss-3) < .01 and speed == 12
    assert catalog.refine(relative, 0, 5, .0001)[0] == 5


def test_corruption_stops_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "RAW", tmp_path)
    path = tmp_path/"esa.zip"
    path.write_bytes(b"broken")
    data.save(tmp_path/"manifest.json", {"esa.zip": dict(sha256="bad", url=data.URLS["esa.zip"])})
    with pytest.raises(ValueError, match="mismatch"):
        data.cache()
