"""Command-line entry points for the complete first-draft workflow."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys
import uuid
import webbrowser

import pandas as pd
import requests

from .contracts import DataContractError
from .paths import prepare_dirs
from .data import fetch_weekend, latest_snapshot, get_weekend
from .f1db import DEFAULT_VERSION
from .racelaps import DEFAULT_REVISION


def _weekend_options(entry):
    entry.add_argument("--year", type=int, default=2024)
    entry.add_argument("--round", type=int, default=1, dest="round_number")


def _parser():
    parser = argparse.ArgumentParser(description="WeAreChecking — F1 forecasts under active development")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    for command in ("fetch", "inspect", "schedule", "predict", "evaluate", "demo", "forecast"):
        entry = sub.add_parser(command)
        _weekend_options(entry)
        if command == "fetch":
            entry.add_argument("--session", action="append", dest="sessions",
                               choices=["FP1", "FP2", "FP3", "Q", "SQ", "S", "R"])
        if command in ("predict", "demo", "forecast"):
            entry.add_argument("--cutoff", required=command == "forecast",
                               help="Timezone-aware ISO timestamp; forecast sessions must not have started.")
        if command == "evaluate":
            entry.add_argument("folder", type=Path)
        if command == "forecast":
            entry.add_argument("--entries", type=Path, required=True)
            entry.add_argument("--events", type=Path)
            entry.add_argument("--history", type=Path)
    entry = sub.add_parser("history")
    entry.add_argument("--start-year", type=int, default=2022)
    entry.add_argument("--end-year", type=int, default=2025)
    entry = sub.add_parser("benchmark")
    entry.add_argument("--history", type=Path)
    entry.add_argument("--train-end", type=int, default=2023)
    entry.add_argument("--valid-year", type=int, default=2024)
    entry.add_argument("--test-year", type=int, default=2025)
    entry = sub.add_parser("race")
    _weekend_options(entry)
    entry.set_defaults(year=2025)
    entry.add_argument("--model", type=Path, required=True,
                       help="Folder from a local benchmark run. Never load untrusted joblib files.")
    entry.add_argument("--history", type=Path)
    entry = sub.add_parser("f1db", help="Download one F1DB release (official grids and results since 1950).")
    entry.add_argument("--version", default=DEFAULT_VERSION)
    entry = sub.add_parser("racelaps", help="Download race lap times (non-commercial licence).")
    entry.add_argument("--revision", default=DEFAULT_REVISION,
                       help='Commit of the RaceData repository, or "main" for the newest races.')
    entry = sub.add_parser("practice-pace", help="Rebuild the saved practice pace of one or more seasons. Needs git.")
    entry.add_argument("--year", type=int, action="append", required=True, dest="years")
    entry.add_argument("--archive", type=Path, help="F1DB folder. Default: the latest downloaded one.")
    entry = sub.add_parser("winner", help="Win and podium probabilities for one Grand Prix.")
    _weekend_options(entry)
    entry.set_defaults(year=2026)
    entry.add_argument("--before", choices=["weekend", "qualifying", "race"], default="race",
                       help="Use only what was known before this point of the weekend.")
    entry.add_argument("--archive", type=Path, help="F1DB folder. Default: the latest downloaded one.")
    entry.add_argument("--laps", type=Path, help="Lap time folder. Default: the latest downloaded one.")
    entry.add_argument("--evaluate", action="store_true", help="Compare the saved forecast with the official result.")
    entry = sub.add_parser("app", help="Win chances as a page where you can change the starting grid.")
    entry.add_argument("--archive", type=Path, help="F1DB folder. Default: the latest downloaded one.")
    entry.add_argument("--laps", type=Path, help="Lap time folder. Default: the latest downloaded one.")
    entry.add_argument("--no-open", action="store_true", help="Save the page without opening it in the browser.")
    entry = sub.add_parser("win-benchmark", help="Test win probabilities on seasons the model has not seen.")
    entry.add_argument("--archive", type=Path, help=f"F1DB folder. Default: release {DEFAULT_VERSION}.")
    entry.add_argument("--laps", type=Path, help=f"Lap time folder. Default: version {DEFAULT_REVISION[:7]}.")
    entry.add_argument("--test-year", type=int, default=2026)
    entry.add_argument("--development-only", action="store_true", help="Do not read the test season.")
    entry = sub.add_parser("race-benchmark", help="Compare the current model with the second one on 2014 to 2024.")
    entry.add_argument("--archive", type=Path, help=f"F1DB folder. Default: release {DEFAULT_VERSION}.")
    entry.add_argument("--laps", type=Path, help=f"Lap time folder. Default: version {DEFAULT_REVISION[:7]}.")
    return parser


def _downloaded(folder, find, fetch, name, version, root):
    """The given folder, else a saved download, else a new one."""
    try:
        return folder or find(root, version)
    except FileNotFoundError:
        print(f"Downloading {name}", flush=True)
        return fetch(root=root)


def _with_live_practice(data, event, root):
    """This weekend's practice from OpenF1, while F1DB does not have it yet."""
    from .openf1 import add_practice, fetch_practice
    print("Downloading this weekend's practice from OpenF1", flush=True)
    return add_practice(data, fetch_practice(event, root))


