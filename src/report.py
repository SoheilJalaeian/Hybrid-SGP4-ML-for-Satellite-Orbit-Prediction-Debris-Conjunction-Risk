"""Figures and a Markdown report calculated from the same exported rows."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import precision_recall_curve

from .data import GROUPS, HISTORY

INK, SEA, ORANGE, GRAY = "#172e49", "#007c79", "#bf5022", "#707e90"
METHODS = {"sgp4": "SGP4", "bias": "Training bias", "orbit": "Orbit ML", "weather": "Orbit + weather"}
NAMES = {str(i): k.upper().replace("LANDSAT5", "Landsat 5") for k, i in HISTORY.items()}


def figures(out, pairs, events, bands, snapshot, sizes):
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#bcc8d1", "text.color": INK, "axes.labelcolor": INK,
                         "xtick.color": INK, "ytick.color": INK, "axes.axisbelow": True})

    def finish(fig, key, title, subtitle):
        fig.subplots_adjust(left=.09, right=.96, top=.77, bottom=.16, wspace=.29)
        fig.text(.09, .91, title, fontsize=16, weight="bold")
        fig.text(.09, .84, subtitle, fontsize=10)
        for ax in fig.axes:
            ax.grid(axis="y", color="#e4eaf0")
        fig.savefig(out/"figures"/(key+".png"), dpi=170, facecolor="white")
        plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6))
    for (key, name), color, style in zip(METHODS.items(), [INK, GRAY, ORANGE, SEA], ["-", ":", "--", "-"]):
        x = np.sort(pairs[key+"_error_km"])
        for ax in axes:
            ax.step(x, 100*np.arange(1, len(x)+1)/len(x), where="post", label=name,
                    color=color, lw=2, ls=style)
            ax.set_xlabel("3D disagreement (km)")
    axes[0].set(xlim=(0, 1), ylim=(0, 100), ylabel="Pairs at or below error (%)")
    axes[1].set(xscale="log", xlim=(1, pairs.sgp4_error_km.max()*1.2), ylim=(75, 100.5))
    axes[1].legend(frameon=False, loc="lower right")
    finish(fig, "forecast", "Agreement with the later orbit fit",
           f"{len(pairs):,} held-out pairs  /  Detail below 1 km at left and upper tail on a log scale at right")

    fig, ax = plt.subplots(figsize=(9, 4.6))
    for col, name, color in [("early_risk", "Early risk", INK), ("score", "Logistic model", ORANGE)]:
        p, r, _ = precision_recall_curve(events.high_risk, events[col])
        ax.step(r, p, where="post", color=color, label=name, lw=2)
        flags = events.early_alert if col == "early_risk" else events.model_alert
        tp = events.high_risk[flags].sum()
        if flags.sum():
            ax.scatter(tp/events.high_risk.sum(), tp/flags.sum(), color=color, s=65,
                       edgecolors="white", zorder=4)
    ax.axhline(events.high_risk.mean(), ls=":", color=GRAY, label="Prevalence")
    ax.set(xlim=(-.01, 1.01), ylim=(-.02, 1.03), xlabel="Recall", ylabel="Precision")
    ax.legend(frameon=False, loc="upper right")
    finish(fig, "risk", "Can early messages identify high final assessments?",
           f"{len(events):,} held-out ESA events  /  {events.high_risk.sum()} positives  /  Dots mark the fixed alert rules")

    fig, ax = plt.subplots(figsize=(10, 4.8))
    idx = np.arange(len(bands))
    ax.bar(idx, bands.active, color=INK, label=f"Active ({sizes[GROUPS[0]]:,})")
    ax.bar(idx, bands.debris, bottom=bands.active, color=ORANGE,
           label=f"COSMOS 2251 fragments ({sizes[GROUPS[1]]:,})")
    ax.set_xticks(idx[::2], bands.lower_km.iloc[::2])
    ax.set(xlabel="Lower edge of altitude band (km)", ylabel="Sampled objects", xlim=(-.8, len(idx)))
    ax.legend(frameon=False, loc="upper right")
    finish(fig, "bands", "Orbital occupancy at a single instant",
           snapshot[:19].replace("T", " ")+" UTC  /  Spherical altitude above a 6,371 km Earth")


def fmt(x):
    return "undefined" if x is None else f"{x:.4f}"


def write(out, cfg, snapshot, metrics, manifest, pairs, events, bands, approaches):
    f, r, c = (metrics[k] for k in ("forecast", "risk", "catalog"))
    fc, rc, cc = (cfg[k] for k in ("forecast", "risk", "catalog"))
    example = pairs.iloc[0]
    pairs, events = pairs[pairs.split == "test"], events[events.split == "test"]
    figures(out, pairs, events, bands, snapshot, c["sizes"])
    selected = f["selected"]
    base, best = f["test"]["sgp4"], f["test"][selected]
    rel = f["improvement_pct"]
    ss = f["sensitivity"]
    lo, hi = ss["km_percentiles"]
    uncertainty = ("The range includes zero, so this sample does not show a consistent advantage."
                   if lo <= 0 <= hi else "")
    lead = f["lead_hours"]
    degraded = [NAMES[k] for k, v in f["by_id"].items() if v[selected]["median"] > v["sgp4"]["median"]]
    rows = []
    for group, values in {"Pooled": f["test"], **f["by_id"]}.items():
        for k, s in values.items():
            rows.append(f"| {NAMES.get(group, group)} | {METHODS[k]} | {s['n']} | {s['median']:.4f} | {s['p90']:.4f} | {s['rmse']:.4f} | {s['transverse_mae']:.4f} |")
    val = ", ".join(f"{METHODS[k]} {v['median']:.4f}/{v['p90']:.4f}" for k, v in f["validation"].items())
    alerts = []
    for key, name in (("early", "Early risk"), ("model", "Logistic")):
        a = r["test"][key]
        alerts.append(f"| {name} | {fmt(a['threshold'])} | {fmt(a['ap'])} | {a['alerts']} | {a['tp']} | {a['fp']} | {a['fn']} | {a['tn']} | {fmt(a['precision'])} | {fmt(a['recall'])} | {fmt(a['f2'])} |")
    counts = ", ".join(f"{k} {r['counts'][k]['size']:,} ({r['counts'][k]['sum']} positives)"
                       for k in ["train", "validation", "test"])
    ex = r["excluded"]
    early, logistic = r["test"]["early"], r["test"]["model"]
    event = events[events.high_risk == 1].iloc[0]
    fold_hits = [sum(fold[k]["tp"] for fold in r["folds"]) for k in ("early", "model")]
    s = c["screen"]
    busy = "\n".join(f"| {b['lower_km']}–{b['upper_km']} | {b['total']} | {b['active']} ({b['active_pct']:.2f}%) | {b['debris']} ({b['debris_pct']:.2f}%) |" for b in c["busiest"])
    closest = "\n".join(f"| {x.active_id} | {x.debris_id} | {x.tca_utc[:23].replace('T',' ')} | {x.miss_km:.3f} | {x.speed_kms:.3f} | {x.active_age_h:.2f} / {x.debris_age_h:.2f} | {'yes' if x.flagged else 'no'} |" for x in approaches.head(10).itertuples())
    checks = s["checks"]
    verification = (f"For the closest {len(checks)}, a local {cc['check_step_s']} s grid differed by at most "
                    f"{max(x['difference_km'] for x in checks)*1000:.2f} m and "
                    f"{max(x['time_difference_s'] for x in checks):.3f} s.") if checks else "No candidates to cross-check."
    text = f"""# Near-day orbit forecasts and debris screening

