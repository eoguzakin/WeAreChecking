# Race desk

Under active development. The weekend model produces experimental rankings without probabilities. The separate [win probabilities](WIN_PROBABILITY.md) have [their own page](PREDICTOR_PAGE.md). A qualifying classification does not establish the official starting grid.

## Refresh the dashboard

1. Follow [START_HERE](../START_HERE.md) to download the weekend and history. Review the correct roster, circuit ID and event log before running the Python model. The current entry loader supports only reconstructed rosters. Never carry the example roster into a future race.
2. Save one forecast per cutoff. For the 2024 Bahrain replay the following commands use a retrospective qualifying roster. Its assumed availability predates practice. A new download or different history snapshot can change the results.

```sh
python -m wearechecking forecast --year 2024 --round 1 --entries examples/2024_bahrain_entries.json --events examples/events.json --cutoff 2024-02-29T10:00:00Z
python -m wearechecking forecast --year 2024 --round 1 --entries examples/2024_bahrain_entries.json --events examples/events.json --cutoff 2024-03-01T14:00:00Z
python -m wearechecking forecast --year 2024 --round 1 --entries examples/2024_bahrain_entries.json --events examples/events.json --cutoff 2024-03-01T18:00:00Z
```

3. For a quick local update, choose **Import forecast** and select trusted `reports/weekends/<run>/forecast.json` files. The browser validates the schema and stores these files locally on this origin. It does not check companion checksums, upload files, or update other devices. Clearing site data removes local imports.
4. For a reproducible build, use Node 20+ from the project root. No npm dependencies are needed.

```sh
node --test tests/dashboard.test.mjs
node scripts/export_dashboard.mjs reports/weekends dist
python -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Open [the local dashboard](http://127.0.0.1:8000/). The two exporter arguments default to the paths above. Use a dedicated input directory containing only desired run folders with their original JSON and checksum files, and a dedicated output directory. An empty input folder builds a calendar without rankings. The exporter checks SHA-256 before projection and fails on incomplete, invalid or unlisted races. Review rejected runs before rebuilding. Deploy only the generated assets to your existing private host for cross-device updates. Keep exports, source downloads, local storage, secrets and hosting settings out of Git.

## What updates automatically

The browser picks the next start from [Formula 1's 2027 calendar](https://www.formula1.com/en/racing/2027), including the [Bahrain sprint weekend](https://www.formula1.com/en/racing/2027/bahrain). The snapshot also includes [Bahrain 2024](https://www.formula1.com/en/racing/2024/bahrain). Each schedule links to its source. To revise the calendar, check the official round pages, edit `dashboard/calendar.json` with UTC session starts in order, IANA time zones and matching Jolpica circuit IDs, update the check date and rebuild. Recheck identifiers for new venues. Schedule updates do not run the model.

No unattended job fetches revisions, runs Python, or publishes forecasts. That would require verified timely source access, reviewed roster and events, an execution environment and a tested private delivery path. The current GitHub Actions workflow runs checks only.

## Reading comparisons

The shared importer accepts schema 1 reconstructed reports with exactly one Grand Prix target (`R`). Circuit and UTC start must match. The latest eligible pre-race cutoff appears first on opening a race. Same-cutoff revisions are ordered by creation time. Change is earlier rank minus selected rank by permanent driver ID. Missing comparisons remain blank dashes.

Practice opens on the session with the most matched drivers. Gaps compare clean median seconds within one session, compound and tyre-age window, with starts within 15 minutes. Missing drivers receive no imputed pace. Fuel, traffic and run plans remain uncontrolled. See [race-winner development](RACE_WINNER_DEVELOPMENT.md) for limitations and [the data contract](DATA_CONTRACT.md) for source handling.

## Rebuild the 2026 archive with official comparisons

The [official calendar](https://www.formula1.com/en/racing/2026) and [race results](https://www.formula1.com/en/results/2026/races) list 23 Grands Prix. The April Sakhir and Jeddah events and testing are excluded. The October Bahrain Grand Prix took place at Sepang in Malaysia.

Use the installed project environment at the repository root. Start with the complete 2022–2025 Jolpica history, a 2024 Bahrain snapshot including the race classification and the three Bahrain reports above. Use the history folder name printed by the history command.

```sh
python -m scripts.collect_2026
python -m scripts.replay_2026 data/history/<history-folder>
python -m scripts.official_results
python -m scripts.project_results
node scripts/export_dashboard.mjs reports/weekends dist reports/official.json
node scripts/verify_replays.mjs dist/desk.json
```

The collector uses the project's throttled public client. Keep its checked responses under `data/replay-2026` and Formula 1 pages under `data/official` private. Rerunning reuses these records. A checksum mismatch stops processing. For a partial backfill, append e.g. `--round 2 9` to the replay command. Unchanged inputs and outputs reuse the saved report. A new source revision should use a separate archive directory or checkout. The final audit expects exactly this release's 78 snapshots, so use a dedicated reports folder without additional runs.

The same weekend engine receives only earlier race history and non-race session tables. The 22-person retrospective roster comes from OpenF1 qualifying participants, linked by number and abbreviation to Jolpica qualifying IDs. For drivers without a position, only an unambiguous season identity is accepted and no qualifying score is added. The snapshot records source observation times, checksums and conservative session end bounds. Inputs can contain later corrections. No manual penalties or official grid are assumed.

Standard weekends use cutoffs 30 minutes before FP1, 30 minutes before qualifying and one hour before the race. Sprint weekends add a cutoff 30 minutes before sprint qualifying, so the update before GP qualifying includes completed sprint evidence. The 17 standard and six sprint weekends produce 75 historical rankings. Practice evidence is absent for Australia FP1, China FP1, Azerbaijan FP3 and Las Vegas FP1 because the unchanged model found no comparable cohort. China's first practice update therefore retains historical form. Australia and Madrid have 19 and 20 qualifying positions respectively.

The optional third exporter argument supplies evaluation data independently of forecast generation. Formula 1's result table supplies the finish or status. Match each official driver to the event's Jolpica identity by unique code and surname, accounting for accents and name order. The dashboard then joins the fixed result by permanent ID at every cutoff. Only matched, officially numbered positions enter mean absolute error. A classified retirement retains its position and DNF. DNS, DSQ and unclassified rows have no assigned place. Unmatched entrants stay visible. The dashboard links to every official classification, including [Bahrain 2024](https://www.formula1.com/en/results/2024/races/1229/bahrain/race-result).