def _win_probability(args, root):
    from .f1db import fetch_archive, latest_archive
    from .racelaps import fetch_race_laps, latest_race_laps, load_data
    if args.command == "f1db":
        print(fetch_archive(args.version, root))
        return
    if args.command == "racelaps":
        print(fetch_race_laps(args.revision, root))
        return
    if args.command == "practice-pace":
        from .f1db import load_archive
        from .practicelaps import SAVED, update_practice_pace
        archive = _downloaded(args.archive, latest_archive, fetch_archive, f"F1DB {DEFAULT_VERSION}", None, root)
        table = update_practice_pace(load_archive(archive), args.years, root)
        for year in args.years:
            print(f"{year}: {table.event_id[table.event_id.str.startswith(str(year))].nunique()} races")
        print(f"Updated {SAVED}")
        return
    # The published test belongs to fixed versions. Predictions use whatever was downloaded last.
    pinned = args.command in ("win-benchmark", "race-benchmark")
    archive = _downloaded(args.archive, latest_archive, fetch_archive, f"F1DB {DEFAULT_VERSION}",
                          DEFAULT_VERSION if pinned else None, root)
    laps = _downloaded(args.laps, latest_race_laps, fetch_race_laps, "race lap times",
                       DEFAULT_REVISION if pinned else None, root)
    if args.command == "win-benchmark":
        from .backtest import win_benchmark
        folder, report = win_benchmark(archive, laps, args.test_year, args.development_only, root)
        label = "test" if report["protocol"]["clean_test"] else "seen before"
        for before, stage in report["stages"].items():
            for split in ("development", "test"):
                if split in stage:
                    part = stage[split]
                    low, high = part["model_minus"]["first_model"]["log_loss"]["bootstrap_95_interval"]
                    print(f'before {before:10} {split if split != "test" else label:11} '
                          f'{part["model"]["races"]:3} races  winner log loss '
                          f'{part["model"]["log_loss"]:.3f}, first model {part["first_model"]["log_loss"]:.3f}, '
                          f'baseline {part["baseline"]["log_loss"]:.3f}. '
                          f'Model minus first model, 95% interval {low:+.3f} to {high:+.3f}')
        print(f"Saved benchmark: {folder}")
        return
    if args.command == "race-benchmark":
        from .backtest import race_benchmark
        folder, report = race_benchmark(archive, laps, root)
        for before, periods in report["stages"].items():
            for period, part in periods.items():
                new, old, gap = part["model"], part["second_model"], part["model_minus"]["second_model"]
                for name, metric in (("exact top three", "podium_order_log_loss"), ("winner", "log_loss")):
                    low, high = gap[metric]["bootstrap_95_interval"]
                    print(f"before {before:10} {period:32} {new['races']:3} races  {name:15} {new[metric]:.3f}, "
                          f"second model {old[metric]:.3f}. 95% interval {low:+.3f} to {high:+.3f}")
        print(f"Saved benchmark: {folder}")
        return
    data = load_data(archive, laps)
    if args.command == "app":
        from .interface import next_event, page_data, save_page
        event = next_event(data)
        # Practice starts at most three days before a race.
        if event is not None and pd.Timestamp(event.date) - pd.Timestamp.now() < pd.Timedelta(days=3):
            try:
                data = _with_live_practice(data, event, root)
            except (DataContractError, requests.RequestException) as exc:
                print(f"No practice on the page: {exc}")
        print("Building the page", flush=True)
        content = page_data(data)
        page, last = save_page(content, root), content["races"][-1]
        print(f'Next race: {last["name"]} {last["season"]}.' if last["upcoming"] else
              "This F1DB release holds no race after its last result, so the page shows past races only.")
        print(f"Saved page: {page}")
        if not args.no_open:
            webbrowser.open(page.as_uri())
        return
    from .winner import evaluate_forecast, forecast_race, percent, save_forecast
    if args.before == "qualifying":
        events = data["events"]
        event = events.loc[events.season.eq(args.year) & events["round"].eq(args.round_number)]
        if len(event) and not data["practice"].event_id.eq(event.event_id.iloc[0]).any():
            data = _with_live_practice(data, event.iloc[0], root)
    report = forecast_race(data, args.year, args.round_number, args.before)
    folder = save_forecast(report, root)
    table = pd.DataFrame(report["ranking"])
    table["win"], table["podium"] = table.win_probability.map(percent), table.podium_probability.map(percent)
    print(f'{report["event_name"]}, {report["race_date"]}. {report["mode"].capitalize()}, '
          f'using what was known before the {args.before}.')
    print(table[["predicted_position", "driver", "team", "win", "podium"]]
          .rename(columns={"predicted_position": "#"}).to_string(index=False))
    print(f"Saved JSON and HTML: {folder}")
    if args.evaluate:
        print(json.dumps(evaluate_forecast(folder, data), indent=2, ensure_ascii=False))


