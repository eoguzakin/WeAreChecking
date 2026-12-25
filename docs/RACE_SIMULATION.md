# The current model: simulated race, rule-change discount and practice pace

**Under active development.** The [win model](WIN_PROBABILITY.md) gives every driver a score and a chance to win. The podium chances come from a race between those cars, in which two things can happen that the win formula leaves out:

- **Any car can retire.** The rate is the share of starters not classified in the last three training seasons, the same for everyone. Past retirements say almost nothing about who retires next: separate rates per driver and team sorted the cars barely better than a coin toss.
- **Team-mates share good and bad days.** Each team gets one random shift per race, for both cars.

The winning chances, the favourite and the predicted order come from the win model, without the race.

## How it is worked out

A car's finishing time is random and shorter for a car with a higher score. Running such a race hundreds of thousands of times and counting would give the chances. `race.py` gets the same numbers exactly, by adding up over the clock and over the possible days of each team. So the same forecast never changes from run to run, and the page in the browser gives the same chances as Python. A test compares the result with 200,000 random races.

Three numbers describe the race:

| Number | Where it comes from |
| --- | --- |
| Retirement rate | Counted in the last three training seasons |
| How much the score matters | Fitted on the top three of the training races |
| Spread of a team's day, 0.6 | Fixed. It was preferred in almost every season of a first study. Larger values gave similar results |

A podium chance is never shown below the winning chance. The two come from different formulas, so this is enforced.

## Results

Every season is predicted from earlier seasons only, with the settings of the win model. Differences are the current model, with the discount and the practice pace described below, minus the second model, with 95% intervals from resampling races. Negative is better.

| Log loss of the exact top three | 2014 to 2017, 79 races | 2018 to 2024, 149 races |
| --- | ---: | ---: |
| Before the weekend | −0.179 (−0.308 to −0.062) | −0.072 (−0.146 to 0.002) |
| Before qualifying | −0.198 (−0.393 to −0.052) | −0.205 (−0.312 to −0.105) |
| Before the race | −0.280 (−0.476 to −0.103) | −0.209 (−0.304 to −0.119) |

The gain for each driver's podium percentage is small. Before the race, the podium Brier score went from 0.0651 to 0.0637 over all 228 races, a change of −0.0013 (−0.0023 to −0.0004). Before the weekend it is not settled.

The [full report](evaluation/race_simulation.json) has every number.

## After a rule change

A large rule change shuffles the cars, so last season's pace misleads the model in the first races. In the seasons 2014, 2017, 2022 and 2026, qualifying and race pace from the year before therefore counts half as much. This applies before the weekend and before qualifying. Once the grid is known it makes no difference, so that forecast does not use it.

First five races of 2014, 2017 and 2022, 15 races, with the discount minus without it:

| | Winner log loss | Exact top three |
| --- | ---: | ---: |
| Before the weekend | −0.082 (−0.145 to −0.017) | −0.169 (−0.272 to −0.053) |
| Before qualifying | −0.016 (−0.070 to 0.046) | −0.104 (−0.169 to −0.033) |

**2027 is not on the list.** Its [engine rules](https://www.grandprix.com/news/f1-agrees-gradual-engine-rule-changes-for-2027-and-2028.html) move power from electric to combustion: 420 kW instead of 400 from the engine, and at most 300 kW instead of 350 from the battery. They were ratified in June 2026 as a step [without drastic hardware or chassis changes](https://www.motorsport.com/f1/news/f1-revisits-wet-weather-boost-mode-as-fia-ratifies-rule-changes/10832642/). After two smaller changes, 2019 and 2021, the discount made the winner forecast a little worse in the first five races: +0.022 (−0.004 to 0.047) before the weekend and +0.020 (0.003 to 0.038) before qualifying. That is only 10 races, and which changes count as large is a judgement. To change it, edit `RULE_CHANGES` in `winner.py` before the first race of 2027.

## Practice pace on equal tyres

Before qualifying, the model used to know only each driver's best practice lap. It now also gets two numbers that are corrected for tyre type, session time and, on long runs, tyre age:

- **Long run:** runs of at least five steady laps in second practice, where teams rehearse the race.
- **One lap:** each driver's fastest laps in every practice session before qualifying.

Both enter as measured minus expected pace. What to expect comes from the other inputs, learned from earlier seasons. Few laps count less, and a missing number counts as zero.

Winner and podium, 128 races of 2019 to 2024, before qualifying:

| | With | Without | Difference (95% interval) |
| --- | ---: | ---: | ---: |
| Winner log loss | 1.325 | 1.368 | −0.043 (−0.075 to −0.010) |
| Exact top three | 5.040 | 5.149 | −0.108 (−0.167 to −0.054) |
| Places off per driver | 3.51 | 3.56 | −0.052 (−0.087 to −0.018) |
| **Favourite won** | **71 races** | **76 races** | |

The chances get better, but **the favourite wins less often**. The two versions name the same favourite in 116 of the 128 races. In the other 12, the old favourite won seven and the new one two. That is too few to rule out luck, or to dismiss it. These seasons were also used to find the two numbers, so expect a smaller gain on new races. To drop them, take `PRACTICE_SURPRISES` out of `FEATURES` in `winner.py`.

The lap archive has only four races of 2026, so for the other races of that season both numbers are zero.

### During a race weekend

F1DB publishes practice only after the race. Until then `winner --before qualifying` reads it from [OpenF1](https://openf1.org), free and without an account:

```powershell
& $wacPython -m wearechecking winner --year 2027 --round 1 --before qualifying
```

- **When:** each session counts from 30 minutes after its end. During a session, and 30 minutes before and after it, OpenF1 is open only to paying users. Run the command between the last practice and qualifying.
- **What:** lap times, tyres, official best laps and who drives. After third practice or sprint qualifying the entries are the drivers of that session, so a stand-in is included.
- **Saved:** the answers are kept unchanged under `data/openf1/` with their time and checksum.

Checked on nine weekends of 2024 and 2026: OpenF1 and F1DB gave the same practice gaps and the same entries. On the four of them that the lap archive covers, both sources of laps gave the same pace. For Abu Dhabi 2026, the F1DB release from before that race plus OpenF1 gave exactly the forecast that the complete data gives. These checks compare inputs, not results of races. OpenF1's data is licensed under CC BY-NC-SA 4.0, so no commercial use.

The lap files come from [TracingInsights-Archive](https://github.com/TracingInsights-Archive) (MIT to 2024, Apache 2.0 from 2025) and are too large to ship. `practice_pace.csv` in the package holds the finished numbers. To rebuild a season, with git installed:

```powershell
& $wacPython -m wearechecking practice-pace --year 2026
```

## Tried and left out: learning from six places

A training study found that learning from the first six finishers instead of three improved the exact top three. The simulated race already brings that gain. On all 228 races before the race, six places changed the exact top three by −0.030 (−0.050 to −0.010) without the simulation, and by −0.003 (−0.017 to 0.012) with it. The winner did not change clearly at any cutoff either, so the model still learns from three.

## Limits

- These races were also used to design the model, so the numbers are optimistic. 2025 and 2026 were left out and have not been scored with the simulated race. The first clean test is the 2027 season.
- Winning chances taken from the simulated race were tried too. They were no better, so the win model keeps that job.
- Crashes that take out several cars, safety cars, weather and strategy are not modelled.

## Reproduce

```powershell
& $wacPython -m wearechecking race-benchmark
```
