# Data

Real data is versioned under `snapshots/` and excluded from Git.

- OpenF1: participants, laps, stints, and observed weather, saved as source JSON and normalized Parquet.
- Jolpica: qualifying/sprint/race classifications and permanent driver IDs.
- FastF1: the weekend calendar; the F1TV timing API is not used.

F1DB releases are saved under `f1db/`, one folder per download, with the unchanged archive and a manifest. They supply official starting grids, qualifying, practice and results for the win probabilities. Contains data from [F1DB](https://github.com/f1db/f1db), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Each snapshot records source URLs, UTC observation times, coverage, and SHA-256 hashes. A new fetch creates a new folder; existing snapshots remain unchanged. Interrupted downloads retain a `failed` status. HTTP and calendar caches live in `.cache/` at the project root. Cached data is also labelled as a historical reconstruction, not evidence of publication-time availability.