def _run(args, root):
    if args.command == "doctor":
        print(f"Python: {sys.version.split()[0]}")
        print(f"Interpreter: {sys.executable}")
        for name in ("wearechecking", "fastf1", "pandas", "scikit-learn", "pyarrow", "ipykernel"):
            print(f"{name}: {version(name)}")
        print("Environment ready. Status: under active development.")
        return
    if args.command in ("f1db", "racelaps", "practice-pace", "winner", "app", "win-benchmark", "race-benchmark"):
        _win_probability(args, root)
        return
    if args.command in ("history", "benchmark", "forecast", "race"):
        from .history import fetch_history, latest_history, load_history
        if args.command == "history":
            print(fetch_history(args.start_year, args.end_year, root))
            return
        history_folder = args.history or latest_history(root)
        if args.command == "benchmark":
            from .modeling import benchmark
            folder, report = benchmark(history_folder, args.train_end, args.valid_year, args.test_year, root)
            print(json.dumps(report, indent=2))
            print(f"Saved benchmark and model: {folder}")
            return
        results, qualifying, provenance = load_history(history_folder)
        if args.command == "race":
            from .modeling import predict_race
            q = qualifying.loc[(qualifying.season == args.year) & (qualifying["round"] == args.round_number)]
            if q.empty:
                raise DataContractError("No qualifying entries found for this event.")
            prediction, features, metadata = predict_race(args.model, results, q)
            folder = root / "reports/races" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8])
            folder.mkdir(parents=True)
            prediction = prediction.merge(q[["driver_id", "driver", "team"]], on="driver_id", validate="one_to_one")
            prediction.to_csv(folder / "prediction.csv", index=False)
            features.to_csv(folder / "inputs.csv", index=False)
            metadata.update(mode="reconstructed", event_id=str(q.iloc[0].event_id),
                            source_observed_at=provenance["observed_at"],
                            prediction_sha256=sha256((folder / "prediction.csv").read_bytes()).hexdigest(),
                            inputs_sha256=sha256((folder / "inputs.csv").read_bytes()).hexdigest(),
                            created_at=datetime.now(timezone.utc).isoformat())
            (folder / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
            print(prediction[["predicted_position", "driver", "team"]].to_string(index=False))
            print(f"Saved reconstructed race prediction: {folder}")
            return
    if args.command == "schedule":
        event, schedule = get_weekend(args.year, args.round_number, root)
        print(event["EventName"], "/", event["EventFormat"])
        print(schedule.to_string(index=False))
        return
    if args.command == "fetch":
        snapshot = fetch_weekend(args.year, args.round_number, args.sessions, root)
    else:
        try:
            snapshot = latest_snapshot(args.year, args.round_number, root)
        except FileNotFoundError:
            if args.command != "demo":
                raise
            snapshot = fetch_weekend(args.year, args.round_number, root=root)
    if args.command in ("fetch", "inspect"):
        print(json.dumps({"path": str(snapshot.path), "event": snapshot.manifest["event_name"],
                          "sessions": snapshot.manifest["sessions"],
                          "status": snapshot.manifest["status"]}, indent=2))
    elif args.command == "forecast":
        from .weekend import load_entry_file, forecast_weekend, save_weekend
        entries, entry_meta = load_entry_file(args.entries, args.cutoff)
        if entry_meta.get("year") != args.year or entry_meta.get("round") != args.round_number:
            raise DataContractError("The entry file belongs to a different weekend.")
        events = json.loads(args.events.read_text(encoding="utf-8")) if args.events else []
        report = forecast_weekend(snapshot, results, entries, entry_meta["circuit_id"], args.cutoff, events)
        report["entry_provenance"] = entry_meta.get("provenance")
        report["entry_file_sha256"] = sha256(args.entries.read_bytes()).hexdigest()
        report["events_file_sha256"] = sha256(args.events.read_bytes()).hexdigest() if args.events else None
        report["history_manifest_sha256"] = sha256((history_folder / "manifest.json").read_bytes()).hexdigest()
        folder = save_weekend(report, root)
        for item in report["forecasts"]:
            print(f'{item["session"]}: evidence {item["observations_used"]}')
            print(pd.DataFrame(item["ranking"])[["predicted_position", "driver", "team"]].head(5).to_string(index=False))
        print(f"Saved JSON and HTML forecasts: {folder}")
    else:
        from .evaluation import evaluate_saved, save_prediction
        if args.command == "evaluate":
            folder = args.folder
        else:
            from .features import qualifying_inputs
            from .student import qualifying_baseline
            schedule = snapshot.schedule()
            cutoff = args.cutoff or (pd.Timestamp(schedule.loc[schedule.session_code.eq("R"), "start_utc"].iloc[0]) - pd.Timedelta(hours=1))
            inputs = qualifying_inputs(snapshot, cutoff, mode="reconstructed")
            prediction = qualifying_baseline(inputs.frame)
            folder = save_prediction(prediction, inputs, root)
            print(prediction.merge(inputs.frame[["driver_id", "driver"]], on="driver_id").to_string(index=False))
            print(f"Saved qualifying baseline: {folder}")
        if args.command in ("evaluate", "demo"):
            comparison, metrics = evaluate_saved(folder, snapshot)
            comparison.to_csv(folder / "evaluation.csv", index=False)
            (folder / "evaluation.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
            print(json.dumps(metrics, indent=2))


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        _run(args, prepare_dirs())
    except (DataContractError, FileNotFoundError) as exc:
        parser.error(str(exc))