**{METHODS[selected]} changed median 3D disagreement from {base['median']:.4f} to {best['median']:.4f} km** on {len(pairs):,} later pairs. Relative improvement was {fmt(rel)}%. The 90th percentile moved from {base['p90']:.4f} to {best['p90']:.4f} km. Median error increased for {', '.join(degraded) or 'none of the satellites'}.

## 1 · Does a transverse correction help?

Each row compares an older TLE propagated to the later TLE's epoch with that later fit at its own epoch. The reference is a proxy. Absolute accuracy would require independent precision ephemerides. Element epochs do not establish publication times.

| Test sample | Method | Pairs | Median km | P90 km | 3D RMSE km | Transverse MAE km |
|---|---|---:|---:|---:|---:|---:|
{chr(10).join(rows)}

The selected correction improved {ss['paired_wins']:,} individual pairs. Resampling {ss['blocks']} blocks of up to {fc['block_days']} UTC days with replacement {fc['resamples']:,} times gave a central 95% range of **{lo*1000:.1f} to {hi*1000:.1f} m** for raw minus corrected median. {uncertainty} This check keeps satellites and methods together within blocks. It cannot establish performance on other satellites or remove dependence between blocks.

![Cumulative distribution of test errors](figures/forecast.png)

**Weather.** Adding lagged observed F10.7 and Ap changed the test median by {1000*f['weather_minus_orbit_km']:+.1f} m versus orbit features alone. Negative values mean lower disagreement. The weather comparison measures association. Neither B* nor these indices directly measure density. Missing flux and Ap counts were {f['missing']['flux']} and {f['missing']['ap']} across all pairs.

**Selection.** Validation median/p90 in km were {val}. {METHODS[selected]} had the lower ML median. The project rule requires a lower median than SGP4 and at most a {fc['max_p90_increase']:.0%} increase in p90. It selected {METHODS[f['recommended']]} for this benchmark. The training median signed offset was {f['bias_km']:+.5f} km.

From {fc['start']} to {fc['end_exclusive']} (exclusive), {int(lead['count']):,} pairs had a median lead of {lead['50%']:.2f} h (range {lead['min']:.2f}–{lead['max']:.2f}). Both epochs had to fall in the same time partition. Local outputs include paired vectors and errors in `forecasts.csv` and model settings and splits in `run.json`.

