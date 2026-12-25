"""Long-run and one-lap pace in practice, corrected for tyres and track, from lap files by TracingInsights.

The lap files are large, so the package holds only the finished numbers, in practice_pace.csv.
Rebuild them with: python -m wearechecking practice-pace --year YEAR
"""
from io import StringIO
from pathlib import Path
import json
import subprocess

import numpy as np
import pandas as pd

from .contracts import DataContractError, require_columns
from .paths import prepare_dirs

SAVED = Path(__file__).with_name("practice_pace.csv")
ARCHIVE = "https://github.com/TracingInsights-Archive"
ATTRIBUTION = ("Practice pace is worked out from lap files by TracingInsights-Archive "
               f"({ARCHIVE}), MIT licence to 2024 and Apache 2.0 from 2025.")
FIRST_SEASON = 2018  # The first season with tyres on every lap.
COLUMNS = ["event_id", "driver_id", "long_run", "long_run_laps", "one_lap", "one_lap_laps"]
RAIN_TYRES = ["INTERMEDIATE", "WET"]
MIN_DRIVERS = 6


def load_practice_pace(path=SAVED):
    pace = pd.read_csv(path)
    require_columns(pace, COLUMNS, "practice pace")
    return pace


def fetch_practice_laps(season, root=None):
    """Download only the practice lap files of one season. Telemetry stays behind. Needs git."""
    folder = prepare_dirs(root) / "data/practicelaps" / str(season)

    def git(*command):
        return subprocess.run(["git", *command], check=True, capture_output=True, text=True).stdout.strip()
    try:
        if not (folder / ".git").exists():
            git("clone", "--depth", "1", "--filter=blob:none", "--no-checkout", f"{ARCHIVE}/{season}", str(folder))
            git("-C", str(folder), "sparse-checkout", "set", "--no-cone", "/*/Practice */*/laptimes.json")
        else:
            git("-C", str(folder), "fetch", "--depth", "1", "origin", "HEAD")
            git("-C", str(folder), "update-ref", "HEAD", "FETCH_HEAD")
        git("-C", str(folder), "reset", "--hard")
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise DataContractError(f"Could not download the {season} practice laps: "
                                f"{getattr(exc, 'stderr', None) or exc}") from exc
    return folder


def read_laps(folder):
    """Every practice lap of one season: <Grand Prix>/Practice <n>/<driver code>/laptimes.json."""
    fields = {"time": "time", "stint": "stint", "tyre_age": "life", "ended": "sesT", "pit_out": "pout",
              "pit_in": "pin", "tyre": "compound", "status": "status", "day": "lSD"}
    parts = []
    for file in sorted(Path(folder).glob("*/Practice */*/laptimes.json")):
        raw = json.loads(file.read_text(encoding="utf-8"))
        laps = raw.get("time") or []
        # A field with another length cannot be matched to the laps.
        table = pd.DataFrame({name: values if len(values := raw.get(key) or []) == len(laps) else [None] * len(laps)
                              for name, key in fields.items()}, dtype=object)
        parts.append(table.assign(gp=file.parts[-4], session=int(file.parts[-3][-1]), code=file.parts[-2]))
    if not parts:
        raise DataContractError(f"No practice laps in {folder}.")
    laps = pd.concat(parts, ignore_index=True)
    for name in ("time", "stint", "tyre_age", "ended", "pit_out", "pit_in"):
        laps[name] = pd.to_numeric(laps[name], errors="coerce")
    laps["tyre"], laps["status"] = laps.tyre.astype(str), laps.status.astype(str)
    laps["day"] = pd.to_datetime(laps.day.astype(str).str[:10], errors="coerce")
    return laps


def practice_pace(laps, data, season):
    """One row per driver and race, from sessions held before qualifying only."""
    events = data["events"].loc[data["events"].season == season].copy()
    events["race_day"] = pd.to_datetime(events.date)
    drivers = data["results"][["event_id", "driver_id"]].assign(code=lambda t: t.driver_id.map(data["codes"]))
    rows = []
    for _, weekend in laps.groupby("gp"):
        days_left = (events.race_day - weekend.day.median()).dt.days
        event = events.loc[days_left.between(0, 4)]
        if len(event) != 1:
            continue  # Pre-season tests, and weekends whose laps have no date.
        event = event.iloc[0]
        early = [n for n in (1, 2, 3) if event[f"FP{n}_before_qualifying"]]
        known = weekend.loc[weekend.session.isin(early)].merge(drivers.loc[drivers.event_id == event.event_id], on="code")
        rows.append(weekend_pace(known, event.event_id))
    if not rows:
        raise DataContractError(f"No {season} practice laps match a race in this F1DB release.")
    return pd.concat(rows, ignore_index=True).sort_values(["event_id", "driver_id"], ignore_index=True)


