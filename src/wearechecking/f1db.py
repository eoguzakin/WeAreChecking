"""F1DB archive: official grids, qualifying, practice and results since 1950 (CC BY 4.0)."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import re
import tarfile
import uuid
import zipfile

import numpy as np
import pandas as pd
import requests

from .contracts import DataContractError, require_columns
from .paths import prepare_dirs

DEFAULT_VERSION = "2026.23.0"  # Published after the 23rd and last race of 2026.
KNOWN_SHA256 = {"2026.23.0": "4507ecb6ccdaba59a65432bcf2645bee9473a5d7ee04e70295c420a57a353780"}
RELEASES = "https://github.com/f1db/f1db/releases/download"
ATTRIBUTION = "Contains data from F1DB (https://github.com/f1db/f1db), licensed under CC BY 4.0."
PRACTICE = {"FP1": "freePractice1", "FP2": "freePractice2", "FP3": "freePractice3", "SQ": "sprintQualifying"}
SEGMENTS = ["q1Millis", "q2Millis", "q3Millis"]


def fetch_archive(version=DEFAULT_VERSION, root=None):
    """Save one release unchanged. A release is a dated state of the data, so its version is kept."""
    if not re.fullmatch(r"\d{4}\.\d+\.\d+(-[0-9A-Za-z.]+)?", version):
        raise DataContractError("Use an F1DB release version such as 2026.23.0.")
    # Releases changed from .zip to .tgz with the 2027 season.
    name = "f1db-csv.zip" if int(version[:4]) < 2027 else "f1db-csv.tgz"
    url = f"{RELEASES}/v{version}/{name}"
    response = requests.get(url, timeout=(10, 120))
    response.raise_for_status()
    return save_archive("F1DB", "f1db", version, url, response.content, KNOWN_SHA256.get(version), ATTRIBUTION, root)


def save_archive(source, kind, version, url, content, known_digest, attribution, root=None, name=None):
    """Keep a download unchanged under data/, with its address, time and checksum."""
    digest = sha256(content).hexdigest()
    if known_digest not in (None, digest):
        raise DataContractError(f"{source} {version} does not match its recorded checksum.")
    now, name = datetime.now(timezone.utc), name or url.rsplit("/", 1)[-1]
    folder = (prepare_dirs(root) / "data" / kind /
              f'{version}-{now.strftime("%Y%m%dT%H%M%SZ")}-{uuid.uuid4().hex[:8]}')
    folder.mkdir(parents=True)
    (folder / name).write_bytes(content)
    (folder / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "status": "complete", "source": source, "version": version,
        "url": url, "observed_at": now.isoformat(), "mode": "reconstructed",
        "attribution": attribution, "archive": name, "sha256": digest}, indent=2), encoding="utf-8")
    return folder


def open_archive(folder):
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("status") != "complete":
        raise DataContractError(f"The archive in {folder.name} is incomplete or unsupported.")
    target = (folder / manifest["archive"]).resolve()
    if not target.is_relative_to(folder.resolve()):
        raise DataContractError(f"The archive path in {folder.name} is outside its folder.")
    if sha256(target.read_bytes()).hexdigest() != manifest["sha256"]:
        raise DataContractError(f'The {manifest["source"]} archive has changed since it was downloaded.')
    return target, manifest


def latest_archive(root=None, version=None, kind="f1db"):
    """Most recent download, of any release or of the given one."""
    found = []
    for file in (prepare_dirs(root) / "data" / kind).glob("*/manifest.json"):
        manifest = json.loads(file.read_text(encoding="utf-8"))
        if manifest.get("status") == "complete" and version in (None, manifest["version"]):
            found.append((manifest["observed_at"], file.parent))
    if not found:
        raise FileNotFoundError(f"No archive found under data/{kind}. Run: python -m wearechecking {kind}")
    return max(found)[1]


def _read_tables(target, names):
    """Read CSV members in memory; nothing is extracted to disk."""
    def frame(raw):
        return pd.read_csv(BytesIO(raw), low_memory=False)

    if target.suffix == ".zip":
        with zipfile.ZipFile(target) as archive:
            return {name: frame(archive.read(f"f1db-{name}.csv")) for name in names}
    wanted = {f"f1db-{name}.csv": name for name in names}
    tables = {}
    with tarfile.open(target, "r:gz") as archive:
        for member in archive:
            name = wanted.get(Path(member.name).name)
            if name and member.isfile():
                tables[name] = frame(archive.extractfile(member).read())
    if set(tables) != set(names):
        raise DataContractError(f"The F1DB archive is missing tables: {sorted(set(names) - set(tables))}")
    return tables


def _session_start(races, prefix):
    stamp = races[f"{prefix}Date"].astype("string") + "T" + races[f"{prefix}Time"].astype("string") + "Z"
    return pd.to_datetime(stamp, utc=True, errors="coerce")


def _event_frame(races):
    require_columns(races, ["id", "year", "round", "date", "time", "circuitId", "grandPrixId",
                            "qualifyingFormat", "sprintQualifyingFormat"], "F1DB races")
    events = pd.DataFrame({
        "event_id": races.year.astype(str) + "-" + races["round"].astype(str).str.zfill(2),
        "season": races.year, "round": races["round"], "date": races.date,
        "start_utc": pd.to_datetime(races.date + "T" + races.time.astype("string") + "Z",
                                    utc=True, errors="coerce"),
        "event_name": races.officialName, "grand_prix": races.grandPrixId, "circuit_id": races.circuitId,
        "qualifying_utc": _session_start(races, "qualifying"),
        "sprint_weekend": races.sprintQualifyingFormat.notna() | races.qualifyingFormat.eq("SPRINT_RACE")})
    for code, prefix in PRACTICE.items():
        start = _session_start(races, prefix)
        # Session times are published from 2024. Before that, sprint weekends ran GP
        # qualifying right after the only Friday practice, and sprint qualifying followed it.
        by_format = code == "FP1" or (code != "SQ") & ~events.sprint_weekend
        timed = start.notna() & events.qualifying_utc.notna()
        events[f"{code}_before_qualifying"] = np.where(timed, start < events.qualifying_utc, by_format)
        events[f"{code}_utc"] = start
    return events.sort_values(["season", "round"]).reset_index(drop=True)


def best_lap_gap(table, columns):
    """Percent off the session's best lap, in the last segment where the driver set a time.

    A driver knocked out in Q1 is compared with Q1 laps, never with a later and faster segment.
    """
    laps = table[columns].apply(pd.to_numeric, errors="coerce")
    best = laps.groupby(table.event_id).transform("min")
    return (100 * (laps / best - 1)).ffill(axis=1).iloc[:, -1]


def load_archive(folder, first_season=2008):
    """Normalized tables. Result rows stay separate from everything known before the race."""
    target, manifest = open_archive(folder)
    sessions = {"FP1": "races-free-practice-1-results", "FP2": "races-free-practice-2-results",
                "FP3": "races-free-practice-3-results", "SQ": "races-sprint-qualifying-results"}
    raw = _read_tables(target, [
        "races", "races-starting-grid-positions", "races-qualifying-results", "races-race-results",
        "seasons-entrants-drivers", "drivers", "constructors", "constructors-chronology", "grands-prix",
        *sessions.values()])
    # A renamed team keeps its history: Force India, Racing Point and Aston Martin are one entry.
    chain = raw["constructors-chronology"].sort_values("positionDisplayOrder")
    lineage = chain.groupby("parentConstructorId").constructorId.last().to_dict()

    def rows(name):
        table = raw[name]
        require_columns(table, ["year", "driverId", "constructorId"], f"F1DB {name}")
        table = table.loc[table.year >= first_season].copy()
        if "round" in table:
            table["event_id"] = table.year.astype(str) + "-" + table["round"].astype(str).str.zfill(2)
            table = table.sort_values(["year", "round", "positionDisplayOrder"])
        table["driver_id"] = table.driverId
        table["constructor_id"] = table.constructorId
        table["team_id"] = table.constructorId.map(lambda team: lineage.get(team, team))
        return table.reset_index(drop=True)

    identity = ["event_id", "driver_id", "team_id", "constructor_id"]
    grid = rows("races-starting-grid-positions")
    grid["pit_lane"] = grid.positionText.eq("PL")
    grid["grid"] = grid.groupby("event_id").cumcount() + 1  # Pit-lane starters are listed last.
    qualifying = rows("races-qualifying-results")
    qualifying["gap"] = best_lap_gap(qualifying, SEGMENTS)
    qualifying["qualifying_position"] = qualifying.groupby("event_id").cumcount() + 1
    laps = []
    for code, name in sessions.items():
        table = rows(name)
        table["gap"] = best_lap_gap(table, SEGMENTS if code == "SQ" else ["timeMillis"])
        laps.append(table.assign(session=code)[["event_id", "session", "driver_id", "gap"]])
    results = rows("races-race-results")
    results["position"] = results.groupby("event_id").cumcount() + 1
    results["classified"] = results.positionNumber.notna()
    results["points"] = pd.to_numeric(results.points, errors="coerce").fillna(0.0)
    for name, table in (("grid", grid), ("qualifying", qualifying), ("results", results)):
        if table.duplicated(["event_id", "driver_id"]).any():
            raise DataContractError(f"Duplicate driver in the F1DB {name} table.")
    entrants = rows("seasons-entrants-drivers")
    entrants = entrants.loc[~entrants.testDriver.astype(bool)]
    events = _event_frame(raw["races"])
    events["grand_prix"] = events.grand_prix.map(raw["grands-prix"].set_index("id").fullName)
    people = raw["drivers"].set_index("id")
    return {
        "manifest": manifest,
        "events": events.loc[events.season >= first_season].reset_index(drop=True),
        "grid": grid[identity + ["grid", "pit_lane"]],
        "qualifying": qualifying[identity + ["qualifying_position", "gap"]],
        "practice": pd.concat(laps, ignore_index=True).dropna(subset=["gap"]),
        "results": results[identity + ["position", "classified", "points"]],
        "entrants": entrants[["year", "driver_id", "team_id", "constructor_id", "rounds"]],
        "driver_names": people["name"].to_dict(), "surnames": people.lastName.to_dict(),
        "codes": people.abbreviation.to_dict(), "driver_births": people.dateOfBirth.to_dict(),
        "team_names": raw["constructors"].set_index("id")["name"].to_dict(),
    }


def entry_list(data, event):
    """The starting grid when it is known, then the drivers of the last session, then the season's list."""
    grid = data["grid"].loc[data["grid"].event_id.eq(event.event_id)]
    if len(grid):
        return grid, "starting grid"
    if event.event_id in data.get("lineups", {}):
        return data["lineups"][event.event_id], "last session before qualifying"
    entrants = data["entrants"].loc[data["entrants"].year.eq(event.season)]
    rounds = entrants.rounds.map(lambda text: None if pd.isna(text) else {int(n) for n in str(text).split(";")})
    listed = rounds.map(lambda known: known is None or event.round in known)
    if not listed.any():
        # During a season F1DB lists the rounds that were raced. The next race starts from the last one.
        earlier = [n for known in rounds.dropna() for n in known if n < event.round]
        listed = rounds.map(lambda known: bool(earlier) and max(earlier) in known)
    entrants = entrants.loc[listed].drop_duplicates("driver_id")
    if entrants.empty:
        raise DataContractError(f"No entries are published for {event.event_id} in this F1DB release.")
    return entrants, "season entry list"
