"""ESA event-level assessment benchmark. Never applied to the GP catalog."""
from io import BytesIO
from zipfile import ZipFile

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, confusion_matrix, precision_recall_curve
from sklearn.base import clone
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .data import RAW

VELOCITY = ["relative_velocity_"+k for k in "rtn"]
FEATURES = ["early_risk", "early_days", "miss_distance", "speed_ms",
            "t_sigma_r", "c_sigma_r", "available"]


def messages(manifest):
    cols = ["event_id", "time_to_tca", "risk", "miss_distance", *VELOCITY, "t_sigma_r", "c_sigma_r"]
    with ZipFile(RAW/"esa.zip") as archive:
        name, = [n for n in archive.namelist() if n.endswith("/train_data.zip")]
        with ZipFile(BytesIO(archive.read(name))) as inner, inner.open("train_data.csv") as stream:
            msg = pd.read_csv(stream, usecols=cols)
    manifest["esa.zip"].update(rows=len(msg), events=int(msg.event_id.nunique()),
                               member=name+"/train_data.csv",
                               dates="2015-2019 per ESA, calendar dates anonymized",
                               lead_days=[float(msg.time_to_tca.min()), float(msg.time_to_tca.max())])
    return msg


def events(msg, rc):
    ordered = msg.sort_values("time_to_tca", ascending=False, kind="stable")
    early = ordered[ordered.time_to_tca >= rc["early_days"]]
    late = ordered[(ordered.time_to_tca >= 0) & (ordered.time_to_tca < rc["final_days"])]
    x = early.drop_duplicates("event_id", keep="last").set_index("event_id").rename(
        columns={"time_to_tca": "early_days", "risk": "early_risk"})
    x["available"] = early.groupby("event_id").size()
    x["speed_ms"] = np.linalg.norm(x[VELOCITY].to_numpy(), axis=1)
    labels = late.drop_duplicates("event_id", keep="last").set_index("event_id")
    df = x[FEATURES].join(labels[["risk", "time_to_tca"]].rename(
        columns={"risk": "final_risk", "time_to_tca": "final_days"}), how="inner")
    good = np.isfinite(df[["early_risk", "final_risk"]]).all(axis=1)
    excluded = dict(no_early=int(msg.event_id.nunique()-len(x)), no_final=len(x)-len(df),
                    missing_risk=int((~good).sum()))
    df = df.loc[good].sort_index().copy()
    df["high_risk"] = (df.final_risk >= rc["log10_threshold"]).astype(int)
    return df, excluded


def partition(df, cfg, frozen):
    if frozen is None:
        a, b, c = cfg["split_fractions"]
        train, rest = train_test_split(df.index, train_size=a, random_state=cfg["seed"],
                                       stratify=df.high_risk)
        val, test = train_test_split(rest, train_size=b/(b+c), random_state=cfg["seed"],
                                     stratify=df.loc[rest, "high_risk"])
        frozen = dict(train=train.tolist(), validation=val.tolist(), test=test.tolist())
    ids = sum(frozen.values(), [])
    if len(set(ids)) != len(ids) or set(ids) != set(df.index):
        raise ValueError("Overlapping or missing event assignments")
    for part, index in frozen.items():
        df.loc[index, "split"] = part
        if df.loc[index, "high_risk"].nunique() != 2:
            raise ValueError("Insufficient events for a two-class evaluation")
    return frozen


def cutoff(y, scores):
    p, r, thresholds = precision_recall_curve(y, scores)
    f2 = np.divide(5*p*r, 4*p+r, out=np.zeros_like(p), where=(4*p+r)>0)
    return float(thresholds[np.argmax(f2[:-1])])


def evaluate(y, scores, threshold):
    tn, fp, fn, tp = map(int, confusion_matrix(y, scores >= threshold, labels=[0, 1]).ravel())
    denom = 5*tp+4*fn+fp
    return dict(threshold=threshold, ap=float(average_precision_score(y, scores)),
                tp=tp, fp=fp, fn=fn, tn=tn, alerts=tp+fp, precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None, f2=5*tp/denom if denom else None)


def sensitivity(df, model, cfg, out):
    """Outer held-out events never participate in the inner threshold choice."""
    rc = cfg["risk"]
    cv = StratifiedKFold(rc["folds"], shuffle=True, random_state=cfg["seed"])
    results, rows = [], []
    for fold, (dev, hold) in enumerate(cv.split(df, df.high_risk)):
        fit, tune = train_test_split(df.iloc[dev], test_size=0.2, random_state=cfg["seed"],
                                     stratify=df.iloc[dev].high_risk)
        m = clone(model).fit(fit[FEATURES], fit.high_risk)
        t = cutoff(tune.high_risk, m.predict_proba(tune[FEATURES])[:, 1])
        h = df.iloc[hold]
        score = m.predict_proba(h[FEATURES])[:, 1]
        rows.append(h[["high_risk", "early_risk"]].assign(fold=fold, score=score, threshold=t))
        results.append(dict(model=evaluate(h.high_risk, score, t),
                            early=evaluate(h.high_risk, h.early_risk, rc["log10_threshold"])))
    pd.concat(rows).sort_index().to_csv(out/"oof.csv")
    return results


def analyze(cfg, manifest, out, frozen=None):
    rc = cfg["risk"]
    df, excluded = events(messages(manifest), rc)
    assignments = partition(df, cfg, frozen)
    summary = df.groupby("split").high_risk.agg(["size", "sum", "mean"])
    print("ESA events, positives, prevalence", summary, excluded, flush=True)
    train, val, test = [df.loc[assignments[k]] for k in ("train", "validation", "test")]
    model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                          LogisticRegression(random_state=cfg["seed"], **rc["logistic"]))
    model.fit(train[FEATURES], train.high_risk)
    threshold = cutoff(val.high_risk, model.predict_proba(val[FEATURES])[:, 1])
    joblib.dump(dict(model=model, threshold=threshold, features=FEATURES), out/"models"/"risk.joblib")
    df["score"] = model.predict_proba(df[FEATURES])[:, 1]
    df["model_alert"] = df.score >= threshold
    df["early_alert"] = df.early_risk >= rc["log10_threshold"]
    df.to_csv(out/"events.csv")
    stats = dict(excluded=excluded, counts=summary.to_dict(orient="index"))
    for name in ("validation", "test"):
        g = df[df.split == name]
        stats[name] = dict(model=evaluate(g.high_risk, g.score, threshold),
                           early=evaluate(g.high_risk, g.early_risk, rc["log10_threshold"]))
    stats["folds"] = sensitivity(df, model, cfg, out)
    return df, stats, assignments