def weekend_pace(laps, event_id):
    """Both numbers for every driver of one weekend."""
    # The second session is where teams rehearse the race.
    pace = pd.concat([long_run_pace(laps.loc[laps.session == 2]), one_lap_pace(laps)], axis=1)
    return pace.rename_axis("driver_id").reset_index().assign(event_id=event_id)[COLUMNS]


def _dry_laps(laps):
    """Timed laps on dry tyres that neither start nor end in the pits."""
    return laps.loc[laps.time.notna() & laps.pit_in.isna() & laps.pit_out.isna() & ~laps.tyre.isin(RAIN_TYRES)]


def long_run_pace(laps, shortest=5):
    """Percent off the average driver over runs of steady laps, on equal tyres and track."""
    laps = _dry_laps(laps)
    laps = laps.loc[laps.stint.notna() & ~laps.status.str.contains("[4567]")]  # Safety cars and red flags.
    if laps.empty:
        return _effects(laps, "long_run")
    fastest = laps.groupby("session").time.transform("min")
    laps = laps.loc[laps.time < 1.10 * fastest].assign(fastest=fastest)
    run = ["session", "driver_id", "stint"]
    typical = laps.groupby(run).time.transform("median")
    laps = laps.loc[(laps.time / typical - 1).abs() < 0.025].assign(typical=typical)
    length = laps.groupby(run).time.transform("size")
    laps = laps.loc[(length >= shortest) & (laps.typical > 1.015 * laps.fastest)]
    age = laps.tyre_age.fillna(laps.tyre_age.median()).fillna(5) / 10
    return _effects(laps, "long_run", age)


def one_lap_pace(laps):
    """The same for each driver's fastest laps, over every session."""
    laps = _dry_laps(laps)
    laps = laps.loc[laps.time < 1.015 * laps.groupby(["session", "driver_id"]).time.transform("min")]
    laps = laps.loc[laps.time < 1.06 * laps.groupby("session").time.transform("min")]
    return _effects(laps, "one_lap")


def _effects(laps, name, *extra):
    """Driver effects on log lap time, next to effects of session, tyre, tyre age and session time.

    Weights shrink for laps far from the fit, so traffic and mistakes count less.
    """
    if laps.driver_id.nunique() < MIN_DRIVERS:
        return pd.DataFrame({name: [], f"{name}_laps": []}, index=pd.Index([], name="driver_id"), dtype=float)
    drivers = pd.get_dummies(laps.driver_id).astype(float)
    context = [pd.get_dummies(laps.session), pd.get_dummies(laps.tyre), *extra]
    context += [((laps.ended - laps.ended.mean()) / 3600).where(laps.session == session, 0.0).fillna(0.0)
                for session in laps.session.unique()]
    context = np.column_stack(context).astype(float)
    inputs = np.column_stack([np.ones(len(laps)), drivers, context])
    penalty = np.diag(np.r_[1e-6, np.full(drivers.shape[1], 0.05), np.ones(context.shape[1])])
    target, weights = 100 * np.log(laps.time.to_numpy()), np.ones(len(laps))
    for _ in range(8):
        weighted = (inputs * weights[:, None]).T
        effects = np.linalg.solve(weighted @ inputs + penalty, weighted @ target)
        error = np.abs(target - inputs @ effects)
        weights = np.minimum(1, 1.5 * (1.4826 * np.median(error) + 1e-3) / np.maximum(error, 1e-9))
    return pd.DataFrame({name: effects[1:1 + drivers.shape[1]].round(4),
                         f"{name}_laps": laps.groupby("driver_id").size().reindex(drivers.columns)}, index=drivers.columns)


def update_practice_pace(data, seasons, root=None, path=SAVED):
    """Replace the saved numbers of these seasons."""
    new = pd.concat([practice_pace(read_laps(fetch_practice_laps(season, root)), data, season) for season in seasons])
    kept = load_practice_pace(path) if Path(path).exists() else new.iloc[:0]
    kept = kept.loc[~kept.event_id.str[:4].astype(int).isin(seasons)]
    table = pd.concat([part for part in (kept, new) if len(part)]).sort_values(["event_id", "driver_id"])
    for name in ("long_run_laps", "one_lap_laps"):
        table[name] = table[name].astype("Int64")
    text = StringIO()
    table.to_csv(text, index=False, lineterminator="\n")
    Path(path).write_bytes(text.getvalue().encode())
    return table
