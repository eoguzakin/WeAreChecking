# Development roadmap

**Ongoing development.** This roadmap distinguishes implemented software from demonstrated predictive value.

## v0.1 — implemented

- Historical weekend and multi-season ingestion with raw-source provenance.
- Completed reference functions and three executable walkthrough notebooks.
- Saved baseline predictions and separate evaluation.
- Chronological trained race benchmark with honest baseline comparison.
- Experimental remaining-session forecasts for standard and sprint calendars.
- Timestamped reviewed entry changes, replacement-driver cold starts and session observation matching.
- Versioned CLI/JSON/CSV/HTML output and regression tests.
- Repository documentation, reproducible dependencies and CI configuration.

## Win probabilities — implemented, December 2026

- F1DB releases with official starting grids, penalties and pit-lane starts, kept with version and checksum.
- Win and podium probabilities before the weekend, before qualifying and before the race, in one command.
- Season-by-season backtest, and one 2026 test under a protocol committed beforehand.

- A second model with race pace from lap times, ratings, points and more practice inputs, compared with the first one on the same races.
- A [predictor page](PREDICTOR_PAGE.md) with a starting grid you can change by hand.

The 2026 tests did not settle whether either model beats the starting grid. See [method and results](WIN_PROBABILITY.md).

## Current planning cycle

See the [race-winner development notes](RACE_WINNER_DEVELOPMENT.md) for the next build: source inventory, clean-stint pace, forecast cutoffs and evaluation. Start with the Bahrain replay and keep sparse data where it is available. For the win probabilities, the next step is a forecast saved before each 2027 race, with the grid entered by hand. Stint-based practice pace was tried as an input and added no measurable gain.

## Next — improve the information boundary

- Verified, session-specific entry lists with actual publication/observation timestamps.
- DNS/DSQ and corrected classifications without complete-case exclusions in the ranking model. F1DB now supplies grid penalties and pit-lane starts.
- Provider schema-change tests, source reconciliation and broader historical coverage.
- Append-only event corrections/supersession and explicit source confidence.

## Next — improve forecasting evidence

- Trained FP, qualifying, sprint and Grand Prix models with separate target definitions.
- Tyre compound, stint age, fuel/run-plan uncertainty and robust pace estimates.
- Circuit geometry, elevation, surface, overtaking difficulty and historical degradation.
- Historical forecast weather vintages and forecast revisions.
- Retirement risk and session-aware backtests for the weekend engine.
- New temporal holdout and regime-shift checks; 2025 and 2026 are already inspected.

## Later — operational updates

- Automated official/team news ingestion with timestamps, deduplication and human review.
- Schedule-driven ingestion and prediction refresh jobs.
- Genuine live data/entry availability, outage handling and monitoring.
- Interactive dashboard and prediction-version comparisons.
- Reproducible model releases and deployment.

A working component is not evidence that it improves accuracy. Changes should include a concrete hypothesis, temporal evaluation and an updated decision note.
