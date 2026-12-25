# WeAreChecking

**First draft · Under active development · v0.1.0**

F1 weekend forecasting with traceable data, sequential session updates and reproducible evaluation. This is a working research prototype. Its predictions are experimental. The first trained model has **not beaten qualifying order on held-out position error**, and the win probability model has **not yet been shown to beat the starting grid** on a season it had never seen.

## What works today

| Component | First-draft behavior |
| --- | --- |
| Data ingestion | FastF1 calendar, OpenF1 laps/participants/weather/stints, Jolpica classifications and paginated season history, F1DB releases with official starting grids, every race lap time since 2008 |
| Reproducibility | Immutable snapshots, raw responses, checksums, source URLs and observation timestamps |
| Weekend forecasts | Rankings for remaining FP, qualifying, sprint qualifying, sprint and Grand Prix sessions |
| Session updates | Rerun with a later cutoff; completed sessions update remaining predictions and produce a new saved report |
| Driver events | Reviewed, timestamped substitutions and withdrawals; injury annotations; session-specific disqualification filtering |
| Race model | Ridge and gradient boosting candidates using qualifying, driver, team and circuit history |
| Win probabilities | Win and podium chances for every driver, before the weekend, before qualifying or before the race |
| Predictor page | Pick a race, set the starting grid by hand and see the chances and the reasons change |
| Evaluation | Chronological training/validation/test seasons, baseline comparisons, exclusions and per-event results |
| Learning | Three completed, executable English notebooks |
| Output | CLI tables, CSV/JSON artifacts and a local HTML weekend report |

The weekend engine currently uses **fixed heuristic weights**. The trained race benchmark and the win probabilities are separate experimental paths. There is no live service, automated news crawler, weather forecast integration or session-specific trained model yet.

## Quick start — Windows / Python 3.13

From the repository root:

```powershell
python bootstrap.py
$wacPython = ".\.venv\Scripts\python.exe"
& $wacPython -m wearechecking doctor
& $wacPython -m wearechecking demo --year 2024 --round 1
```

The demo downloads the historical Bahrain weekend if necessary, saves a qualifying-order prediction, then evaluates it. It needs internet access on the first run. No API key or paid timing-data account is required for this historical workflow.

On macOS/Linux, create a Python 3.13 environment, install with `python -m pip install -e ".[dev]"`, and use `python -m wearechecking`. See [START_HERE.md](START_HERE.md) for kernel setup and commands.

## Predict the winner of a race

```powershell
& $wacPython -m wearechecking winner --year 2026 --round 23 --before race
```

This prints and saves win and podium chances for every driver. The first run downloads two data sets (about 15 MB). Use `--before qualifying` or `--before weekend` for an earlier cutoff, and `--evaluate` to compare with the official result.

To try things out, open the predictor page instead:

```powershell
& $wacPython -m wearechecking app
```

It opens in your browser. Pick a race since 2018 or the next one, drag the cars on the starting grid or paste a grid, and see how every chance changes and why. [How to use it on a race weekend](docs/PREDICTOR_PAGE.md).

The model uses qualifying pace, race pace, ratings and points from earlier races, plus this weekend's practice, qualifying and starting grid. About 60 inputs were tried and 17 are used before the race.

| Winner log loss before the race (lower is better) | Races | This model | First model | Grid-only model |
| --- | ---: | ---: | ---: | ---: |
| 2018 to 2025, used while designing both models | 173 | 1.188 | 1.224 | 1.516 |
| 2026, version tested under a protocol written beforehand | 23 | 1.336 | 1.183 | 1.323 |

The 2026 test did not confirm the gain. It exposed a faulty input, the sprint result, which is now removed. The current model scores 1.165 on 2026, but that is not a test, because the 2026 results led to the change. The next clean test is the 2027 season. [Method, protocol and all results](docs/WIN_PROBABILITY.md).

## Train and benchmark

```powershell
& $wacPython -m wearechecking history --start-year 2022 --end-year 2025
& $wacPython -m wearechecking benchmark
```

