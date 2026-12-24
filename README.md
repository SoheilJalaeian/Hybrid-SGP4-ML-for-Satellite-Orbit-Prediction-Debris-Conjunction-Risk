# Hybrid SGP4 and machine learning

[Read the results](outputs/REPORT.md) · [Inspect the source manifest](outputs/sources.json) · [Review the design](ROADMAP.md)

This CPU research prototype asks how closely an older orbit fit predicts a later one, how useful early conjunction messages are, and which sampled satellites and fragments pass close together in a six-hour simulation. The three experiments use different data. The event model never scores a catalog pair. All times are UTC.

## Run on Windows

The repository includes the source, tests, pinned dependencies, configuration and a frozen report with figures, metrics and source metadata. A fresh clone can display those results immediately. To build the local tables and models, use 64-bit Python 3.13 and PowerShell from the project directory.

The build below updates the tracked report and figures in `outputs/` using the latest available catalog. To keep the committed snapshot unchanged, work in a separate clone. Exact replay of the published snapshot requires the original local cache and run file.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --fetch --config config.json --out outputs
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run.py --offline --replay outputs/run.json --out replay
```

The first build downloads about 228 MB. Fetch reuses existing verified files. It stops on HTTP errors, unexpected checksums or untracked files. Preserve `data/raw/` with its manifest and `outputs/run.json` together for exact replay. An independent fresh download gets a different catalog and may get revised weather. To take a new snapshot, use a separate project copy with an empty cache, respecting [CelesTrak's usage policy](https://celestrak.org/usage-policy.php) and its two-hour GP and three-hour weather update intervals. Do not poll.

Offline replay verifies input SHA-256 hashes, uses the saved configuration, snapshot, event splits and sampled IDs, and checks every saved forecast assignment against the calendar cuts. It retrains from the original inputs, compares counts and identifiers exactly, and checks floating-point metrics with absolute and relative tolerance of 1e-9. The CLI also reports whether all six CSV hashes match. The integration tests compare all six tables, block socket connections and DNS during replay, and run only after the initial build. Run `--offline --config config.json --out replay-new` without `--replay` to experiment on the same cache. Use a separate output folder for each variant.

## Sources and checks

| Input | Identification and use |
|---|---|
| [CelesTrak historical archives](https://celestrak.org/NORAD/archives/) | [NOAA 15](https://celestrak.org/NORAD/archives/legacy/noaa-15.zip) 25338, [NOAA 16](https://celestrak.org/NORAD/archives/legacy/noaa-16.zip) 26536 and [Landsat 5](https://celestrak.org/NORAD/archives/legacy/landsat5.zip) 14780. Actual archived two-line elements. |
| [CelesTrak space weather](https://celestrak.org/SpaceData/SW-All.csv) | [Format and sources](https://celestrak.org/SpaceData/SpaceWx-format.php). The file contains both historical and predicted dates. Only historical dates two UTC days before the origin supply daily Ap and observed F10.7. |
| [ESA Collision Avoidance Challenge v1](https://doi.org/10.5281/zenodo.4463683) | Thomas Uriot, Dario Izzo, Jose Martinez-Heras, Francesca Letizia, Jan Siminski and Klaus Merz (2021), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The derived event tables filter and aggregate anonymized 2015–2019 messages, add splits and predictions, and use only the nested training CSV. The download must match Zenodo MD5 `d19dc8875229f2f6893253c38adddc87`. [Field dictionary](https://live.kelvins.esa.int/collision-avoidance-challenge/data/) and [benchmark paper, §4.1](https://arxiv.org/pdf/2008.03069). |
| [Active group](https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=csv) and [COSMOS 2251 debris](https://celestrak.org/NORAD/elements/gp.php?GROUP=cosmos-2251-debris&FORMAT=csv) | CelesTrak [GP CSV](https://celestrak.org/NORAD/documentation/gp-data-formats.php) preserves six-digit IDs. The snapshot is the later of the two local download completion times. Group names describe these lists, with no independent assessment of activity. |
| [Python SGP4](https://pypi.org/project/sgp4/) | WGS-72 defaults, TEME Cartesian positions in km, velocities in km/s and split Julian dates. The test uses satellite 00005 at epoch and +360 minutes from [Vallado et al., AIAA 2006-6753](https://celestrak.org/publications/AIAA/2006-6753/), files `SGP4-VER.TLE` and `tcppver.out`, with a 0.001 km tolerance. |

[Source metadata](outputs/sources.json) includes direct URLs, retrieval and server times, SHA-256 values, record counts and coverage. CelesTrak hashes identify the retrieved bytes and permit local integrity checks. They are calculated here. The independent publisher checksum is available for ESA. The original files remain unmodified. Downloaded archives, the virtual environment, fitted models, replay folders and large derived tables are excluded from Git.

## Audit the calculations

**Forecast.** Verify checksums and matching IDs, reject conflicting nonblank designators and retain the first valid pair of lines for each object and epoch. Duplicate counts and conflicts are in the manifest. The NOAA 15 file contains a mismatched designator outside the study window. Each epoch digit of 10⁻⁸ day is exactly 864 μs. Using the digits directly avoids microsecond truncation that can change tree splits. Select the same object's nearest epoch to +24 h in the 18–30 h window, preferring the earlier epoch in a tie. Both endpoints must fall in one calendar partition.

At the reference epoch, form R from the forecast position, N from the position cross velocity, and T = N × R, all normalized. The signed label is (reference − forecast) · T. Add predicted displacement times T, then take the Euclidean norm of the remaining difference. The training median offset is the bias baseline. RMSE is the square root of the mean squared 3D norm. Relative improvement is 100 × (raw median − corrected median) / raw median.

Orbit features use lead, initial inclination, eccentricity, mean motion, B*, spherical altitude and the most recent completed residual with a missing indicator. For simultaneous completions prefer the latest origin. Rolling history may use earlier completed test outcomes. The weather variant adds Ap and F10.7 with the OBS flag required for flux. Gradient boosting handles missing values natively. The lower validation median selects the ML variant. Retain raw SGP4 if median fails to improve or p90 increases by over 5%. The paired sensitivity analysis resamples consecutive seven-day blocks of test origins, including a partial last block. The result describes this sample and depends on model inputs, duplicate handling and time splits.

**ESA.** For each event use the last message available 48 hours before TCA and the final nonnegative lead below one day for labeling. File order breaks tied leads. Only early log risk, remaining days, miss distance (m), norm of the three relative velocity components (m/s), radial uncertainties and eligible message count enter the model. The final log₁₀ risk threshold is −6. The training pipeline applies median imputation, standardization and class-weighted logistic regression. The alert threshold maximizes 5TP / (5TP + 4FN + FP) on validation, preferring the lower cutoff on ties. The independent five-fold analysis uses a stratified 80/20 fit/tune split within each outer development fold. The official competition test files remain unused.

**Screen.** Exclude the parent spacecraft, retain the newest eligible elements up to seven days old, and reject conflicting groups. Use a seeded sample without replacement in [200, 2000) km. The spherical approximation subtracts 6,371 km. A debris tree queried every 20 s uses 10 + 17 × 10 = 180 km with widening if the group speed maxima require it. Each candidate gets a bounded minimization on ±20 s clipped to the window, including endpoint comparisons. Keep the closest result per pair and check the first five against a local 0.05 s grid. Element ages refer to TCA in the approach table and to the snapshot in the sample table. The [NASA CARA FAQ](https://www.nasa.gov/cara/frequently-asked-questions/) explains why geometric separation alone cannot provide collision probability. Research and education only.

## Output guide

- `outputs/REPORT.md` contains the findings, three plots, a worked ESA event and the closest ten pairs.
- `outputs/metrics.json` includes validation and test scores, counts, exclusions and grid checks. `outputs/run.json` records the settings, assignments, input and table hashes, Python version, seed, runtime and frozen UTC time.
- `forecasts.csv` includes raw and reference vectors, T, corrections and errors. `events.csv` and `oof.csv` contain the holdout and cross-validation results. `sample.csv`, `bands.csv` and `approaches.csv` cover the catalog.
- `outputs/models/` holds the two fitted regressors and a classifier bundle with its threshold and feature order. Only load trusted local joblib files.


## Three-minute walkthrough of the frozen run

1. **First minute.** Open the forecast figure in [the report](outputs/REPORT.md). The weather model reduced median disagreement by 15.6 m and p90 by 75.7 m across 1,004 held-out pairs. Adding weather reduced the median by 50.4 m compared with orbit ML alone. Point out NOAA 15's degradation and the weekly resampling range spanning zero.
2. **Second minute.** Follow event 168 from the last eligible message to its final assessment. The early rule alerted and the classifier missed it. Compare 38 versus 16 false alerts alongside 1 versus 7 misses. There were only ten positives.
3. **Last minute.** Find the 942 sampled objects in the 450–500 km band and the 1.824 km estimated encounter between IDs 100554 and 34128. Explain why neither figure measures collision probability, then show the replay command above.

## Verification record for the 2026-12-24 UTC snapshot

Python 3.13.9 ran all 17 tests. Satellite 00005 differed from the published positions by less than 0.000000007 km at both test instants. That checks numerical implementation only. It says nothing about satellite tracking accuracy. Recomputing the closest pair directly at the exported UTC time from its two source records gave 1.824155 km and 0.868560 km/s. A fresh offline replay reproduced the six CSV tables, metrics, figures, model files, source metadata and report byte for byte. Run metadata differs because it records execution time and replay status.