**Check one pair.** For {NAMES[str(example.norad)]} at {example.origin}, the later epoch is {example.reference} ({example.lead_h:.6f} h later). Propagating both fits to that later instant gives {example.sgp4_error_km:.6f} km of 3D disagreement and a signed transverse target of {example.target_km:+.6f} km. This is an example from the training data.

## 2 · Can the 48-hour warning predict the final assessment?

The early risk rule caught **{early['tp']} of {int(events.high_risk.sum())}** high assessments with {early['fp']} false alerts. Logistic regression caught **{logistic['tp']}** with {logistic['fp']} false alerts.

The [ESA training archive](https://doi.org/10.5281/zenodo.4463683) supplied {manifest['esa.zip']['rows']:,} messages across {manifest['esa.zip']['events']:,} events. Sequential exclusions were {ex['no_early']:,} without an early message, {ex['no_final']:,} without a qualifying final message among the remainder and {ex['missing_risk']} missing risk values. Stratified event split sizes were {counts}. Test prevalence was {r['counts']['test']['mean']:.3%}.

Predictors use messages available at least {rc['early_days']*24} hours before closest approach. The label uses the last pre-approach message, including time zero, within the final {rc['final_days']*24} hours. A positive means a final log₁₀ risk of at least {rc['log10_threshold']} under the [challenge definition, §4.1](https://arxiv.org/pdf/2008.03069). The logistic threshold maximized validation F2. AP denotes average precision.

| Test rule | Cutoff | AP | Alerts | Hits | False alerts | Misses | True negatives | Precision | Recall | F2 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(alerts)}

**Example.** Event {event.name} had {int(event.available)} eligible messages. Its last early log₁₀ risk was {event.early_risk:.3f} at {event.early_days:.3f} days. The classifier scored {event.score:.4f} and {'alerted' if event.model_alert else 'did not alert'}. The final assessment was {event.final_risk:.3f} at {event.final_days:.3f} days, a positive label.

With only {int(events.high_risk.sum())} test positives, one event moves recall by {100/events.high_risk.sum():.0f} percentage points. In a separate {len(r['folds'])}-fold check over all eligible events, the early rule caught {fold_hits[0]} of {sum(v['sum'] for v in r['counts'].values())} positives and logistic regression caught {fold_hits[1]}. Each fold chose its threshold inside its development data. The local build saves fold scores in `oof.csv` and event data in `events.csv`.

![Precision and recall for the two rankings](figures/risk.png)

[ESA enriched the sample](https://live.kelvins.esa.int/collision-avoidance-challenge/data/). Scores rank assessments. The data cannot establish actual collisions, operational alert rates or chronological generalization.

## 3 · Which altitude bands are busiest?

At **{snapshot}** (UTC), the sample included {c['sizes'][GROUPS[0]]:,} of {c['available'][GROUPS[0]]:,} eligible active objects and {c['sizes'][GROUPS[1]]:,} of {c['available'][GROUPS[1]]:,} eligible COSMOS 2251 fragments. Percentages use each sampled group as denominator. Bands include their lower edge and exclude their upper edge.

| Altitude km | Total | Active | Fragments |
|---|---:|---:|---:|
{busy}

![Instantaneous counts by group](figures/bands.png)

Altitude uses geocentric distance minus {cfg['radius_km']:g} km. The chosen group sizes limit inference to this sample. Occupancy alone cannot quantify risk. The local build saves the sample in `sample.csv` and all bands in `bands.csv`.

## 4 · Which pairs pass within {cc['threshold_km']} km?

**{s['flagged']} distinct pairs** met the geometric threshold over {cc['duration_s']/3600:g} hours. Raw SGP4 covered {s['grid_points']:,} instants at {cc['step_s']} s spacing. There were {sum(s['gaps'].values())} missing states and {sum(s['refinement_errors'].values())} failed refinements. The sum of group maximum speeds was {sum(s['max_speeds_kms']):.3f} km/s. A search radius of {s['radius_km']:g} km produced {s['windows']:,} windows for {s['candidates']:,} distinct refined pairs. {verification}

| Active ID | Fragment ID | Closest approach UTC | Miss km | Relative km/s | Element ages at approach, h | Flag |
|---:|---:|---|---:|---:|---:|---|
{closest}

The local build saves all refined candidates in `approaches.csv`. Times and distances are numerical estimates from these frozen elements. The speed buffer is a heuristic. The screen cannot guarantee safety. [Collision probability requires uncertainty and object size information](https://www.nasa.gov/cara/frequently-asked-questions/). No ESA score or historical ML correction was applied here.

[Input URLs, hashes and coverage](sources.json) · [Full metrics and exclusions](metrics.json) · [Reproduction guide](../README.md)
"""
    (out/"REPORT.md").write_text(text, encoding="utf8")
