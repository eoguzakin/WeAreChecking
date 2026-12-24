# Win and podium probabilities

**Under active development.** For every driver in one Grand Prix, this model gives the chance of winning, the chance of a podium and a predicted finishing position. It is separate from the v0.1 ranking model ([model card](MODEL_CARD.md)) and from the heuristic weekend engine.

```powershell
& $wacPython -m wearechecking winner --year 2026 --round 23 --before race
```

The first run downloads the data (about 15 MB). Each run saves a new JSON and HTML report under `reports/winner/`. Add `--evaluate` to compare the saved report with the official result.

This page describes the second model. The first one and its results are in [the first win model](WIN_PROBABILITY_1.md). The code keeps it to compare with.

## What the model uses

| Input | From | Weekend | Qualifying | Race |
| --- | --- | :---: | :---: | :---: |
| Qualifying pace in earlier races, driver and team | F1DB | yes | yes | yes |
| Race pace in earlier races, driver and team, over a short and a long memory | Race lap times | yes | yes | yes |
| Rating of the driver and the team | F1DB results | yes | yes | yes |
| Share of the points this season | F1DB results | yes | yes | yes |
| Practice this weekend: mean, best and latest session | F1DB | | yes | yes |
| Qualifying gap this weekend, and the same gap relative to how close the field is | F1DB | | | yes |
| Starting grid: slot, logarithm of the slot, pole | F1DB | | | yes |
| Sprint result compared with the grid slot | F1DB | | | yes |

The columns are the three cutoffs, `--before weekend`, `--before qualifying` and `--before race`. On sprint weekends the session start times decide which sessions count before qualifying. F1DB has those times from 2024. For earlier seasons the weekend format decides.

- **Race pace** compares every lap with the field on the same lap, so fuel load and track changes cancel out. Laps behind a safety car, pit stops and mistakes are left out. The driver's typical gap to the fastest driver, in percent, is the pace for that race.
- **Ratings** start at zero. After each race the driver's and the team's rating move toward the finishing order, and beating strong rivals counts for more. Every rating loses a fifth over the winter.
- A driver without a lap in a session falls back to earlier pace, never to zero. A new driver starts from a neutral prior plus the team's history. A renamed team keeps its history, so Audi continues Sauber's.

## Data

- [F1DB](https://github.com/f1db/f1db), CC BY 4.0, release 2026.23.0: grids, qualifying, practice, results, sprints and points.
- [RaceData by TracingInsights](https://github.com/TracingInsights/RaceData), version `e3dc87c`: the time of every race lap. Its licence is [CC BY-NC-SA 4.0](https://github.com/TracingInsights/RaceData/blob/main/LICENSE), so **commercial use is not allowed**.

Both downloads are kept unchanged with their version, address, download time and SHA-256 checksum, and stay out of Git. The code checks that both sources agree on the date of each race and that every driver is found in both.

F1DB lists the grid the race started from, after penalties and pit-lane starts. The v0.1 data had only the qualifying result.

## Model

Each driver gets one score, a weighted sum of the inputs. The chance of winning is the exponential of the score divided by the sum over the field, so each race adds up to 100%. The same rule picks second and third from the drivers who remain (a Plackett–Luce model). Podium chances are added up over every possible top three.

The weights are fitted by penalized maximum likelihood on all races since 2010. In-race refuelling ended after 2009, and earlier grids also reflect fuel loads. Many inputs overlap, so the penalty is stronger than in the first model. Each podium place then gets one sharpness factor, fitted on the training races, because the order of second and third is less predictable than the winner.

## What was tried

About 60 inputs and variants were tried on 2014 to 2025, one at a time and together. 2026 was dropped from the data before any of them was computed.

- Many overlapping inputs with a strong penalty did better than a few picked by hand. When the inputs were picked by an automatic rule on earlier seasons only, the winner log loss got worse by 0.019.
- **No measurable gain when added to the first model:** long-run practice pace corrected for tyre compound and age, best sectors, top speed, wet qualifying, pit stop times, car failures and crashes, laps led, first-lap gains, places gained, fastest laps, experience, practice mileage, the driver's record at the circuit, street circuits, and how much the grid has mattered at each circuit.
- Boosted trees on top of the model made the winner log loss worse by 0.04 to 0.09.

## Results on 2018 to 2025

173 races. Every season is predicted from earlier seasons only, and the penalty is chosen on earlier seasons only. The inputs were designed while looking at these races, so the numbers are optimistic. The first model runs with its published settings, which were chosen on the same races.

| Winner log loss (lower is better) | This model | First model | Reference | Minus first model (95% interval) | Minus reference (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Before the weekend | 1.458 | 1.499 | 1.568 | −0.041 (−0.090 to 0.009) | −0.110 (−0.191 to −0.028) |
| Before qualifying | 1.397 | 1.445 | 1.466 | −0.048 (−0.104 to 0.007) | −0.069 (−0.137 to −0.003) |
| Before the race | 1.178 | 1.224 | 1.516 | −0.046 (−0.094 to 0.000) | −0.338 (−0.495 to −0.182) |

The reference is the simplest useful model with the same cutoff: form only, form and practice, or grid slot and pole.

## Protocol for 2026, written before this model was scored on it

This section was committed before the run, so the Git history shows the order.

- **This is the second use of 2026.** The first model was tested on it, and its results were known while this model was designed: pole won 15 of the 23 races, the first model's favourite won 12, and one win from 19th at Monza decided the comparison with the grid. No input or setting was chosen on 2026 results. A clean test needs the races of 2027.
- **Training:** 2010 to 2025. The weights stay fixed during 2026. Driver and team history updates after each race.
- **Settings:** learn from the first three places, with penalty 30 before the weekend and 100 before qualifying and before the race. They had the lowest winner log loss among 10, 30, 100 and 300 on 2014 to 2025.
- **Main comparison:** mean winner log loss before the race, this model minus the first model.
- **Decision rule:** better if the whole 95% interval of the difference is below zero, worse if it is all above zero, otherwise one season does not settle it. The interval comes from resampling races, 4,000 times, seed 42.
- **Expected precision:** on 2018 to 2025 the gain was 0.046 and the interval reached 0.047 to either side, over 173 races. With 23 races, expect about 0.13. An unsettled result is likely even if the gain is real.
- **Secondary, no claims from these alone:** the comparison with the grid-only model, the two earlier cutoffs, the exact podium, podium Brier score, position error, top pick and calibration.
- **After the run:** inputs and settings stay as they are, whatever the result.

## Results for 2026

Not run yet.

## Limits

- The next unseen races are those of 2027.
- F1DB publishes a release after each race, and the lap times follow within hours. Before a race that is still to come, only `--before weekend` works. There is no way yet to enter a grid by hand.
- For the next race, download both sources again: `python -m wearechecking f1db --version VERSION` and `python -m wearechecking racelaps --revision main`. A report says so when lap times are missing for a recent race.
- Neither source records when a result was published. The model reads only tables that exist before the start, but as they are listed now, so later corrections can be included.
- For past races, the entry list before qualifying is taken from the starting grid, so late driver changes are known too early.
- Weather, tyres, fuel, upgrades, injuries, reliability and team orders are not modelled.
- The interval treats races as independent. Form carries over from race to race, so the real uncertainty is somewhat larger.

## Reproduce

```powershell
& $wacPython -m wearechecking win-benchmark
```

This uses the two versions above and downloads them if needed. It takes under a minute and saves `benchmark.json` and `predictions.csv` under `reports/win-benchmarks/`. With `--development-only` it stops at 2025 and does not use 2026.
