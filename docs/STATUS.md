# Project status

**First draft complete. Under active development.**
First draft verified: 5 November 2026. Win probabilities verified: 24 December 2026. Predictor page verified: 25 December 2026.

## Delivered

- All required first-draft functions implemented; no learner TODO blocks.
- Real 2024 Bahrain ingestion, saved baseline and evaluation.
- Real 2022–2025 history ingestion and chronological race-model benchmark.
- Remaining-session forecasting with immutable JSON/HTML versions.
- Reviewed substitutions, withdrawals, injury annotations and scoped disqualification handling.
- English documentation, three completed notebooks and offline regression tests.

The initial trained model does not beat the qualifying-order baseline on held-out position MAE. See MODEL_CARD.md for the exact result and exclusions.

## Win probabilities — 24 December 2026

- F1DB download with version, checksum and attribution; official starting grids from 2008 on.
- Win and podium probabilities at three cutoffs in one command, with saved JSON and HTML reports.
- Podium chances from [a simulated race](RACE_SIMULATION.md) with retirements and shared team days.
- Before qualifying, [practice pace on equal tyres](RACE_SIMULATION.md#practice-pace-on-equal-tyres). During a race weekend it comes from OpenF1.
- Backtest on 2018 to 2025 and one test on 2026. The test did not settle whether the model beats the starting grid. See [method and results](WIN_PROBABILITY.md).
- The F1DB data gives exactly the published qualifying-order baselines for 2024 and 2025 on the same races.
- 82 Python tests and 6 dashboard tests passed. The new tests failed as they should for ten mistakes planted on purpose, such as training on the predicted season.
- Notebooks passed the structure check only. They were not executed, because OpenF1 and Jolpica were not reachable from the machine used. They do not use the new code.
- Not run on Windows yet.

## Second win model — 24 December 2026

- Race lap times since 2008 from [RaceData](https://github.com/TracingInsights/RaceData), with version, checksum and attribution. Non-commercial licence.
- New inputs: race pace in earlier races, driver and team ratings, points this season, and best and latest practice. About 60 inputs were tried on 2025 and earlier.
- 2018 to 2025: slightly better percentages than the first model at every cutoff, most clearly for the exact top three in order. The favourite won 95 of the 173 races with both models.
- 2026, second use, under a protocol committed beforehand: not settled, and leaning worse for the winner before the race. The sprint-result input was at fault and is removed. See [method and results](WIN_PROBABILITY.md).
- 97 Python tests passed. The first model's published 2026 scores are reproduced exactly by the new code.
- Notebooks passed the structure check only, for the same reason as above. Not run on Windows yet.

## Predictor page — 25 December 2026

- One command builds a page with the win model inside it: every race since 2018 and the next one, a starting grid you can change by hand, and the reasons behind each chance. See [the predictor page](PREDICTOR_PAGE.md).
- For the next race a new version of the model uses the grid order without lap times. On 2018 to 2025 it did almost as well as the full model. 2026 was not used to judge it.
- The page and the Python model give the same chances: 7,924 driver forecasts compared, largest difference 0.004 percentage points.
- 103 Python tests and 6 dashboard tests passed. The new tests failed as they should for seven mistakes planted on purpose.
- Checked in Chromium on Linux, in light and dark, at desktop and phone width, with mouse, keyboard and touch. Not run on Windows yet.

## Verification of the first draft

- 37 local regression tests passed.
- All three notebooks executed and their HTML exports were visually checked.
- Real Bahrain pre-weekend and post-qualifying replays completed.
- Real Austria sprint-qualifying and post-sprint updates completed.
- A reconstructed 2025 Australian GP prediction was saved using the trained model.
- Dependency consistency check passed.

## Open limits

- All workflows are reconstructed historical demonstrations; no live service.
- Multi-session weights are heuristic and not backtested.
- News ingestion is manual; no automatic crawler or unattended refresh.
- Circuit geometry, tyre degradation, forecast weather and retirement risk remain planned.
- F1DB publishes after each race. For a race still to come, the `winner` command works only before the weekend, and the grid has to be entered by hand on the predictor page.
- Driver/event behavior has synthetic regression coverage; it is not evidence of performance on rare real-world incidents.
- CI configuration is included. Local checks are reported separately from remote CI.

See ROADMAP.md for the next milestones.

## Publication review — 5 November 2026

The initial v0.1 history through 6f54445 was checked for embedded credentials, personal email addresses and absolute user paths: three commits and 91 reachable file versions, with no matches. Raw downloads, environments and trained models remain excluded from Git. Commit email metadata uses GitHub noreply addresses.

A dependency audit found MessagePack advisories [GHSA-6v7p-g79w-8964](https://github.com/advisories/GHSA-6v7p-g79w-8964) and [GHSA-j586-36cw-2gc2](https://github.com/advisories/GHSA-j586-36cw-2gc2). The lock now uses signalrcore 1.0.4 and msgpack 1.2.4, with minimum safe versions in pyproject.toml. The repeated pip-audit check covered all 90 locked packages, with zero known vulnerabilities and zero skipped packages. All 37 tests and all three notebooks passed after the update.

This is a dated publication-readiness check. Locally loaded joblib models still need to come from a trusted source, as documented in START_HERE.md.
