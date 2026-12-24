# Hybrid SGP4 + ML for Satellite Orbit Prediction & Debris Conjunction Risk

**One-day project roadmap · 08:00–18:00 local time · One developer · CPU laptop**

By 18:00, deliver a reproducible research prototype and a short Markdown report. The headline result is whether a learned correction reduces SGP4 position disagreement with a later orbital element set. The same report should show how well early warnings identify high-risk conjunctions, which altitude bands contain the most sampled objects, and which satellite–debris pairs warrant a closer look in a simulated forecast.

**Choose a residual corrector for the day.** SGP4 supplies the trajectory. A small regression model learns a correction along the direction of orbital travel, where timing errors can produce substantial displacement. This keeps training cheap and leaves time for an independent conjunction classifier, validation and an offline rerun. A measured negative result is a valid project outcome.

## 1. What the finished demo must answer

| Question | Evidence to show | What the evidence supports |
|---|---|---|
| Does ML improve a roughly 24-hour forecast? | Held-out 3D position errors for SGP4, a simple bias correction and ML | Agreement with a later TLE for the studied satellites |
| Do solar and geomagnetic conditions help? | Same test rows scored with and without lagged F10.7 and Ap | Predictive value of drag-related features, without inferring atmospheric density |
| Can an early warning identify a high final risk assessment? | Precision–recall curve, alert counts and missed events at a fixed threshold | Classification of historical ESA conjunction assessments |
| Where is the sample concentrated? | Object counts and shares by 50 km altitude band, split by group | Occupancy of the selected sample at a stated UTC instant |
| Which projected pairs pass close together? | Ranked closest approaches over six hours, with times, separation and speed | Geometric screening for the sampled active satellites and debris |

