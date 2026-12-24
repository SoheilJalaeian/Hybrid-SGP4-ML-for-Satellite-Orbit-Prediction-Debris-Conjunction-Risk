"""Run from the project root. Offline execution only reads the verified cache."""
import argparse
import json
import math
import os
import platform
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", str(Path(".mpl").resolve()))

from threadpoolctl import threadpool_limits

from src import catalog, forecast, risk, report
from src.data import GROUPS, RAW, cache, digest, now, save


def compare(a, b, key="metrics"):
    if type(a) is not type(b):
        raise ValueError(f"{key} type changed")
    if isinstance(a, dict):
        if a.keys() != b.keys():
            raise ValueError(f"{key} fields changed")
        for k in a:
            compare(a[k], b[k], f"{key}.{k}")
    elif isinstance(a, list):
        if len(a) != len(b):
            raise ValueError(f"{key} length changed")
        for i, (x, y) in enumerate(zip(a, b)):
            compare(x, y, f"{key}[{i}]")
    elif isinstance(a, float):
        if not math.isclose(a, b, abs_tol=1e-9, rel_tol=1e-9):
            raise ValueError(f"{key} differs: {a} vs {b}")
    elif a != b:
        raise ValueError(f"{key} differs: {a} vs {b}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fetch", action="store_true", help="download missing inputs once")
    mode.add_argument("--offline", action="store_true")
    p.add_argument("--config", type=Path)
    p.add_argument("--replay", type=Path)
    p.add_argument("--out", type=Path, default=Path("outputs"))
    args = p.parse_args()
    out = args.out
    if args.replay and (not args.offline or args.config or out.resolve() == args.replay.parent.resolve()):
        p.error("Replay requires --offline, its saved config, and a different output directory")
    if out.resolve().is_relative_to(RAW.resolve()):
        p.error("Outputs must be separate from raw inputs")
    start = time.perf_counter()
    prior = json.loads(args.replay.read_text(encoding="utf8")) if args.replay else {}
    cfg = prior["config"] if prior else json.loads((args.config or Path("config.json")).read_text())
    if not math.isclose(sum(cfg["split_fractions"]), 1):
        p.error("split fractions must sum to one")
    manifest = cache(args.fetch)
    hashes = {k: v["sha256"] for k, v in manifest.items()}
    snapshot = max(manifest[g+".csv"]["retrieved_utc"] for g in GROUPS)
    if prior:
        compare(prior["hashes"], hashes, "raw")
        compare(prior["snapshot_utc"], snapshot, "snapshot")
    (out/"models").mkdir(parents=True, exist_ok=True)
    (out/"figures").mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        pairs, fc, fa = forecast.analyze(cfg, manifest, out, prior.get("forecast_splits"))
        events, rc, ra = risk.analyze(cfg, manifest, out, prior.get("event_splits"))
        bands, approaches, cc, ids = catalog.analyze(
            cfg, manifest, datetime.fromisoformat(snapshot), out, prior.get("sample_ids"))
    metrics = dict(forecast=fc, risk=rc, catalog=cc)
    if args.fetch:
        save(RAW/"manifest.json", manifest)
    save(out/"sources.json", manifest)
    save(out/"metrics.json", metrics)
    metrics = json.loads((out/"metrics.json").read_text())
    report.write(out, cfg, snapshot, metrics, manifest, pairs, events, bands, approaches)
    files = ["forecasts", "events", "oof", "sample", "bands", "approaches"]
    tables = {k: digest(out/(k+".csv")) for k in files}
    if prior:
        compare(prior["metrics"], metrics)
        compare(prior["sample_ids"], ids, "samples")
        compare(prior["event_splits"], ra, "events")
        print("Replay matched. Byte-identical tables:", tables == prior["tables"])
    run = dict(config=cfg, snapshot_utc=snapshot, hashes=hashes, sample_ids=ids, tables=tables,
               forecast_splits=fa, event_splits=ra, metrics=metrics, python=platform.python_version(),
               requirements_sha256=digest(Path("requirements.txt")), finished_utc=now(),
               runtime_s=time.perf_counter()-start, offline=args.offline, replay_verified=bool(prior))
    save(out/"run.json", run)
    print(out/"REPORT.md", f"({run['runtime_s']:.1f} s)")


if __name__ == "__main__":
    main()
