"""Compare forecasts on the same later-fit proxy at a common TEME epoch."""
from bisect import bisect_left
from collections import Counter
from datetime import timedelta

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .data import RAW, history

PARTS = ["train", "validation", "test"]
ORBIT = ["lead_h", "incl_rad", "ecc", "motion_rad_min", "bstar", "alt_km",
         "previous_km", "no_history"]
WEATHER = ["flux", "ap"]


def basis(r, v):
    radial = r / np.linalg.norm(r)
    normal = np.cross(r, v)
    normal /= np.linalg.norm(normal)
    return np.array([radial, np.cross(normal, radial), normal])


def correct(r, transverse, prediction):
    return r + np.asarray(prediction)[..., None] * transverse


def state(sat, at, rejected):
    code, r, v = sat.sgp4(at.jdsatepoch, at.jdsatepochF)
    if code or not np.isfinite([r, v]).all():
        rejected[f"sgp4_{code}" if code else "nonfinite"] += 1
        return None
    return np.array(r), np.array(v)


def pairs(num, records, cuts, leads, radius, counts):
    low, goal, high = leads
    times = [t for t, _ in records]
    for i, (t0, a) in enumerate(records):
        if not cuts[0] <= t0 < cuts[-1]:
            continue
        want = t0 + timedelta(hours=goal)
        j = bisect_left(times, want)
        options = [k for k in (j-1, j) if i < k < len(times)
                   and low <= (times[k]-t0).total_seconds()/3600 <= high]
        if not options:
            counts["unmatched"] += 1
            continue
        t1, b = records[min(options, key=lambda k: abs(times[k]-want))]
        part = next(k for k in range(3) if t0 < cuts[k+1])
        if t1 >= cuts[part+1]:
            counts["cross_boundary"] += 1
            continue
        states = state(a, a, counts), state(a, b, counts), state(b, b, counts)
        if any(s is None for s in states):
            continue
        (origin, _), (r, v), (ref, _) = states
        transverse = basis(r, v)[1]
        row = dict(norad=num, origin=t0, reference=t1, split=PARTS[part],
                   lead_h=(t1-t0).total_seconds()/3600, incl_rad=a.inclo, ecc=a.ecco,
                   motion_rad_min=a.no_kozai, bstar=a.bstar, alt_km=np.linalg.norm(origin)-radius,
                   target_km=(ref-r) @ transverse)
        for name, vec in [("raw", r), ("ref", ref), ("T", transverse)]:
            row.update(zip([name+x for x in "xyz"], vec))
        yield row


def features(df, weather, lag):
    # If two origins share a completed target, prefer the later origin.
    done = df.sort_values(["reference", "origin"])[["norad", "reference", "target_km"]]
    df = pd.merge_asof(df.sort_values("origin"),
                       done.rename(columns={"reference": "completed", "target_km": "previous_km"}),
                       by="norad", left_on="origin", right_on="completed", direction="backward")
    df["no_history"] = df.completed.isna().astype(int)
    df["weather_date"] = df.origin.dt.normalize() - pd.Timedelta(days=lag)
    return df.join(weather, on="weather_date", validate="many_to_one")


def load_weather(manifest):
    w = pd.read_csv(RAW/"weather.csv", usecols=["DATE", "F10.7_OBS", "F10.7_DATA_TYPE", "AP_AVG"])
    manifest["weather.csv"].update(rows=len(w), first=w.DATE.min(), last=w.DATE.max())
    w.index = pd.to_datetime(w.DATE, utc=True)
    return pd.DataFrame({"flux": w["F10.7_OBS"].where(w["F10.7_DATA_TYPE"] == "OBS"),
                         "ap": w.AP_AVG})


def scores(rows, name):
    err = rows[name+"_error_km"].to_numpy()
    return dict(n=len(err), median=float(np.median(err)), p90=float(np.percentile(err, 90)),
                rmse=float(np.sqrt(np.mean(err**2))),
                transverse_mae=float((rows.target_km-rows[name+"_delta_km"]).abs().mean()))


