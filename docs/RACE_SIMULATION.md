# Podium chances from a simulated race

**Under active development.** The [win model](WIN_PROBABILITY.md) gives every driver a score and a chance to win. The podium chances come from a race between those cars, in which two things can happen that the win formula leaves out:

- **Any car can retire.** The rate is the share of starters not classified in the last three training seasons, the same for everyone. Past retirements say almost nothing about who retires next: separate rates per driver and team sorted the cars barely better than a coin toss.
- **Team-mates share good and bad days.** Each team gets one random shift per race, for both cars.

The winning chances, the favourite and the predicted order are exactly those of the win model.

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

Every season is predicted from earlier seasons only, with the settings of the win model. Differences are the new podium minus the second model's own, with 95% intervals from resampling races. Negative is better.

| Log loss of the exact top three | 2014 to 2017, 79 races | 2018 to 2024, 149 races |
| --- | ---: | ---: |
| Before the weekend | −0.144 (−0.272 to −0.032) | −0.072 (−0.145 to 0.000) |
| Before qualifying | −0.181 (−0.377 to −0.032) | −0.113 (−0.203 to −0.029) |
| Before the race | −0.280 (−0.476 to −0.103) | −0.209 (−0.304 to −0.119) |

The gain for each driver's podium percentage is small. Before the race, the podium Brier score went from 0.0651 to 0.0637 over all 228 races, a change of −0.0013 (−0.0023 to −0.0004). Before the weekend it is not settled.

The [full report](evaluation/race_simulation.json) has every number.

## Limits

- These races were also used to design the model, so the numbers are optimistic. 2025 and 2026 were left out and have not been scored with the simulated race. The first clean test is the 2027 season.
- Winning chances taken from the simulated race were tried too. They were no better, so the win model keeps that job.
- Crashes that take out several cars, safety cars, weather and strategy are not modelled.

## Reproduce

```powershell
& $wacPython -m wearechecking race-benchmark
```
