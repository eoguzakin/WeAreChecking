# Win and podium probabilities

**Under active development.** For every driver in one Grand Prix, this model gives the chance of winning, the chance of a podium and a predicted finishing position. It is separate from the v0.1 ranking model ([model card](MODEL_CARD.md)) and from the heuristic weekend engine.

```powershell
& $wacPython -m wearechecking winner --year 2026 --round 23 --before race
```

The first run downloads the data (about 5 MB). Each run saves a new JSON and HTML report under `reports/winner/`. Add `--evaluate` to compare the saved report with the official result.

## Three cutoffs

| `--before` | What the model may use |
| --- | --- |
| `weekend` | Finishing positions, wins and qualifying pace of the driver and the team in earlier races |
| `qualifying` | The same, plus best practice laps from sessions that ran before Grand Prix qualifying |
| `race` | The same, plus every practice session, this weekend's qualifying laps and the official starting grid |

On sprint weekends the session start times decide which sessions count before qualifying. F1DB has those times from 2024. For earlier seasons the weekend format decides.

A driver without a lap in a session falls back to earlier pace, never to zero. A new driver starts from a neutral prior plus the team's history. A renamed team keeps its history, so Audi continues Sauber's.

## Data

[F1DB](https://github.com/f1db/f1db), licensed under CC BY 4.0, release 2026.23.0. The downloaded file is kept unchanged with its version, address, download time and SHA-256 checksum, and it stays out of Git.

F1DB lists the grid the race started from, after penalties and pit-lane starts. The v0.1 data had only the qualifying result. On the same 21 races, F1DB gives exactly the published qualifying-order baseline: position MAE 3.323810 for 2025 and 2.847870 for 2024.

## Model

Each driver gets one score, a weighted sum of the inputs. The chance of winning is the exponential of the score divided by the sum over the field, so each race adds up to 100%. The same rule picks second and third from the drivers who remain (a Plackett–Luce model). Podium chances are added up over every possible top three.

The weights are fitted by penalized maximum likelihood on all races since 2010. In-race refuelling ended after 2009, and earlier grids also reflect fuel loads. Each podium place then gets one sharpness factor, fitted on the training races, because the order of second and third is less predictable than the winner.

## Test protocol, written before 2026 was scored

This section was committed before the 2026 run, so the Git history shows the order.

- **Test season:** 2026, 23 races. Version 0.1 already used 2025. No 2026 result was read or scored while inputs and settings were chosen. The season is not secret: its results are public, and the dashboard replay in this repository already shows them.
- **Training:** 2010 to 2025. The weights stay fixed during 2026. Driver and team history updates after each race.
- **Settings:** learn from the first three places, with penalty 3 before the weekend, 10 before qualifying and 30 before the race. They had the lowest winner log loss among nine candidates on 2014 to 2025, where every season was predicted from earlier seasons only.
- **Main comparison:** mean winner log loss before the race, model minus a grid-only model. The grid-only model uses the grid slot and pole, fitted on the same training races.
- **Decision rule:** the model is better if the whole 95% interval of the difference is below zero, and worse if it is all above zero. Otherwise one season does not settle it. The interval comes from resampling races, 4,000 times, seed 42.
- **Secondary, no claims from these alone:** the two earlier cutoffs against models with the same cutoff, podium Brier score, position error against grid order and qualifying order, top pick, calibration, and sprint against standard weekends.
- **Expected precision:** on 2018 to 2025 the interval reached 0.13 to either side of the mean, over 173 races. With 23 races, expect about 0.37. The gain on those earlier seasons was 0.29, so an unsettled result is likely even if the model is useful.
- **Known risks:** 2026 brought [new car and engine rules](https://www.fia.com/news/f1s-new-era-everything-you-need-know-about-how-fia-making-formula-1-more-competitive-more), so team history from 2025 can mislead, above all in the first races. Cadillac has no history. The release has no first-practice laps for Las Vegas 2026, so FP2 and FP3 are used there.
- **After the run:** inputs, settings and baselines stay as they are. If a bug that affects the numbers turns up later, both results are reported.

## Results

Run once, on 24 December 2026, with the code and protocol of commit `9b1d13d`. The [full report](evaluation/win_probability_2026.json) has every number below and a list of all 2026 races.

**By the rule above, 2026 does not settle whether the model beats the starting grid.** Its winner log loss was lower on average, but the interval includes zero.

| Winner log loss before the race (lower is better) | Races | Model | Grid-only model | Difference (95% interval) |
| --- | ---: | ---: | ---: | ---: |
| 2018 to 2025, used while designing the model | 173 | 1.228 | 1.516 | −0.288 (−0.422 to −0.154) |
| **2026, first use** | 23 | 1.183 | 1.323 | −0.140 (−0.561 to +0.198) |

In plain terms, the driver who won in 2026 typically had a 31% chance from the model and 27% from the grid-only model (geometric means).

Three things weaken the 2026 result:

- **One race makes the difference.** At Monza, Kimi Antonelli won from 19th on the grid. The model gave him 3.1%, the grid-only model 0.1%. Without Monza the model is 0.02 worse. This check was made after the run.
- The model was better in 10 of the 23 races, against 122 of 173 in the earlier seasons.
- The driver on pole won 15 of the 23 races. The model's favourite won 12.

### Other comparisons for 2026

| | Model | Reference | Difference (95% interval) |
| --- | ---: | ---: | ---: |
| Position error before the race, against grid order | 3.285 | 3.530 | −0.245 (−0.625 to +0.067) |
| Position error before the race, against qualifying order | 3.285 | 3.356 | −0.071 (−0.320 to +0.142) |
| Podium Brier score before the race, against the grid-only model | 0.0669 | 0.0699 | −0.0030 (−0.0100 to +0.0035) |
| Winner log loss before qualifying, against form and practice only | 1.755 | 1.742 | +0.013 (−0.066 to +0.105) |
| Winner log loss before the weekend, against form only | 1.896 | 1.884 | +0.012 (−0.081 to +0.114) |

Every interval includes zero. Before qualifying and before the weekend, the model did not clearly beat the simple form models on 2018 to 2025 either.

### What the 2018 to 2025 races show

These races shaped the model, so treat the numbers as optimistic.

- Position error was 3.378, against 3.524 for grid order (difference −0.145, interval −0.248 to −0.049) and 3.480 for qualifying order (−0.101, −0.191 to −0.013).
- Adding inputs one group at a time, winner log loss fell from 1.538 with the grid slot to 1.489 with qualifying gaps, 1.234 with driver and team form, and 1.224 with practice. Only the step for driver and team form has an interval that excludes zero.
- Best practice laps added no measurable gain. Long-run pace from stints is not tested here.
- The probabilities were close to what happened: drivers given 20 to 40% won 35% of the time, and drivers given 60 to 80% won 66%.

## Limits

- 2026 is now used. The next unseen races are those of 2027.
- F1DB publishes a release after each race. Before a race that is still to come, only `--before weekend` works. There is no way yet to enter a grid by hand.
- F1DB does not record when a result was published. The model reads only tables that exist before the start, but as they are listed now, so later corrections can be included.
- For past races, the entry list before qualifying is taken from the starting grid, so late driver changes are known too early.
- Weather, tyres, fuel, upgrades, injuries, reliability and team orders are not modelled.
- The interval treats races as independent. Form carries over from race to race, so the real uncertainty is somewhat larger.

## Reproduce

```powershell
& $wacPython -m wearechecking win-benchmark
```

This uses F1DB release 2026.23.0 and downloads it if needed. It takes under a minute and saves `benchmark.json` and `predictions.csv` under `reports/win-benchmarks/`. A rerun gave exactly the published report. With `--development-only` it stops at 2025 and does not use 2026.
