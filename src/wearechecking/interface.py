"""The win model as a web page: pick a race, change the starting grid and see the chances."""
from datetime import datetime, timezone
from pathlib import Path
import json
import uuid

import numpy as np
import pandas as pd

from .contracts import DataContractError
from .f1db import ATTRIBUTION
from .paths import prepare_dirs
from .racelaps import ATTRIBUTION as LAPS_ATTRIBUTION
from .openf1 import ATTRIBUTION as OPENF1_ATTRIBUTION
from .race import DAY_WEIGHTS, DAYS, STEP, TEAM_DAY
from .winner import (DISCOUNTED, FEATURES, FIRST_TRAINING_SEASON, HISTORY, SELECTED, SELECTED_THROUGH, RaceModel, Settings,
                     WinModel, add_outcomes, build_features)

FIRST_SHOWN_SEASON = 2018
WEB = Path(__file__).with_name("web")
# A grid typed in by hand has no lap times with it, so this version uses the order alone.
# Its penalty was chosen like the others: lowest winner log loss on 2014 to 2025.
GRID_INPUTS = ["log_grid", "grid", "pole"]
VERSIONS = {"weekend": (FEATURES["weekend"], SELECTED["weekend"]), "race": (FEATURES["race"], SELECTED["race"]),
            "qualifying": (FEATURES["qualifying"], SELECTED["qualifying"]),
            "grid_only": (HISTORY + GRID_INPUTS, Settings(3, 100.0))}
# The page works out the grid inputs itself, because the grid can be changed there.
# What is known before a weekend comes first, because the next race has only that.
BEFORE_WEEKEND = list(dict.fromkeys(HISTORY + FEATURES["weekend"]))
STORED = BEFORE_WEEKEND + [name for name in FEATURES["race"] if name not in BEFORE_WEEKEND + GRID_INPUTS]
# The next race gets these once its practice is known.
AFTER_PRACTICE = BEFORE_WEEKEND + [name for name in FEATURES["qualifying"] if name not in BEFORE_WEEKEND]
GROUPS = [
    ("Starting grid", GRID_INPUTS),
    ("Qualifying this weekend", ["qualifying_gap", "scaled_qualifying_gap"]),
    ("Practice this weekend", ["practice_before_race", "best_before_race", "last_before_race"]),
    ("Practice this weekend", [name for name in FEATURES["qualifying"] if name not in BEFORE_WEEKEND]),
    ("Race pace in earlier races", ["driver_race_pace", "team_race_pace", "driver_race_pace_long",
                                    "team_race_pace_long"]),
    ("Qualifying pace in earlier races", ["driver_pace", "team_pace"]),
    ("Driver and team ratings", ["driver_rating", "team_rating"]),
    ("Points this season", ["season_points"]),
]


def next_event(data):
    """The first race after the last one with a result, or None at the end of a release."""
    events = data["events"]
    raced = events.event_id[events.event_id.isin(data["results"].event_id)]
    later = events.loc[events.event_id > raced.max()]
    return None if later.empty else later.iloc[0]


