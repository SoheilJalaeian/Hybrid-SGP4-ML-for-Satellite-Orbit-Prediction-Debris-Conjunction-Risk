"""Instantaneous occupancy and a buffered, geometric SGP4 screen."""
import csv
import math
from collections import Counter
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree
from sgp4 import omm
from sgp4.api import Satrec, SatrecArray
from sgp4.conveniences import jday_datetime

from .data import GROUPS, RAW

ACTIVE, DEBRIS = GROUPS
COLUMNS = ["active_id", "debris_id", "tca_utc", "miss_km", "speed_kms", "active_age_h",
           "debris_age_h", "flagged", "elapsed_s"]


def population(cfg, manifest, start):
    cc = cfg["catalog"]
    low, high, _ = cc["bands_km"]
    chosen, groups, sats, rows = {}, {}, {}, []
    rejected = Counter()
    for group in GROUPS:
        key = group+".csv"
        with (RAW/key).open(encoding="utf-8-sig", newline="") as source:
            records = list(csv.DictReader(source))
        dates = [r["EPOCH"] for r in records]
        if not dates:
            raise ValueError(f"Empty {group}")
        manifest[key].update(rows=len(records), first=min(dates), last=max(dates),
                             unique_ids=len({r["NORAD_CAT_ID"] for r in records}))
        for rec in records:
            num = int(rec["NORAD_CAT_ID"])
            epoch = datetime.fromisoformat(rec["EPOCH"]).replace(tzinfo=UTC)
            if group == DEBRIS and rec["OBJECT_NAME"].strip() != "COSMOS 2251 DEB":
                rejected["non_fragment"] += 1
                continue
            if epoch > start:
                rejected["future"] += 1
                continue
            if start-epoch > timedelta(days=cc["max_age_days"]):
                rejected["stale"] += 1
                continue
            groups.setdefault(num, set()).add(group)
            if num in chosen:
                rejected["duplicate"] += 1
                if epoch <= chosen[num][0]:
                    continue
            chosen[num] = epoch, group, rec
    conflicts = sorted(k for k, v in groups.items() if len(v)>1)
    jd = jday_datetime(start)
    for num, (epoch, group, rec) in sorted(chosen.items()):
        if num in conflicts:
            rejected["conflict"] += 1
            continue
        sat = Satrec()
        try:
            omm.initialize(sat, rec)
        except (ValueError, OverflowError):
            rejected["invalid"] += 1
            continue
        err, r, v = sat.sgp4(*jd)
        if err or not np.isfinite([r, v]).all():
            rejected[f"sgp4_{err}" if err else "nonfinite"] += 1
            continue
        h = math.hypot(*r)-cfg["radius_km"]
        if not low <= h < high:
            rejected["outside_altitude"] += 1
            continue
        sats[num] = sat
        rows.append(dict(norad=num, group=group, name=rec["OBJECT_NAME"], epoch=epoch,
                         age_h=(start-epoch).total_seconds()/3600, altitude_km=h))
    return pd.DataFrame(rows).set_index("norad"), sats, dict(rejected), conflicts


def sample_catalog(eligible, cfg, frozen):
    rng = np.random.default_rng(cfg["seed"])
    selected = []
    for group in GROUPS:
        ids = eligible.index[eligible.group == group]
        n = min(len(ids), cfg["catalog"]["sizes"][group])
        if not n:
            raise ValueError(f"No eligible {group} at snapshot time")
        keep = frozen[group] if frozen else sorted(rng.choice(ids, size=n, replace=False).tolist())
        if len(keep) != n or len(set(keep)) != n or not set(keep).issubset(ids):
            raise ValueError("Invalid replay sample")
        selected.extend(keep)
    return eligible.loc[selected]


def bands(sample, edges):
    lo, hi, width = edges
    starts = np.arange(lo, hi, width)
    table = pd.DataFrame({"lower_km": starts, "upper_km": starts+width})
    for group, col in zip(GROUPS, ["active", "debris"]):
        alt = sample.loc[sample.group == group, "altitude_km"]
        bins = np.floor((alt-lo)/width).astype(int)
        table[col] = np.bincount(bins, minlength=len(starts))
        table[col+"_pct"] = 100*table[col]/len(alt)
    table["total"] = table.active+table.debris
    assert table.total.sum() == len(sample) == sample.index.nunique()
    return table


def candidates(active, debris, radius):
    ai = np.flatnonzero(np.isfinite(active).all(axis=1))
    di = np.flatnonzero(np.isfinite(debris).all(axis=1))
    neighbors = cKDTree(debris[di]).query_ball_point(active[ai], radius)
    for i, js in zip(ai, neighbors):
        for j in js:
            yield i, di[j]


def refine(relative, lo, hi, tolerance):
    def squared(t):
        return sum(x*x for x in relative(t)[0])
    result = minimize_scalar(squared, bounds=(lo, hi), method="bounded",
                             options={"xatol": tolerance})
    if not result.success:
        raise ValueError("Refinement failed")
    t = min((lo, result.x, hi), key=squared)
    pos, vel = relative(t)
    return float(t), math.hypot(*pos), math.hypot(*vel)


