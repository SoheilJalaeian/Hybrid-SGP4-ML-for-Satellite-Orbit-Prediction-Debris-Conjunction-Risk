"""Audit a real run when present. No downloads or synthetic replacements."""
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import socket
import sys

import joblib
import numpy as np
import pandas as pd
import pytest
from PIL import Image
from sgp4.api import Satrec
from sgp4.conveniences import jday_datetime
from sgp4.omm import initialize
from threadpoolctl import threadpool_limits

import run
from src import data, forecast, risk

OUT = Path("outputs")
pytestmark = pytest.mark.skipif(not (OUT/"run.json").exists(), reason="build outputs first")


@pytest.fixture(scope="module")
def saved():
    return json.loads((OUT/"run.json").read_text())


def read(key):
    return pd.read_csv(OUT/(key+".csv"))


def test_all_forecasts(saved):
    df = read("forecasts")
    f = saved["metrics"]["forecast"]
    t0, t1, done = [pd.to_datetime(df[k], utc=True, format="mixed") for k in ["origin", "reference", "completed"]]
    assert (done.isna() | (done <= t0)).all()
    assert not df.duplicated(["norad", "origin"]).any()
    assert df.lead_h.between(18, 30).all()
    np.testing.assert_allclose((t1-t0).dt.total_seconds()/3600, df.lead_h, atol=1e-12, rtol=0)
    cuts = pd.to_datetime(f["cuts"])
    for t in (t0, t1):
        assert (pd.cut(t, cuts, right=False, labels=forecast.PARTS) == df.split).all()
    assert (pd.to_datetime(df.weather_date, utc=True) == t0.dt.normalize()-pd.Timedelta(days=2)).all()
    # Recheck each pair against its raw same-object epoch sequence.
    for num, records in data.history({k: {} for k in data.URLS}):
        epochs = pd.DatetimeIndex([t for t, _ in records])
        mask = df.norad == num
        assert t0[mask].isin(epochs).all() and t1[mask].isin(epochs).all()
        desired = pd.DatetimeIndex(t0[mask]+pd.Timedelta(days=1))
        nearest = epochs[epochs.get_indexer(desired, method="nearest")]
        assert (abs(nearest-desired) == abs(pd.DatetimeIndex(t1[mask])-desired)).all()
    raw, ref, axis = [df[[k+x for x in "xyz"]].to_numpy() for k in ("raw", "ref", "T")]
    np.testing.assert_allclose(((ref-raw)*axis).sum(axis=1), df.target_km, atol=1e-12)
    for key in f["test"]:
        prediction = df[key+"_delta_km"].to_numpy()
        if key in ("orbit", "weather"):
            m = joblib.load(OUT/"models"/(key+".joblib"))
            with threadpool_limits(1):
                np.testing.assert_allclose(m.predict(df[m.feature_names_in_]), prediction, atol=1e-12)
        err = np.linalg.norm(ref-raw-prediction[:, None]*axis, axis=1)
        np.testing.assert_allclose(err, df[key+"_error_km"], atol=1e-10)
        test = err[df.split=="test"]
        assert len(test) == f["test"][key]["n"]
        assert np.median(test) == pytest.approx(f["test"][key]["median"], abs=1e-10)


def test_event_model(saved):
    df = read("events")
    assert df.event_id.is_unique
    for k, ids in saved["event_splits"].items():
        assert set(df.event_id[df.split == k]) == set(ids)
    assert (df.early_days >= 2).all() and df.final_days.between(0, 1, inclusive="left").all()
    assert ((df.final_risk >= -6) == df.high_risk).all()
    bundle = joblib.load(OUT/"models"/"risk.joblib")
    scores = bundle["model"].predict_proba(df[bundle["features"]])[:, 1]
    np.testing.assert_allclose(scores, df.score, atol=1e-12)
    val = df.split == "validation"
    assert risk.cutoff(df.high_risk[val], scores[val]) == pytest.approx(bundle["threshold"])
    test = df.split == "test"
    got = risk.evaluate(df.high_risk[test], scores[test], bundle["threshold"])
    run.compare(got, saved["metrics"]["risk"]["test"]["model"])
    oof = read("oof")
    assert oof.event_id.is_unique and set(oof.event_id) == set(df.event_id)


def test_catalog_output(saved):
    sample, bands, a = map(read, ["sample", "bands", "approaches"])
    assert sample.norad.is_unique and len(sample) == bands.total.sum()
    assert sample.age_h.between(0, 168).all()
    assert sample.altitude_km.between(200, 2000, inclusive="left").all()
    assert set(sample[sample.group==data.GROUPS[1]].name) == {"COSMOS 2251 DEB"}
    for k, col in zip(data.GROUPS, ["active", "debris"]):
        g = sample[sample.group==k]
        assert set(g.norad) == set(saved["sample_ids"][k])
        assert a[col+"_id"].isin(g.norad).all()
        np.testing.assert_array_equal(np.histogram(g.altitude_km, bins=np.arange(200, 2050, 50))[0], bands[col])
    assert not a.duplicated(["active_id", "debris_id"]).any()
    assert a.miss_km.is_monotonic_increasing and ((a.miss_km<=10) == a.flagged).all()
    assert a.flagged.sum() == saved["metrics"]["catalog"]["screen"]["flagged"]
    assert a.elapsed_s.between(0, 21600).all()
    assert "score" not in a


def test_report_links():
    text = (OUT/"REPORT.md").read_text(encoding="utf8")
    for name in re.findall(r"\]\(([^)]+)\)", text):
        if name.startswith("https://"):
            continue
        assert (OUT/name).is_file(), name
        if name.endswith(".png"):
            with Image.open(OUT/name) as img:
                img.verify()


def test_closest_pair_from_original_elements():
    approaches = read("approaches")
    if approaches.empty:
        pytest.skip("No refined candidates")
    first = approaches.iloc[0]
    jd = jday_datetime(datetime.fromisoformat(first.tca_utc))
    positions, velocities = [], []
    for group, num in zip(data.GROUPS, [first.active_id, first.debris_id]):
        with (data.RAW/(group+".csv")).open(encoding="utf-8-sig") as source:
            rows = [r for r in csv.DictReader(source) if int(r["NORAD_CAT_ID"]) == num]
        epoch = pd.Timestamp(read("sample").set_index("norad").loc[num, "epoch"])
        record = next(r for r in rows if pd.Timestamp(r["EPOCH"], tz="UTC") == epoch)
        sat = Satrec()
        initialize(sat, record)
        err, pos, vel = sat.sgp4(*jd)
        assert err == 0
        positions.append(pos)
        velocities.append(vel)
    assert math.dist(*positions) == pytest.approx(first.miss_km, abs=1e-5)
    assert math.dist(*velocities) == pytest.approx(first.speed_kms, abs=1e-7)


def test_replay_without_network(saved, tmp_path, monkeypatch):
    def block(*args, **kwargs):
        pytest.fail("network attempted in offline replay")
    monkeypatch.setattr(socket.socket, "connect", block)
    monkeypatch.setattr(socket, "getaddrinfo", block)
    monkeypatch.setattr(sys, "argv", ["run.py", "--offline", "--replay", "outputs/run.json",
                                     "--out", str(tmp_path)])
    run.main()
    replay = json.loads((tmp_path/"run.json").read_text())
    assert replay["replay_verified"]
    for key in saved["tables"]:
        other = pd.read_csv(tmp_path/(key+".csv"))
        pd.testing.assert_frame_equal(read(key), other, atol=1e-9, rtol=1e-9)
