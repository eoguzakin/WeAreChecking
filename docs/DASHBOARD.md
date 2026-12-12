# Race desk

Under active development. The weekend model produces experimental rankings. It has no calibrated win probabilities. A qualifying classification does not establish the official starting grid.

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
