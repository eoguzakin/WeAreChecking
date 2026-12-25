# Win and podium probabilities

**Under active development.** For every driver in one Grand Prix, this model gives the chance of winning, the chance of a podium and a predicted finishing position. It is separate from the v0.1 ranking model ([model card](MODEL_CARD.md)) and from the heuristic weekend engine.

```powershell
& $wacPython -m wearechecking winner --year 2026 --round 23 --before race
```

The first run downloads the data (about 15 MB). Each run saves a new JSON and HTML report under `reports/winner/`. Add `--evaluate` to compare the saved report with the official result.

The podium chances have since moved to [a simulated race](RACE_SIMULATION.md). The winning chances are still the second model's, except that before the weekend and before qualifying it now [trusts last season's pace less after a rule change](RACE_SIMULATION.md#after-a-rule-change), and before qualifying it also uses [practice pace on equal tyres](RACE_SIMULATION.md#practice-pace-on-equal-tyres). All results on this page are the second model as it was published.

This page describes the second model. The first one and its results are in [the first win model](WIN_PROBABILITY_1.md). The code keeps it to compare with.

**In short:** on 2018 to 2025 the second model gives slightly better percentages than the first one, most clearly for the exact top three in order. Its favourite before the race does not win more often. The 2026 test did not confirm the gain for the winner before the race. That test exposed a faulty input, which is now removed, so the current version still needs a clean test. The next one is the 2027 season.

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

The columns are the three cutoffs, `--before weekend`, `--before qualifying` and `--before race`. On sprint weekends the session start times decide which sessions count before qualifying. F1DB has those times from 2024. For earlier seasons the weekend format decides.

- **Race pace** compares every lap with the field on the same lap, so fuel load and track changes cancel out. Laps behind a safety car, pit stops and mistakes are left out. The driver's typical gap to the fastest driver, in percent, is the pace for that race.
- **Ratings** start at zero. After each race the driver's and the team's rating move toward the finishing order, and beating strong rivals counts for more. Every rating loses a fifth over the winter.
- A driver without a lap in a session falls back to earlier pace, never to zero. A new driver starts from a neutral prior plus the team's history. A renamed team keeps its history, so Audi continues Sauber's.

## Data

- [F1DB](https://github.com/f1db/f1db), CC BY 4.0, release 2026.23.0: grids, qualifying, practice, results and points.
- [RaceData by TracingInsights](https://github.com/TracingInsights/RaceData), version `e3dc87c`: the time of every race lap. Its licence is [CC BY-NC-SA 4.0](https://github.com/TracingInsights/RaceData/blob/main/LICENSE), so **commercial use is not allowed**.

Both downloads are kept unchanged with their version, address, download time and SHA-256 checksum, and stay out of Git. The code checks that both sources agree on the date of each race and that every driver is found in both.

F1DB lists the grid the race started from, after penalties and pit-lane starts. The v0.1 data had only the qualifying result.

## Model

Each driver gets one score, a weighted sum of the inputs. The chance of winning is the exponential of the score divided by the sum over the field, so each race adds up to 100%. The same rule picks second and third from the drivers who remain (a Plackett–Luce model). In the second model, podium chances were added up over every possible top three. Forecasts now take them from [the simulated race](RACE_SIMULATION.md).

The weights are fitted by penalized maximum likelihood on all races since 2010. In-race refuelling ended after 2009, and earlier grids also reflect fuel loads. Many inputs overlap, so the penalty is stronger than in the first model. Each podium place then gets one sharpness factor, fitted on the training races, because the order of second and third is less predictable than the winner.

## What was tried

About 60 inputs and variants were tried on 2014 to 2025, one at a time and together. 2026 was dropped from the data before any of them was computed.

- Many overlapping inputs with a strong penalty did better than a few picked by hand. When the inputs were picked by an automatic rule on earlier seasons only, the winner log loss got worse by 0.019.
- **No measurable gain when added to the first model:** long-run practice pace corrected for tyre compound and age, best sectors, top speed, wet qualifying, pit stop times, car failures and crashes, laps led, first-lap gains, places gained, fastest laps, experience, practice mileage, the driver's record at the circuit, street circuits, and how much the grid has mattered at each circuit.
- **No clear gain when added to the second model either:** 23 left-out inputs, one at a time, on the 252 races of 2014 to 2025. No 95% interval was below zero, for the winner or for the exact top three.
- The model's own inputs overlap. Leaving out one group cost little, except for the starting grid (winner log loss 0.075 worse) and, for the exact top three, race pace (0.046 worse).
- Boosted trees on top of the model made the winner log loss worse by 0.04 to 0.09.

## Results on 2018 to 2025

173 races. Every season is predicted from earlier seasons only, and the penalty is chosen on earlier seasons only. The inputs were designed while looking at these races, so the numbers are optimistic. The first model runs with its published settings, which were chosen on the same races.

| Winner log loss (lower is better) | This model | First model | Reference | Minus first model (95% interval) | Minus reference (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Before the weekend | 1.458 | 1.499 | 1.568 | −0.041 (−0.090 to 0.009) | −0.110 (−0.191 to −0.028) |
| Before qualifying | 1.397 | 1.445 | 1.466 | −0.048 (−0.104 to 0.007) | −0.069 (−0.137 to −0.003) |
| Before the race | 1.188 | 1.224 | 1.516 | −0.036 (−0.073 to 0.000) | −0.329 (−0.470 to −0.188) |

The reference is the simplest useful model with the same cutoff: form only, form and practice, or grid slot and pole.

For the winner, every interval against the first model reaches zero. For the exact top three in order, all three are below zero:

| Log loss of the exact top three | This model | First model | Minus first model (95% interval) |
| --- | ---: | ---: | ---: |
| Before the weekend | 5.263 | 5.405 | −0.142 (−0.229 to −0.052) |
| Before qualifying | 5.182 | 5.286 | −0.104 (−0.188 to −0.019) |
| Before the race | 4.596 | 4.686 | −0.090 (−0.150 to −0.029) |

Two other measures before the race did not clearly change. The favourite won 95 of the 173 races with both models, and the driver on pole won 90. The podium Brier score changed by −0.0006 (−0.0017 to 0.0005).

What each group of inputs adds before the race, in this order:

| Added | Winner log loss | Change (95% interval) |
| --- | ---: | ---: |
| Starting grid | 1.522 | |
| Qualifying gaps | 1.451 | −0.071 (−0.134 to −0.017) |
| Qualifying pace in earlier races | 1.322 | −0.129 (−0.195 to −0.068) |
| Race pace in earlier races | 1.247 | −0.075 (−0.118 to −0.029) |
| Ratings and points | 1.193 | −0.053 (−0.083 to −0.023) |
| Practice | 1.188 | −0.006 (−0.037 to 0.026) |

The probabilities match what happened: drivers with a 20 to 40% chance won 32% of the time (142 cases), and drivers with 60 to 80% won 69% of the time (54 cases).

## Protocol for 2026, written before this model was scored on it

This section was committed before the run, so the Git history shows the order. The tested version had one more input than the model above: the sprint result compared with the grid slot.

- **This is the second use of 2026.** The first model was tested on it, and its results were known while this model was designed: pole won 15 of the 23 races, the first model's favourite won 12, and one win from 19th at Monza decided the comparison with the grid. No input or setting was chosen on 2026 results. A clean test needs the races of 2027.
- **Training:** 2010 to 2025. The weights stay fixed during 2026. Driver and team history updates after each race.
- **Settings:** learn from the first three places, with penalty 30 before the weekend and 100 before qualifying and before the race. They had the lowest winner log loss among 10, 30, 100 and 300 on 2014 to 2025.
- **Main comparison:** mean winner log loss before the race, this model minus the first model.
- **Decision rule:** better if the whole 95% interval of the difference is below zero, worse if it is all above zero, otherwise one season does not settle it. The interval comes from resampling races, 4,000 times, seed 42.
- **Expected precision:** on 2018 to 2025 the gain was 0.046 and the interval reached 0.047 to either side, over 173 races. With 23 races, expect about 0.13. An unsettled result is likely even if the gain is real.
- **Secondary, no claims from these alone:** the comparison with the grid-only model, the two earlier cutoffs, the exact podium, podium Brier score, position error, top pick and calibration.
- **After the run:** inputs and settings stay as they are, whatever the result.

## Results for 2026

Run once, on 24 December 2026, with the code and protocol of commit `d8e2b52`. The [full report](evaluation/win_probability_2_tested_2026.json) has every number and a list of all 23 races.

**By the rule above, 2026 does not settle whether the second model beats the first. Before the race it leaned worse.**

| Winner log loss (lower is better) | Tested version | First model | Reference | Minus first model (95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Before the weekend | 1.830 | 1.896 | 1.884 | −0.066 (−0.176 to 0.055) |
| Before qualifying | 1.669 | 1.755 | 1.742 | −0.086 (−0.226 to 0.038) |
| **Before the race, main comparison** | 1.336 | 1.183 | 1.323 | **+0.153 (−0.025 to 0.365)** |

- **Exact top three in order:** better than the first model before the weekend, −0.306 (−0.461 to −0.146), and before qualifying, −0.288 (−0.461 to −0.124). Not settled before the race, −0.103 (−0.271 to 0.099).
- **Position error before the race:** 3.205 against 3.285 for the first model, −0.079 (−0.146 to 0.004).
- **Favourite before the race:** it won 13 of the 23 races. The first model's favourite won 12, and the driver on pole won 15.

## Changed after the test: the sprint result is out

The protocol said the inputs would stay as they are. One was removed all the same, because it was a design mistake that could have been found without 2026.

- In the tested version, a driver on pole with a poor sprint lost much of their chance. Three such drivers won in 2026: Antonelli in round 2 (9% from the tested version, 35% from the first model), Antonelli in round 4 (13% against 51%) and Norris in round 12 (19% against 41%).
- The input differed from zero in only 5% of the rows, from 24 sprint weekends. For a driver on pole who finished fourth or lower in the sprint, the model had learned from two races.
- Even so, it moved scores more than any other input. On 2018 to 2025 it gained 0.010, with an interval from −0.045 to 0.025, so there was never good evidence for it.

Nothing else changed. Before the weekend and before qualifying, the current model is the tested one. Before the race it now scores 1.165 on 2026, against 1.183 for the first model: −0.018 (−0.120 to 0.084). **That number is not a test**, because the 2026 results led to the change. The [report for the current model](evaluation/win_probability_2.json) marks it that way.

## Limits

- 2026 has been used twice and influenced one decision. The next unseen races are those of 2027.
- F1DB publishes a release after each race, and the lap times follow within hours. Before a race that is still to come, only `--before weekend` works in the `winner` command. On the [predictor page](PREDICTOR_PAGE.md) you can set the grid by hand.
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
