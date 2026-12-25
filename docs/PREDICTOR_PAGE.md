# Predictor page

**Under active development.** A page with the [win model](WIN_PROBABILITY.md) inside it. Pick a race, change the starting grid and see how every driver's chance to win or reach the podium changes, and why.

```powershell
& $wacPython -m wearechecking app
```

The command uses the F1DB release and the lap times you downloaded last, and downloads them if there are none. It saves the page in a new folder under `reports/interface/` and opens it in your browser. The page works without a connection and sends nothing anywhere. It remembers the grids you set in that browser.

## On a race weekend

1. After the previous race, download the new data and build the page again. The version numbers are on the [F1DB release page](https://github.com/f1db/f1db/releases).

   ```powershell
   & $wacPython -m wearechecking f1db --version VERSION
   & $wacPython -m wearechecking racelaps --revision main
   & $wacPython -m wearechecking app
   ```

2. Before the first session, read the forecast as it is.
3. After a practice session, wait 30 minutes and run `app` again. It reads practice from [OpenF1](RACE_SIMULATION.md#during-a-race-weekend), and **After practice** replaces **Before the weekend** for that race. The best time is between the last practice and qualifying.
4. When the grid is known, copy it from any website, choose **Paste a grid** and set it. Surnames or codes such as VER are enough. Drivers who are not in the text go to the back. You can also drag the cars, or click a car and then a slot.
5. If a driver does not start, click the car and take it out.

## What it shows

- **Before the weekend:** the same chances as `winner --before weekend`.
- **After practice, next race only:** the same chances as `winner --before qualifying`. Once you set a grid, the page uses the grid and no longer practice.
- **With the starting grid, past races:** the same chances as `winner --before race`, with the real practice and qualifying times. If you change the grid, only the grid changes.
- **With the starting grid, next race:** chances from the version described below. The cars first stand in forecast order, which is an example and not a predicted grid.
- **Podium:** the chance from [a race with retirements and shared team days](RACE_SIMULATION.md). The page works it out again whenever you move a car.
- **Reasons:** ×2 means twice the chance of an average driver in that race, if nothing else were different. The inputs overlap, so read the bars together.

Past races are worked out afterwards, each with weights from earlier seasons only. They are not forecasts that were published at the time.

## The version for a grid set by hand

A grid set by hand comes without lap times. So this version uses the nine inputs from earlier races and the order of the grid, and nothing else from the weekend. Its penalty of 100 had the lowest winner log loss among 10, 30, 100 and 300 on 2014 to 2025.

173 races from 2018 to 2025, every season predicted from earlier seasons only:

| Before the race | Grid order only | Full model | Difference (95% interval) |
| --- | ---: | ---: | ---: |
| Winner log loss (lower is better) | 1.203 | 1.188 | +0.015 (−0.024 to 0.056) |
| Log loss of the exact top three, before the simulated race was added | 4.598 | 4.596 | +0.002 (−0.072 to 0.077) |
| Races won by the favourite | 94 | 95 | |

Both versions were designed on these seasons, so the numbers are optimistic. This version was not scored on 2026, which is no longer a clean test. The next one is the 2027 season.

## Limits

- The page is a snapshot. It does not update itself after a race.
- It does not save what you set as a forecast with a time. For a saved forecast before the weekend, use the `winner` command.
- It does not know the weather, tyres, upgrades, injuries or team orders, and it treats every circuit the same.
- The lap times are licensed for non-commercial use only, and so is a page built from them.