def trajectory(a, b, jd, fraction):
    def relative(t):
        f = fraction + t/86400
        ea, ra, va = a.sgp4(jd, f)
        eb, rb, vb = b.sgp4(jd, f)
        if ea or eb:
            raise ValueError(f"SGP4 error {ea}/{eb}")
        r = tuple(x-y for x, y in zip(ra, rb))
        v = tuple(x-y for x, y in zip(va, vb))
        if not math.isfinite(sum(r)+sum(v)):
            raise ValueError("Non-finite relative state")
        return r, v
    return relative


def screen(sample, sats, start, cc):
    step, end, chunk = (cc[k] for k in ("step_s", "duration_s", "chunk"))
    times = np.arange(0, end+1, step)
    assert times[-1] == end
    ids = sample.index.to_list()
    age = sample.age_h.to_numpy()
    n = int((sample.group == ACTIVE).sum())
    assert (sample.group.iloc[:n] == ACTIVE).all()
    objects = [sats[k] for k in ids]
    array = SatrecArray(objects)
    jd, fr = jday_datetime(start)
    gaps = Counter()
    max_speed = np.zeros(2)
    windows = []
    for first in range(0, len(times), chunk):
        seconds = times[first:first+chunk]
        e, r, v = array.sgp4(np.full(len(seconds), jd), fr+seconds/86400)
        bad = (e != 0) | ~np.isfinite(r).all(axis=2) | ~np.isfinite(v).all(axis=2)
        for i, j in zip(*np.nonzero(bad)):
            gaps[f"{ids[i]}:{int(e[i,j])}"] += 1
        r[bad] = v[bad] = np.nan
        for i, subset in enumerate((v[:n], v[n:])):
            max_speed[i] = max(max_speed[i], np.nanmax(np.linalg.norm(subset, axis=2)))
        # A running upper bound always covers both groups' speeds in this chunk.
        radius = cc["threshold_km"] + max(cc["speed_bound_kms"], max_speed.sum())*step/2
        for j, t in enumerate(seconds):
            for a, b in candidates(r[:n,j], r[n:,j], radius):
                windows.append((int(a), int(b)+n, int(t)))
    best = {}
    errors = Counter()
    for a, b, center in windows:
        relative = trajectory(objects[a], objects[b], jd, fr)
        try:
            t, miss, speed = refine(relative, max(0, center-step), min(end, center+step),
                                    cc["refine_tol_s"])
        except ValueError as exc:
            errors[str(exc)] += 1
            continue
        if (a, b) not in best or miss < best[a, b][0]:
            best[a, b] = (miss, t, speed)
    rows, checks = [], []
    for (a, b), (miss, t, speed) in sorted(best.items(), key=lambda item: item[1]):
        rows.append([ids[a], ids[b], (start+timedelta(seconds=t)).isoformat(), miss, speed,
                     age[a]+t/3600, age[b]+t/3600, miss <= cc["threshold_km"], t])
        if len(checks) < cc["check_pairs"]:
            relative = trajectory(objects[a], objects[b], jd, fr)
            delta = cc["check_step_s"]
            grid = np.arange(max(0, math.floor(t)-step), min(end, math.ceil(t)+step), delta)
            d, u = min((math.hypot(*relative(s)[0]), float(s)) for s in [*grid, min(end, math.ceil(t)+step)])
            if d < miss-1e-5 or abs(t-u) > delta or d-miss > delta*max_speed.sum()/2+1e-5:
                raise ValueError("Fine-grid verification failed")
            checks.append(dict(active=ids[a], debris=ids[b], grid_km=d, difference_km=d-miss,
                               time_difference_s=abs(t-u)))
    df = pd.DataFrame(rows, columns=COLUMNS)
    return df, dict(grid_points=len(times), gaps=dict(gaps), max_speeds_kms=max_speed.tolist(),
                    radius_km=float(radius), windows=len(windows), refinement_errors=dict(errors),
                    candidates=len(rows), flagged=int(df.flagged.sum()), checks=checks)


def analyze(cfg, manifest, start, out, frozen=None):
    eligible, sats, rejected, conflicts = population(cfg, manifest, start)
    sample = sample_catalog(eligible, cfg, frozen)
    sample.to_csv(out/"sample.csv")
    ids = {k: sample.index[sample.group == k].tolist() for k in GROUPS}
    table = bands(sample, cfg["catalog"]["bands_km"])
    table.to_csv(out/"bands.csv", index=False)
    stats = dict(available=eligible.group.value_counts().to_dict(), rejected=rejected,
                 conflicts=conflicts, sizes={k: len(v) for k, v in ids.items()},
                 busiest=table[table.total>0].nlargest(3, "total").to_dict(orient="records"))
    print("Catalog", stats, flush=True)
    approaches, stats["screen"] = screen(sample, sats, start, cfg["catalog"])
    approaches.to_csv(out/"approaches.csv", index=False)
    return table, approaches, stats, ids