The protocol is fixed: train on 2022–2023, select on 2024, refit through 2024, and test on 2025. Previous completed test-season races may update historical form, while the model stays frozen.

### Initial held-out result

Across **21 eligible races / 420 driver rows** in 2025:

| Method | Position MAE ↓ | Spearman ↑ | Top-three overlap ↑ |
| --- | ---: | ---: | ---: |
| Qualifying-order baseline | 3.324 | 0.658 | 0.762 |
| Selected trained model: Ridge, alpha 100 | 3.338 | 0.665 | 0.762 |

The model's paired MAE difference is +0.014 positions, with a descriptive event-bootstrap 95% interval of −0.172 to +0.219. This does not establish an improvement. Seven events across the downloaded seasons were excluded for incomplete qualifying classifications or Q/R roster mismatches. [Full model card](docs/MODEL_CARD.md) · [Machine-readable result](docs/evaluation/benchmark_2025.json).

## Update a weekend

[Open the race dashboard guide](docs/DASHBOARD.md) to import saved forecasts, compare cutoffs and build the private dashboard.

After downloading history and running the demo:

```powershell
& $wacPython -m wearechecking forecast --year 2024 --round 1 --entries examples/2024_bahrain_entries.json --events examples/events.json --cutoff 2024-02-29T10:00:00Z
& $wacPython -m wearechecking forecast --year 2024 --round 1 --entries examples/2024_bahrain_entries.json --events examples/events.json --cutoff 2024-03-01T18:00:00Z
```

The first run forecasts all five scheduled sessions from historical form. The second has practice and qualifying evidence and forecasts only the Grand Prix. Each run saves a separate `forecast.html` and `forecast.json` under `reports/weekends/`.

The example roster is **reconstructed from later qualifying data**. Its availability date is an explicit replay assumption, not proof of a genuinely historical forecast. All current workflows are labelled reconstructed.

For a sprint weekend, download that weekend and supply its own entry file. The schedule determines session order; the engine does not assume every weekend follows the same format. See [event handling](docs/EVENTS.md).

## Project map

- [START_HERE.md](START_HERE.md): installation and the complete workflow.
- [notebooks/](notebooks/): data exploration, saved baseline, chronological modeling.
- [src/wearechecking/](src/wearechecking/): ingestion, contracts, features, models, session updates and CLI.
- [docs/WIN_PROBABILITY.md](docs/WIN_PROBABILITY.md): win probabilities, test protocol and results.
- [docs/RACE_SIMULATION.md](docs/RACE_SIMULATION.md): podium chances from a race with retirements and shared team days, the rule-change discount and practice pace.
- [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md): temporal and identity boundaries.
- [docs/DECISION_NOTE.md](docs/DECISION_NOTE.md): what the initial results justify.
- [docs/ROADMAP.md](docs/ROADMAP.md): next development milestones.
- [docs/STATUS.md](docs/STATUS.md): verified behavior and open limits.

## Validation

```powershell
& $wacPython -m pytest
& $wacPython scripts/validate_notebooks.py
```

Notebook execution requires the Bahrain snapshot and 2022–2025 history. CI runs offline regression tests and notebook structure checks. Data, environments, caches and trained model binaries are excluded from Git.

Sources: [OpenF1](https://openf1.org/docs) · [Jolpica](https://github.com/jolpica/jolpica-f1/blob/main/docs/README.md) · [FastF1](https://docs.fastf1.dev/) · [F1DB](https://github.com/f1db/f1db) (CC BY 4.0) · [RaceData by TracingInsights](https://github.com/TracingInsights/RaceData) (CC BY-NC-SA 4.0, no commercial use) · [TracingInsights-Archive](https://github.com/TracingInsights-Archive) (MIT and Apache 2.0) · [scikit-learn](https://scikit-learn.org/stable/).

This independent project is not affiliated with Formula 1, the FIA or any team. Source data remain subject to their providers' terms.