Keep the three data paths separate. Archived TLEs train the forecaster. Historical ESA messages train the classifier. A current CelesTrak snapshot drives congestion and geometric screening. **Never attach an ESA classifier score to a live TLE pair.** The snapshot lacks the matching event history and uncertainty information. [NASA’s conjunction assessment FAQ](https://www.nasa.gov/cara/frequently-asked-questions/) explains the roles of covariance and combined object size in collision probability. This project is for research and education only.

## 2. Build schedule

The ten-hour window includes a 30-minute lunch and a 30-minute contingency. All times below are local work times. All orbital epochs and event times use UTC.

| Time | Work | Exit check before moving on |
|---|---|---|
| 08:00–08:45 | Create the environment, start the ESA download first, cache the CelesTrak files and inspect their schemas. | Open each source locally. Print IDs, epoch ranges, weather overlap and ESA event counts. |
| 08:45–09:45 | Parse historical TLEs, implement SGP4 propagation and construct time-ordered forecast pairs. | Inspect one pair by hand. Both states refer to the same object and target instant. |
| 09:45–10:45 | Compute the baseline, local orbital frame, past residuals, weather join and time splits. | Count usable rows by object and split. Confirm zero future-looking features. |
| 10:45–11:45 | Fit the bias baseline and two regression variants. Compare validation errors, freeze settings and export test results. | Produce a paired error table and a plot. Record any degradation. |
| 11:45–12:15 | Lunch and checkpoint. | Save a working forecast run and check that the ESA archive opens. |
| 12:15–13:45 | Build one row per ESA event, fit a classifier, select the alert threshold and evaluate. | Show event counts, positive counts, baseline comparison and held-out confusion matrix. |
| 13:45–14:30 | Normalize current elements, propagate to a common time and calculate band occupancy. | Counts reconcile with the number of valid unique objects. |
| 14:30–15:45 | Screen active–debris pairs, refine closest approaches and check a known crossing. | Export a ranked table or a documented zero-event result with search coverage. |
| 15:45–16:30 | Assemble the report, figures, configuration and model files. | Every headline number can be traced to a saved table. |
| 16:30–17:00 | Contingency for data, performance or test failures. | Freeze scope and inputs. Leave the final hour intact. |
| 17:00–18:00 | Run tests, reproduce from cache in a clean output directory, document setup and rehearse the demo. | Offline rerun passes, counts and metrics agree, report links open. |

## 3. Inputs and setup

### Download once at the start

| Input | Specific source | First check |
|---|---|---|
| Multiple real two-line element sets (TLEs) per object | [CelesTrak historical archives](https://celestrak.org/NORAD/archives/) · [NOAA 15](https://celestrak.org/NORAD/archives/legacy/noaa-15.zip) · [NOAA 16](https://celestrak.org/NORAD/archives/legacy/noaa-16.zip) · [Landsat 5](https://celestrak.org/NORAD/archives/legacy/landsat5.zip) | Start with the common 2001–2003 window. Verify actual coverage and cadence before fixing dates. These are legacy archives through 2004. |
| Historical space weather | [CelesTrak SW-All.csv](https://celestrak.org/SpaceData/SW-All.csv) · [column definitions](https://celestrak.org/SpaceData/SpaceWx-format.php) | The archive years require the full history. Check `DATE`, `F10.7_OBS`, `F10.7_DATA_TYPE` and `AP_AVG`. |
| Historical conjunction data messages (CDMs) | [ESA Collision Avoidance Challenge on Zenodo](https://zenodo.org/records/4463683) · [ESA data dictionary](https://live.kelvins.esa.int/collision-avoidance-challenge/data/) | Download the roughly 221 MB ZIP. Locate `train_data.csv` and read only the columns in section 5. Reserve the official test data because its late messages are withheld. |
| Current general perturbations (GP) elements | [Active satellites](https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=csv) · [COSMOS 2251 debris](https://celestrak.org/NORAD/elements/gp.php?GROUP=cosmos-2251-debris&FORMAT=csv) | Verify the CSV header, nonempty rows, group labels, epochs and NORAD IDs. |

Use the actual TLE lines for the historical experiment. Use [GP CSV for the current catalog](https://celestrak.org/NORAD/documentation/gp-data-formats.php) so six-digit catalog IDs are retained. A single latest snapshot cannot provide a same-object history for supervised forecasting.

Cache original files under `data/raw/`. Record source URL, retrieval time in UTC, checksum, row counts and date range in a manifest. Follow [CelesTrak’s usage policy](https://celestrak.org/usage-policy.php). Request compressed responses, cache each update and stop on HTTP errors. GP and weather update intervals are two and three hours respectively. No polling is needed for this project.

### Minimal implementation

Use Python 3.13, a virtual environment, and a single command-line entry point. Avoid a database, GPU dependency and web server. Start with these PowerShell commands from the project folder.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install numpy pandas scipy scikit-learn sgp4 matplotlib requests joblib pytest
.\.venv\Scripts\python.exe -m pip freeze | Set-Content -Encoding ascii requirements.txt
```

Keep model settings, time cutoffs, sample sizes, screen parameters and seed `42` in `config.json`. Save the resolved configuration with every run.

## 4. Forecasting experiment

### Build trustworthy labels

1. Parse adjacent TLE lines beginning with `1 ` and `2 `. Check matching catalog IDs and checksums, deduplicate by ID and epoch, and sort each object chronologically. Count rejected records and conflicting duplicates.
2. For each older element set A at time `t0`, find the same object's later set B closest to `t0 + 24 h`, within **18–30 hours**. Skip unmatched origins. Use the actual elapsed hours as a requested forecast horizon and report its distribution. This is a near-day benchmark.
3. At B's exact epoch `t1`, propagate both A and B using the same [Python SGP4 implementation](https://pypi.org/project/sgp4/). Use `Satrec.twoline2rv`, the default WGS-72 constants and split Julian dates. Keep positions in km and velocities in km/s in the same Earth-centered TEME frame. Reject and count nonzero SGP4 error codes or nonfinite states.
4. Treat B at its own epoch as a **reference proxy**. Later elements are another orbital fit and can contain errors. Archive epochs also do not establish exact publication times. Describe this as a retrospective comparison. Independent precision ephemerides would be needed to establish absolute accuracy.

### Define the correction

Use the forecast state from A at `t1` to construct radial, transverse and normal unit vectors. Learn one signed transverse residual. Leave the other two components unchanged.

```text
r, v       = SGP4(A, t1)
r_ref, _   = SGP4(B, t1)
R          = normalize(r)
N          = normalize(cross(r, v))
T          = cross(N, R)
target_km  = dot(r_ref - r, T)
r_hybrid   = r + predicted_target_km * T
error_km   = norm(r_ref - r_hybrid)
```

For example, a +2 km predicted correction moves the forecast 2 km along T. A zero prediction must reproduce the original SGP4 position exactly. Never construct T from the future reference.

### Train and compare

| Component | Implementation decision |
|---|---|
| Orbit features | Actual lead time, inclination, eccentricity, mean motion, B* drag term, origin altitude and the most recent completed transverse residual. Include a missing-history indicator. |
| Weather features | Use observed F10.7 and daily Ap from UTC date `date(t0) − 2 days`. Require `OBS` for flux. Record missingness and avoid centered averages, future observations and backfilling. The lag approximates data availability. |
| Leakage control | A lagged residual is available only if its reference epoch is at or before the current origin. Exclude all B fields from predictors except the requested lead time. Fit imputers and other preprocessing on training rows only. |
| Split | Use common calendar cutoffs at 70% and 85% of the study interval. Keep a pair only when origin and reference lie in the same partition. Evaluate forward in time on the same satellites. |
| Comparators | Raw SGP4, SGP4 plus the training median signed residual, and two identical ML configurations with and without weather. Keep identical evaluation rows. |
| Model | Start with scikit-learn `HistGradientBoostingRegressor`, absolute-error loss, 100 iterations, 15 leaf nodes, learning rate 0.05, early stopping off and seed 42. Use validation to select the variant before opening the test results. |

Report the **median 3D position error** as the primary metric, plus 90th percentile, 3D RMSE, transverse MAE and number of pairs, overall and per satellite. Calculate relative improvement as `100 × (baseline median − hybrid median) / baseline median` when the denominator is positive. Show the error distribution so a better median cannot hide a worse tail.

Keep raw SGP4 as the recommended baseline if the selected model fails to lower validation median error or increases validation p90 by more than 5%. This is a project selection rule. Publish the held-out comparison regardless of the outcome. Interpret the weather comparison as an association. B* and solar indices alone do not measure density.

## 5. High-risk conjunction classification

**Prediction question** — With 48 hours still remaining before time of closest approach (TCA), will the final available risk assessment exceed or equal the challenge threshold?

1. **Make one example per event.** Group ESA training messages by `event_id`. Use the latest message with `time_to_tca >= 2` days as the input. Require a later final message with `0 <= time_to_tca < 1` day. Use the smallest nonnegative lead time for the label. Drop incomplete events and report exclusions.
2. **Define the target.** Set `high_risk = 1` if the final message's base-10 log `risk >= -6`. This corresponds to the [challenge threshold of 10⁻⁶](https://www.sciopen.com/article/10.1007/s42064-021-0101-5). The label records a risk assessment. Actual collision outcomes are unknown. Treat this solely as a benchmark threshold.
3. **Use only early information.** Start with the early `risk`, `time_to_tca`, `miss_distance` in metres, the norm of `relative_velocity_r/t/n` in m/s, `t_sigma_r`, `c_sigma_r` and the number of messages available by the cutoff. If time permits, add change in risk since the previous eligible message. Exclude ID, full sequence length and all late fields.
4. **Split by event.** Stratify the one-row-per-event table 70/15/15 with seed 42. Assert disjoint IDs and print positives per partition. This tests held-out events. Anonymized event IDs do not establish calendar order.
5. **Fit a small model.** Train a pipeline with median imputation, standard scaling and class-weighted logistic regression. Compare against ranking events by the latest eligible risk alone. Include the baseline alert rule `early risk >= -6`.
6. **Set the alert policy on validation only.** Select the classifier score threshold maximizing F2, which weights recall more than precision. Save it with the model. Evaluate once on the test events. Report average precision for both rankings, positive prevalence, precision, recall, F2, true positives, false alerts and misses. Report undefined metrics explicitly.

Example of the cutoff rule — for messages at 4.0, 2.3, 1.2 and 0.4 days before TCA, only the first two may supply predictors. The 0.4-day message supplies the label. Changing the 1.2-day message must leave both unchanged.

The [ESA data notes](https://live.kelvins.esa.int/collision-avoidance-challenge/data/) describe deliberate enrichment for high-risk events. Report model outputs as **ranking scores**. The study cannot establish an operational alert rate or a physical collision probability for a new catalog pair.

## 6. Current orbital congestion and debris screening

### One catalog snapshot

- Save a common UTC start time `T` with the downloads. Initialize each CSV record with `sgp4.omm.initialize`. Keep the newest element per NORAD ID at or before T, exclude records older than seven days and log any conflicting group assignments.
- Propagate to T. Keep finite, successful low Earth orbit states with approximate altitude `h_km = norm(r_km) − 6371.0` in `[200, 2000)` km. This spherical approximation is sufficient for the specified bins. Record the rejection count by reason.
- Sample without replacement up to **1,500 active satellites and 500 COSMOS 2251 fragments** using the fixed seed. Save the IDs and available totals by group. Use all eligible records if fewer are available. Preserve group membership throughout.
- Assign each sampled ID to one left-closed 50 km bin at T. Export lower and upper limits, active count, debris count, total and within-group percentages. Include empty bins. Plot stacked counts and name the three busiest nonempty bands. Label the chart with T, group names and sample sizes.

This is an instantaneous sample with intentionally chosen group sizes. Its debris fraction cannot be extrapolated to the entire orbital population. A crowded band alone does not establish elevated collision probability.

### Find close approaches between grid points

1. **Propagate** the same sample over `[T, T + 6 h]` every 20 seconds, including both endpoints. Use raw SGP4 for this current population because the historical corrector has not been validated on it. Process `SatrecArray` in time chunks and log gaps. Avoid storing a dense pair-by-time distance array.
2. **Generate candidates** at each step with a SciPy `cKDTree` of debris positions queried by active positions. Use a 10 km reporting threshold plus a motion buffer. With a working relative speed bound of 17 km/s and a nearest-sample time gap of 10 s, search within `10 + 17 × 10 = 180 km`. Verify the assumed speed bound against propagated speeds and widen the search if needed. This is a screening heuristic.
3. **Refine** each candidate over the adjacent ±20 seconds clipped to the forecast window. Minimize squared separation with `scipy.optimize.minimize_scalar(method="bounded")`, repropagating both objects at each trial time. Compare the minimum with the endpoints. Merge duplicate detections by pair and retain its smallest separation for the six hours.
4. **Export** active and debris IDs, TCA in UTC, miss distance in km, relative speed in km/s, both element ages and a flag for separation ≤10 km. Sort by separation. Display up to ten closest refined candidates and count flagged pairs separately.
5. **Verify** a small subset against a finer time grid. If zero pairs qualify, show that count, the sample size, window, data gaps and nearest available candidates. Keep the threshold fixed. Never present an empty screen as a safety guarantee.

## 7. Time limits and recovery decisions

| Trigger | Action within the day |
|---|---|
| Historical pairs are sparse by 09:45 | Expand to all overlapping archive years, then add NOAA 14 or another archived LEO object. If needed, widen to 12–36 hours and label the result by actual lead-time bands. Never train on repeated propagations of one TLE as if they were new observations. |
| Fewer than 300 usable pairs remain | Use a standardized ridge regression with training-only median imputation. Publish counts and flag the small sample. Require nonempty train, validation and test periods. |
| Weather join has poor coverage | Check the full-history file, UTC conversion and field names first. If still unavailable, run the orbit-only comparison and mark the weather analysis incomplete. |
| ESA download is blocked or corrupt | Try the [ESA challenge data page](https://live.kelvins.esa.int/collision-avoidance-challenge/data/) or a verified local copy. Continue the catalog work while recovering the archive. Without real labels, mark classification incomplete and show geometric screening separately. |
| A classification partition has too few positives | For scarce positives, use stratified out-of-fold predictions with threshold selection inside each training fold. If a valid split is impossible, report insufficient evidence and withhold performance claims. |
| First 10 minutes of simulated screening take over 30 seconds of wall time | Reduce to 500 active and 200 debris objects for screening only, then to a two-hour window if necessary. Preserve the time step, buffer and full congestion sample. Record actual coverage. |
| Behind at 16:30 | Drop extra plots, model tuning and optional features. Keep the baseline comparisons, tests, report and offline rerun. |

## 8. Deliverables and acceptance tests

The following is the target layout for the implementation. Commit source, configuration and small reports. Keep downloaded archives, the environment and bulky intermediate files out of version control.

```text
ROADMAP.md
README.md                 Setup, data attribution, commands, limitations
config.json               Frozen experiment settings
requirements.txt          Pinned environment
run.py                    Fetch, build and offline replay entry point
src/
  data.py                 Cache, parsing, checks and provenance
  forecast.py             SGP4, residuals, weather, regression
  risk.py                 ESA event features, classifier and threshold
  catalog.py              Snapshot, bands and approach refinement
  report.py               Metrics, figures and Markdown output
tests/                    Small offline fixtures and assertions
data/raw/                 Original downloads and manifest.json
outputs/
  run.json                Input checksums, UTC start, settings, runtime, counts
  models/                 Preprocessing, regressors, classifier, threshold
  forecasts.csv           Object, epochs, split, lead time and paired errors
  events.csv              Event, split, label, baseline and model score
  sample.csv              Selected IDs, groups, element epochs and altitude
  bands.csv               Occupancy by altitude and group
  approaches.csv          Closest refined candidates and flags
  metrics.json            Baselines, scores, exclusions and test counts
  figures/                Forecast errors, precision–recall and congestion
  REPORT.md               Findings, caveats and the closest-approach table
```

Implement this command interface and document it in the README. Store the frozen snapshot time, sample IDs, split assignments and seed in `outputs/run.json`. The offline run must reload those settings and recompute predictions from the raw cache.

```powershell
.\.venv\Scripts\python.exe run.py --fetch --config config.json --out outputs
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run.py --offline --replay outputs/run.json --out replay
```

### Completion checklist

- [ ] One published [SGP4 verification case](https://celestrak.org/software/tutorials/sgp4-verification.php) agrees with its reference position within 0.001 km. Invalid elements and propagation errors are counted.
- [ ] The orbital basis is orthonormal. A zero correction gives raw SGP4. A known signed correction moves the forecast in the expected direction.
- [ ] Every forecast pair passes the epoch and split checks. Changing future weather or future residuals leaves earlier predictors unchanged.
- [ ] The report compares SGP4 and the hybrid on identical test pairs and quantifies the effect of adding weather.
- [ ] No event ID crosses partitions. Altering a late CDM cannot change early predictors. The saved classifier threshold reproduces the reported alert counts.
- [ ] The altitude test places 249.99 km and 250.00 km in adjacent bins. Band totals equal the valid sample size.
- [ ] A synthetic relative trajectory `r(t) = [12 × (t − 10), 3, 0]` km over 0–20 seconds yields TCA within 0.1 s of 10 s and miss distance within 0.01 km of 3 km. Both coarse samples are outside 10 km. Use this fixture only to test screening.
- [ ] The offline run makes no network calls, reproduces IDs and counts exactly, and matches metrics within a documented floating-point tolerance. Open the report and check all figure links.

**Final demo, three minutes.** Start with the held-out median and tail errors. Show whether weather helped. Walk through one early ESA warning and its final label, then show the busiest altitude band and one refined approach or a zero-event result. End with the limits of the reference data and how to reproduce the run.

**Definition of done.** All five questions in section 1 have results from real inputs, the checklist passes and the cached run is repeatable. The project can finish with no ML improvement or no flagged approaches. Missing data or failed validation must be identified as incomplete work. A GRU, Transformer, direct density retrieval, live service and operational collision-probability system are outside this one-day build.
