"""Rebuild pre-race rankings from a checked 2026 archive, without a live-data claim."""
import argparse
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
from wearechecking.data import SESSION_CODES
from wearechecking.events import validate_entries
from wearechecking.history import load_history
from wearechecking.paths import prepare_dirs
from wearechecking.provider import normalize_drivers, normalize_laps
from wearechecking.weekend import forecast_weekend, save_weekend
from scripts.collect_2026 import Archive, digest


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def classifications(cache, endpoint, field, calendar):
    """Join paginated results only after checking the season, circuit and field count."""
    events = defaultdict(list)
    count = 0
    total = None
    while total is None or count < total:
        page = cache.get(f"{endpoint}-{count}")["MRData"]
        if total is None:
            total = int(page["total"])
        check(int(page["total"]) == total and int(page["offset"]) == count, "Pagination changed")
        previous = count
        for event in page["RaceTable"]["Races"]:
            n = int(event["round"])
            race = calendar[n]
            check(event["season"] == "2026" and event["Circuit"]["circuitId"] == race["circuit"]
                  and event["date"] == race["sessions"]["Race"][:10], "Event mismatch")
            events[n].extend(event[field])
            count += len(event[field])
        check(previous < count <= total, "Incomplete classification page")
    for n, rows in events.items():
        check(sorted(int(x["position"]) for x in rows) == list(range(1, len(rows)+1)),
              f"Invalid positions for {endpoint} round {n}")
        check(len({x["Driver"]["driverId"] for x in rows}) == len(rows), "Duplicate driver")
    return dict(events)


def prior_history(base, results, calendar, target):
    """Filter before looking at result rows. Roster and weekend inputs never use GP outcomes."""
    before = pd.Timestamp(calendar[target]["sessions"]["Practice 1"]).normalize()
    past = base.loc[base.start_utc < before].copy()
    rows = []
    for n in range(1, target):
        r = calendar[n]
        start = pd.Timestamp(r["sessions"]["Race"])
        check(start < before and len(results[n]) == 22, "Incomplete prior round")
        for row in results[n]:
            rows.append(dict(start_utc=start, event_id=f"2026-{n:02}", circuit_id=r["circuit"],
                             driver_id=row["Driver"]["driverId"], team_id=row["Constructor"]["constructorId"],
                             actual_position=int(row["position"]), status=row["status"]))
    return pd.concat([past, pd.DataFrame(rows)], ignore_index=True) if rows else past


def roster(participants, qualifying, n):
    """Resolve Q participants by number AND code. Use season identities only for unclassified entries."""
    check(len(participants) == 22, "Need all 22 qualifying participants")
    lookup = defaultdict(set)
    for rows in qualifying.values():
        for row in rows:
            d, team = row["Driver"], row["Constructor"]
            lookup[(row["number"], d["code"])].add((d["driverId"], team["constructorId"]))
    current = {(row["number"], row["Driver"]["code"]):
               (row["Driver"]["driverId"], row["Constructor"]["constructorId"]) for row in qualifying[n]}
    entries = []
    for person in participants.itertuples():
        key = (person.DriverNumber, person.Abbreviation)
        if key in current:
            driver, team = current[key]
        else:
            check(len(lookup[key]) == 1, f"Ambiguous identity for {key}")
            driver, team = next(iter(lookup[key]))
        entries.append(dict(driver_id=driver, driver=person.Abbreviation, driver_number=person.DriverNumber,
                            team=person.TeamName, team_id=team))
    frame = validate_entries(pd.DataFrame(entries))
    check(set(current) <= set(zip(frame.driver_number, frame.driver)), "Unmatched qualifying participant")
    check(frame.groupby("team_id").team.nunique().max() == 1 and
          frame.team_id.value_counts().eq(2).all(), "Conflicting constructor mapping")
    return frame


def cutoffs(race):
    times = race["sessions"]
    targets = ["Practice 1"]
    if "Sprint" in times:
        targets.append("Sprint Qualifying")
    targets.extend(["Qualifying", "Race"])
    return [pd.Timestamp(times[name]) - timedelta(minutes=60 if name == "Race" else 30)
            for name in targets]