def page_data(data, first_season=FIRST_SHOWN_SEASON):
    """Everything the page needs: the fitted models, and each race's inputs as known at that time."""
    upcoming = next_event(data)
    features = build_features(data, target=None if upcoming is None else (upcoming.season, upcoming["round"]))
    table, _ = add_outcomes(features, data["results"])
    seasons = [int(season) for season in sorted(table.season.unique()) if season >= first_season]
    if not seasons or not table.season.between(FIRST_TRAINING_SEASON, seasons[0] - 1).any():
        raise DataContractError(f"The page needs races from {first_season} and earlier seasons to learn from.")
    fitted = {(season, "race"): _fit(table, season, "race") for season in seasons}
    fitted |= {(season, "weekend"): _fit(table, season, "weekend") for season in seasons}
    races = [_race(event, rows, data) for event, rows in _by_event(table.loc[table.season.isin(seasons)], data)]
    if upcoming is not None:
        entries = features.loc[features.event_id.eq(upcoming.event_id)]
        held = set(data["practice"].session[data["practice"].event_id.eq(upcoming.event_id)])
        sessions = [session for session in ("FP1", "FP2", "FP3", "SQ") if session in held]
        for version in ("weekend", "grid_only", *(["qualifying"] if sessions else [])):
            fitted[int(upcoming.season), version] = _fit(table, int(upcoming.season), version)
        races.append(_race(upcoming, entries, data, sessions))
    models = {}
    for (season, version), model in sorted(fitted.items()):
        models.setdefault(str(season), {})[version] = {
            "inputs": model.columns, "mean": model.mean.tolist(), "scale": model.scale.tolist(),
            "weights": model.weights.tolist(), "sharpness": model.sharpness,
            "race": {"sharpness": model.race_sharpness, "retirement": model.retirement}}
    shown = table.loc[table.season.isin(seasons)]
    return {
        "schema_version": 1, "status": "under active development",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sources": [{"name": "F1DB", "version": data["manifest"]["version"], "attribution": ATTRIBUTION},
                    {"name": "RaceData", "version": data["laps_manifest"]["version"],
                     "attribution": LAPS_ATTRIBUTION},
                    *([{"name": "OpenF1", "version": data["openf1_manifest"]["observed_at"],
                        "attribution": OPENF1_ATTRIBUTION}] if "openf1_manifest" in data else [])],
        "inputs": STORED, "groups": [{"name": name, "inputs": inputs} for name, inputs in GROUPS]
        + [{"name": name, "inputs": [DISCOUNTED[column] for column in inputs]}
           for name, inputs in GROUPS if set(inputs) <= set(DISCOUNTED)],
        "drivers": {driver: [data["driver_names"][driver], data["surnames"][driver], data["codes"][driver]]
                    for driver in sorted(set(features.driver_id[features.season.ge(seasons[0])]))},
        "teams": {team: data["team_names"][team]
                  for team in sorted(set(features.constructor_id[features.season.ge(seasons[0])]))},
        "race": {"team_day": TEAM_DAY, "days": DAYS.tolist(), "day_weights": DAY_WEIGHTS.tolist(), "step": STEP},
        "models": models, "races": races,
        "check": _check(table, [season for season in seasons if season <= SELECTED_THROUGH], fitted),
        "last_shown": str(shown.event_id.max()),
    }


def _fit(table, season, version, kind=RaceModel):
    """Trained on earlier seasons only, like every forecast of that season."""
    columns, settings = VERSIONS[version]
    return kind(columns, settings).fit(table.loc[table.season.between(FIRST_TRAINING_SEASON, season - 1)])


def _by_event(table, data):
    events = data["events"].set_index("event_id", drop=False)
    for event_id, rows in table.groupby("event_id"):
        yield events.loc[event_id], rows.sort_values("grid")


def _race(event, rows, data, sessions=None):
    """A past race, or with `sessions` the next one: the practice sessions that are known, if any."""
    upcoming = sessions is not None
    known = STORED if not upcoming else AFTER_PRACTICE if sessions else BEFORE_WEEKEND
    entries = []
    for row in rows.itertuples():
        entry = {"driver": row.driver_id, "team": row.constructor_id,
                 "inputs": [round(float(getattr(row, name)), 4) for name in known]}
        if not upcoming:
            entry.update(grid=int(row.grid), finish=int(row.position) if row.classified else None)
        entries.append(entry)
    return {"id": event.event_id, "season": int(event.season), "round": int(event["round"]),
            "name": event.grand_prix, "date": event.date, "upcoming": upcoming, "entries": entries,
            **({"inputs": known, "practice": sessions} if sessions else {})}


def _check(table, seasons, fitted):
    """How the grid-only version compares with the full one on the races both were designed on."""
    if not seasons:
        return None
    result = {"first_season": seasons[0], "last_season": seasons[-1]}
    for version in ("race", "grid_only"):
        chances = []
        for season in seasons:
            races = table.loc[table.season.eq(season)].reset_index(drop=True)
            # Only winning chances are compared, so the race itself is not needed.
            model = fitted.get((season, version)) or _fit(table, season, version, WinModel)
            chances.append(model.predict(races).assign(won=races.won))
        chances = pd.concat(chances, ignore_index=True)
        favourites = chances.loc[chances.groupby("event_id").win_probability.idxmax()]
        winners = chances.loc[chances.won]
        result["races"] = len(winners)
        result[version] = {"favourite_won": int(favourites.won.sum()),
                           "typical_chance": round(float(np.exp(np.log(winners.win_probability).mean())), 4)}
    return result


def save_page(content, root=None):
    """A new folder per build, so an earlier forecast is never overwritten. Open its index.html."""
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    folder = prepare_dirs(root) / "reports/interface" / token
    folder.mkdir(parents=True)
    for file in sorted(WEB.iterdir()):
        (folder / file.name).write_bytes(file.read_bytes())
    # A script and not a JSON file, because browsers do not let a page opened from disk fetch one.
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    (folder / "data.js").write_bytes(f"window.F1_DATA = {text}\n".encode())
    return folder.resolve() / "index.html"
