# Near-day orbit forecasts and debris screening

**Orbit + weather changed median 3D disagreement from 0.4742 to 0.4587 km** on 1,004 later pairs. Relative improvement was 3.2807%. The 90th percentile moved from 1.5661 to 1.4904 km. Median error increased for NOAA-15.

## 1 · Does a transverse correction help?

Each row compares an older TLE propagated to the later TLE's epoch with that later fit at its own epoch. The reference is a proxy. Absolute accuracy would require independent precision ephemerides. Element epochs do not establish publication times.

| Test sample | Method | Pairs | Median km | P90 km | 3D RMSE km | Transverse MAE km |
|---|---|---:|---:|---:|---:|---:|
| Pooled | SGP4 | 1004 | 0.4742 | 1.5661 | 1.5929 | 0.8072 |
| Pooled | Training bias | 1004 | 0.4676 | 1.5541 | 1.5932 | 0.8074 |
| Pooled | Orbit ML | 1004 | 0.5091 | 1.5655 | 1.5405 | 0.8081 |
| Pooled | Orbit + weather | 1004 | 0.4587 | 1.4904 | 1.5457 | 0.7774 |
| Landsat 5 | SGP4 | 451 | 0.7042 | 2.9948 | 2.2465 | 1.2305 |
| Landsat 5 | Training bias | 451 | 0.6936 | 3.0201 | 2.2472 | 1.2302 |
| Landsat 5 | Orbit ML | 451 | 0.7292 | 2.5561 | 2.1759 | 1.2269 |
| Landsat 5 | Orbit + weather | 451 | 0.6636 | 2.5794 | 2.1877 | 1.1913 |
| NOAA-15 | SGP4 | 310 | 0.2435 | 0.7735 | 0.6407 | 0.3568 |
| NOAA-15 | Training bias | 310 | 0.2461 | 0.7728 | 0.6405 | 0.3580 |
| NOAA-15 | Orbit ML | 310 | 0.3489 | 0.7674 | 0.6639 | 0.4269 |
| NOAA-15 | Orbit + weather | 310 | 0.3193 | 0.7140 | 0.6534 | 0.3945 |
| NOAA-16 | SGP4 | 243 | 0.5158 | 1.1640 | 0.7699 | 0.5962 |
| NOAA-16 | Training bias | 243 | 0.5322 | 1.1878 | 0.7692 | 0.5959 |
| NOAA-16 | Orbit ML | 243 | 0.4570 | 1.0605 | 0.6751 | 0.5173 |
| NOAA-16 | Orbit + weather | 243 | 0.4129 | 1.0567 | 0.6668 | 0.4977 |

The selected correction improved 533 individual pairs. Resampling 24 blocks of up to 7 UTC days with replacement 2,000 times gave a central 95% range of **-40.9 to 56.0 m** for raw minus corrected median. The range includes zero, so this sample does not show a consistent advantage. This check keeps satellites and methods together within blocks. It cannot establish performance on other satellites or remove dependence between blocks.

![Cumulative distribution of test errors](figures/forecast.png)

**Weather.** Adding lagged observed F10.7 and Ap changed the test median by -50.4 m versus orbit features alone. Negative values mean lower disagreement. The weather comparison measures association. Neither B* nor these indices directly measure density. Missing flux and Ap counts were 6 and 0 across all pairs.

**Selection.** Validation median/p90 in km were SGP4 0.3949/2.0091, Training bias 0.3936/2.0168, Orbit ML 0.3939/1.9211, Orbit + weather 0.3732/1.7866. Orbit + weather had the lower ML median. The project rule requires a lower median than SGP4 and at most a 5% increase in p90. It selected Orbit + weather for this benchmark. The training median signed offset was +0.02528 km.

From 2001-01-01 to 2004-01-01 (exclusive), 6,475 pairs had a median lead of 24.72 h (range 18.13–29.67). Both epochs had to fall in the same time partition. Local outputs include paired vectors and errors in `forecasts.csv` and model settings and splits in `run.json`.

**Check one pair.** For Landsat 5 at 2001-01-01 03:46:15.369312+00:00, the later epoch is 2001-01-02 04:29:30.819264+00:00 (24.720958 h later). Propagating both fits to that later instant gives 0.340383 km of 3D disagreement and a signed transverse target of -0.340127 km. This is an example from the training data.

## 2 · Can the 48-hour warning predict the final assessment?

The early risk rule caught **9 of 10** high assessments with 38 false alerts. Logistic regression caught **3** with 16 false alerts.