class Replay:
    """Read-only adapter for the existing weekend model. Only non-GP session tables are exposed."""
    def __init__(self, cache, race, sessions, qualifying, sprint, history_sha):
        n = race["round"]
        start = pd.Timestamp(race["sessions"]["Race"])
        meetings = {s["meeting_key"] for s in sessions if s["session_name"] == "Race"
                    and not s.get("is_cancelled") and pd.Timestamp(s["date_start"]) == start}
        check(len(meetings) == 1, "No unique race meeting")
        meeting = meetings.pop()
        mapping = {s["session_name"]: s for s in sessions if s["meeting_key"] == meeting}
        check(mapping.keys() == race["sessions"].keys(), "Session schedule mismatch")
        self._schedule = pd.DataFrame([dict(session_code=SESSION_CODES[name], start_utc=pd.Timestamp(t))
                                       for name, t in race["sessions"].items()])
        self.tables = {}
        feeds = {}
        for feed in ("drivers", "laps", "stints", "pit", "race_control"):
            try:
                feeds[feed] = cache.get(f"{meeting}-{feed}")
            except FileNotFoundError:
                if feed not in {"pit", "race_control"}:
                    raise
                feeds[feed] = []
        sources = {k: v for k, v in cache.sources.items() if "-" not in k or not k.split("-")[0].isdigit()
                   or k.startswith(f"{meeting}-")}
        self.manifest = {"sessions": {}, "files": {}, "sources": sources, "history_sha256": history_sha,
                         "event_name": race["name"] + " Grand Prix", "round": n,
                         "observed_at": max(v["observed"] for v in sources.values())}
        for name, t in race["sessions"].items():
            session = mapping[name]
            code = SESSION_CODES[name]
            check(not session.get("is_cancelled") and pd.Timestamp(session["date_start"]) == pd.Timestamp(t),
                  f"Unexpected {code} start")
            if code == "R":
                continue
            data = {feed: [x for x in rows if x["session_key"] == session["session_key"]
                           and x["meeting_key"] == meeting] for feed, rows in feeds.items()}
            people = normalize_drivers(data["drivers"])
            laps = normalize_laps(data["laps"])
            end = max(pd.Timestamp(session["date_end"]), (laps.LapStartDate + laps.LapTime).max())
            self.manifest["sessions"][code] = dict(session_key=session["session_key"],
                event_end_bound_utc=end.isoformat(), classification_available=code in ("Q", "S"))
            self.tables[code, "participants"] = people
            if code in ("Q", "S"):
                rows = (qualifying if code == "Q" else sprint)[n]
                keys = set(zip(people.DriverNumber, people.Abbreviation))
                check(all((x["number"], x["Driver"]["code"]) in keys for x in rows),
                      "Unmatched classification")
                self.tables[code, "results"] = pd.DataFrame([
                    dict(DriverId=x["Driver"]["driverId"], Position=int(x["position"])) for x in rows])
            if code.startswith("FP"):
                self.tables[code, "laps"] = laps
                for feed in ("stints", "pit", "race_control"):
                    if data[feed]:
                        self.tables[code, feed] = pd.DataFrame(data[feed])
                        self.manifest["files"][f"{code}/{feed}.parquet"] = True
        self.entries = roster(self.table("Q", "participants"), qualifying, n)
        self.manifest["entry_sha256"] = digest(self.entries.to_dict(orient="records"))
        self.path = cache.folder / f"2026-{n:02}-{digest(self.manifest)[:16]}"

    def schedule(self):
        return self._schedule.copy()

    def table(self, code, name):
        return self.tables[code, name].copy()


def save_stage(root, snapshot, race, past, cutoff):
    report = forecast_weekend(snapshot, past, snapshot.entries, race["circuit"], cutoff)
    # Save only the GP projection, preserving the weekend schema and provenance.
    report["forecasts"] = [f for f in report["forecasts"] if f["session"] == "R"]
    forecast, = report["forecasts"]
    used = forecast["observations_used"]
    if "Q" in report["completed_sessions"]:
        check("Q" in used, "Missing qualifying signal")
    check(all(pd.Timestamp(snapshot.manifest["sessions"][code]["event_end_bound_utc"]) < cutoff
              for code in used), "Incomplete session")
    report["entry_provenance"] = ("Retrospective OpenF1 qualifying participants joined to Jolpica "
                                  "qualifying identities. No historical publication time assumed.")
    report["replay_sources"] = snapshot.manifest
    report["qualifying_count"] = len(snapshot.table("Q", "results")) if "Q" in used else None
    # Reuse only byte-equivalent logical reports, with intact stored checksums.
    signature = digest(report)
    marker = root / "data/replay-2026" / (signature + ".saved")
    if marker.exists():
        path = root / "reports/weekends" / marker.read_text().strip()
        hashes = json.loads((path / "checksums.json").read_text())
        for name in ("forecast.json", "forecast.html"):
            check(sha256((path/name).read_bytes()).hexdigest() == hashes[name], "Damaged report")
        stored = json.loads((path / "forecast.json").read_text())
        stored.pop("created_at")
        check(digest(stored) == signature, "Unexpected cached report")
    else:
        path = save_weekend(report, root)
        marker.write_text(path.name)
    print(race["round"], race["slug"], cutoff, used, path.name, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("history", type=Path, help="Complete 2022–2025 history directory")
    parser.add_argument("--round", type=int, nargs="+")
    args = parser.parse_args()
    root = prepare_dirs()
    base, _, meta = load_history(args.history)
    check(meta["years"] == [2022, 2025] and base.season.max() == 2025, "Use 2022–2025 history")
    cache = Archive(root)
    calendar = {r["round"]: r for r in json.loads((root/"dashboard/calendar.json").read_text(
        encoding="utf8"))["races"] if r["sessions"]["Race"].startswith("2026-")}
    sessions = cache.get("sessions")
    qualifying = classifications(cache, "qualifying", "QualifyingResults", calendar)
    sprint = classifications(cache, "sprint", "SprintResults", calendar)
    results = classifications(cache, "results", "Results", calendar)
    check(set(calendar) == set(qualifying) == set(results) == set(range(1, 24)), "Unexpected race list")
    failures = []
    for n in args.round or sorted(calendar):
        race = calendar[n]
        try:
            snapshot = Replay(cache, race, sessions, qualifying, sprint, digest(meta))
            past = prior_history(base, results, calendar, n)
            for i, cutoff in enumerate(cutoffs(race)):
                expected = [0, 1, 3, 4] if "Sprint" in race["sessions"] else [0, 3, 4]
                completed = [code for code, s in snapshot.manifest["sessions"].items()
                             if pd.Timestamp(s["event_end_bound_utc"]) < cutoff]
                check(len(completed) == expected[i], f"Unexpected session boundary at {cutoff}")
                save_stage(root, snapshot, race, past, cutoff)
        except Exception as error:
            failures.append((n, str(error)))
            print("Review", n, repr(error), flush=True)
    if failures:
        raise SystemExit(str(failures))


if __name__ == "__main__":
    main()