def block_sensitivity(test, winner, cfg):
    """Resample contiguous groups of origins, keeping satellites and methods paired."""
    fc = cfg["forecast"]
    blocks = (test.origin-test.origin.min().normalize()).dt.days // fc["block_days"]
    values = test[["sgp4_error_km", winner+"_error_km"]].to_numpy()
    groups = list(test.groupby(blocks).indices.values())
    rng = np.random.default_rng(cfg["seed"])
    draws = []
    for _ in range(fc["resamples"]):
        ix = np.concatenate([groups[j] for j in rng.integers(len(groups), size=len(groups))])
        base, hybrid = np.median(values[ix], axis=0)
        draws.append(base-hybrid)
    return dict(blocks=len(groups), km_percentiles=np.percentile(draws, [2.5, 97.5]).tolist(),
                paired_wins=int((values[:, 1] < values[:, 0]).sum()))


def analyze(cfg, manifest, out, frozen=None):
    fc = cfg["forecast"]
    start, end = (pd.Timestamp(fc[k], tz="UTC") for k in ("start", "end_exclusive"))
    cuts = [start, *[start + timedelta(seconds=round((end-start).total_seconds()*x))
                     for x in np.cumsum(cfg["split_fractions"])[:2]], end]
    rejected = Counter()
    rows = [row for num, records in history(manifest)
            for row in pairs(num, records, cuts, fc["lead_hours"], cfg["radius_km"], rejected)]
    df = features(pd.DataFrame(rows), load_weather(manifest), fc["weather_lag_days"])
    keys = [f"{num}/{t0.isoformat()}/{t1.isoformat()}"
            for num, t0, t1 in zip(df.norad, df.origin, df.reference)]
    assignments = dict(zip(keys, df.split))
    if frozen is not None:
        if assignments != frozen:
            raise ValueError("Forecast pairs or time assignments changed")
        df["split"] = [frozen[k] for k in keys]
    counts = df.groupby(["norad", "split"]).size().unstack(fill_value=0)
    print(counts, df[WEATHER].count(), flush=True)
    if set(df.split) != set(PARTS):
        raise ValueError("Missing forecast partition")
    train = df[df.split == "train"]
    bias = float(train.target_km.median())
    models = {}
    for name, cols in [("orbit", ORBIT), ("weather", ORBIT+WEATHER)]:
        if len(df) < fc["ridge_below"]:
            model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                  Ridge(alpha=fc["ridge_alpha"]))
        else:
            model = HistGradientBoostingRegressor(random_state=cfg["seed"], **fc["boost"])
        model.fit(train[cols], train.target_km)
        models[name] = (model, cols)
        joblib.dump(model, out/"models"/(name+".joblib"))

    def evaluate(frame):
        predictions = {"sgp4": 0., "bias": bias}
        predictions.update({k: m.predict(frame[cols]) for k, (m, cols) in models.items()})
        r, ref, t = [frame[[key+x for x in "xyz"]].to_numpy() for key in ("raw", "ref", "T")]
        for key, delta in predictions.items():
            df.loc[frame.index, key+"_delta_km"] = delta
            df.loc[frame.index, key+"_error_km"] = np.linalg.norm(ref-correct(r, t, delta), axis=1)
        return {k: scores(df.loc[frame.index], k) for k in predictions}

    val = evaluate(df[df.split == "validation"])
    winner = min(models, key=lambda k: val[k]["median"])
    ok = (val[winner]["median"] < val["sgp4"]["median"] and
          val[winner]["p90"] <= val["sgp4"]["p90"]*(1+fc["max_p90_increase"]))
    recommended = winner if ok else "sgp4"
    test = evaluate(df[df.split == "test"])
    evaluate(train)
    by_id = {str(num): {k: scores(group, k) for k in test}
             for num, group in df[df.split == "test"].groupby("norad")}
    df.to_csv(out/"forecasts.csv", index=False)
    med = test["sgp4"]["median"]
    stats = dict(cuts=list(map(str, cuts)), counts=counts.to_dict(orient="index"),
                 rejected=dict(rejected), lead_hours=df.lead_h.describe().to_dict(),
                 missing=df[WEATHER].isna().sum().to_dict(), bias_km=bias,
                 regression=type(model).__name__, validation=val, selected=winner,
                 recommended=recommended, test=test, by_id=by_id,
                 improvement_pct=100*(med-test[winner]["median"])/med if med else None,
                 weather_minus_orbit_km=test["weather"]["median"]-test["orbit"]["median"])
    stats["sensitivity"] = block_sensitivity(df[df.split == "test"], winner, cfg)
    return df, stats, assignments