The [ESA training archive](https://doi.org/10.5281/zenodo.4463683) supplied 162,634 messages across 13,154 events. Sequential exclusions were 1,212 without an early message, 3,655 without a qualifying final message among the remainder and 0 missing risk values. Stratified event split sizes were train 5,800 (47 positives), validation 1,243 (10 positives), test 1,244 (10 positives). Test prevalence was 0.804%.

Predictors use messages available at least 48 hours before closest approach. The label uses the last pre-approach message, including time zero, within the final 24 hours. A positive means a final log₁₀ risk of at least -6 under the [challenge definition, §4.1](https://arxiv.org/pdf/2008.03069). The logistic threshold maximized validation F2. AP denotes average precision.

| Test rule | Cutoff | AP | Alerts | Hits | False alerts | Misses | True negatives | Precision | Recall | F2 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Early risk | -6.0000 | 0.1835 | 47 | 9 | 38 | 1 | 1196 | 0.1915 | 0.9000 | 0.5172 |
| Logistic | 0.9136 | 0.1315 | 19 | 3 | 16 | 7 | 1218 | 0.1579 | 0.3000 | 0.2542 |

**Example.** Event 168 had 15 eligible messages. Its last early log₁₀ risk was -4.937 at 2.193 days. The classifier scored 0.8928 and did not alert. The final assessment was -5.020 at 0.168 days, a positive label.

With only 10 test positives, one event moves recall by 10 percentage points. In a separate 5-fold check over all eligible events, the early rule caught 48 of 67 positives and logistic regression caught 35. Each fold chose its threshold inside its development data. The local build saves fold scores in `oof.csv` and event data in `events.csv`.

![Precision and recall for the two rankings](figures/risk.png)

[ESA enriched the sample](https://live.kelvins.esa.int/collision-avoidance-challenge/data/). Scores rank assessments. The data cannot establish actual collisions, operational alert rates or chronological generalization.

## 3 · Which altitude bands are busiest?

At **2026-12-24T02:47:28.052236+00:00** (UTC), the sample included 1,500 of 16,182 eligible active objects and 500 of 569 eligible COSMOS 2251 fragments. Percentages use each sampled group as denominator. Bands include their lower edge and exclude their upper edge.

| Altitude km | Total | Active | Fragments |
|---|---:|---:|---:|
| 450–500 | 942 | 937 (62.47%) | 5 (1.00%) |
| 350–400 | 122 | 121 (8.07%) | 1 (0.20%) |
| 600–650 | 119 | 64 (4.27%) | 55 (11.00%) |

![Instantaneous counts by group](figures/bands.png)

Altitude uses geocentric distance minus 6371 km. The chosen group sizes limit inference to this sample. Occupancy alone cannot quantify risk. The local build saves the sample in `sample.csv` and all bands in `bands.csv`.

## 4 · Which pairs pass within 10 km?

**37 distinct pairs** met the geometric threshold over 6 hours. Raw SGP4 covered 1,081 instants at 20 s spacing. There were 0 missing states and 0 failed refinements. The sum of group maximum speeds was 15.683 km/s. A search radius of 180 km produced 18,587 windows for 8,638 distinct refined pairs. For the closest 5, a local 0.05 s grid differed by at most 5.06 m and 0.021 s.

| Active ID | Fragment ID | Closest approach UTC | Miss km | Relative km/s | Element ages at approach, h | Flag |
|---:|---:|---|---:|---:|---:|---|
| 100554 | 34128 | 2026-12-24 08:35:42.465 | 1.824 | 0.869 | 30.36 / 30.36 | yes |
| 62648 | 34451 | 2026-12-24 03:04:05.973 | 2.271 | 7.121 | 7.32 / 24.62 | yes |
| 43113 | 34797 | 2026-12-24 08:42:46.747 | 2.672 | 14.891 | 25.98 / 30.90 | yes |
| 38038 | 34761 | 2026-12-24 06:32:53.581 | 2.885 | 5.227 | 9.85 / 28.62 | yes |
| 67949 | 34449 | 2026-12-24 08:16:27.033 | 3.549 | 4.563 | 25.25 / 22.14 | yes |
| 43113 | 33793 | 2026-12-24 04:21:25.791 | 4.100 | 12.616 | 21.62 / 8.75 | yes |
| 68600 | 33836 | 2026-12-24 08:12:46.022 | 4.395 | 13.428 | 27.54 / 29.24 | yes |
| 63854 | 34451 | 2026-12-24 06:00:31.400 | 4.916 | 12.483 | 20.25 / 27.56 | yes |
| 51894 | 34451 | 2026-12-24 06:26:39.424 | 5.269 | 8.719 | 21.47 / 27.99 | yes |
| 55053 | 34128 | 2026-12-24 07:24:22.319 | 6.276 | 15.188 | 21.75 / 29.17 | yes |

The local build saves all refined candidates in `approaches.csv`. Times and distances are numerical estimates from these frozen elements. The speed buffer is a heuristic. The screen cannot guarantee safety. [Collision probability requires uncertainty and object size information](https://www.nasa.gov/cara/frequently-asked-questions/). No ESA score or historical ML correction was applied here.

[Input URLs, hashes and coverage](sources.json) · [Full metrics and exclusions](metrics.json) · [Reproduction guide](../README.md)
