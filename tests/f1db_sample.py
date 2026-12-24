"""SYNTHETIC F1DB release. Invented drivers, teams and results in the real column layout."""
from datetime import date, timedelta
from io import BytesIO
import tarfile
import zipfile

import numpy as np
import pandas as pd

TEAMS = {"d1": "red", "d2": "red", "d3": "blue", "d4": "blue", "d5": "green", "d6": "green",
         "d7": "old-grey", "d8": "old-grey"}
STRENGTH = dict(zip(TEAMS, [2.4, 1.6, 1.2, 0.8, 0.2, 0.0, -0.8, -1.2]))
FUTURE = 2099


def release_tables(seasons=range(2010, 2017), races=5, seed=7):
    rng = np.random.default_rng(seed)
    out = {name: [] for name in ("races", "grid", "qualifying", "results", "fp1", "fp2", "fp3", "sq", "entrants")}
    for season in seasons:
        teams = {d: ("new-grey" if t == "old-grey" and season >= 2013 else t) for d, t in TEAMS.items()}
        for number in range(1, races + 1):
            day = date(season, 3, 1) + timedelta(days=14 * number)
            sprint = number == 4
            out["races"].append(race_row(season, number, day, timed=True, **sprint_times(day)) if sprint
                                else race_row(season, number, day))
            key = {"year": season, "round": number}

            def ranked(noise, extra):
                score = {d: STRENGTH[d] + noise * rng.gumbel() for d in TEAMS}
                order = sorted(TEAMS, key=score.get, reverse=True)
                return [dict(key, positionDisplayOrder=i, positionNumber=i, positionText=str(i), driverId=d,
                             constructorId=teams[d], **extra(score[d])) for i, d in enumerate(order, 1)]

            def lap(score):
                return {"timeMillis": round(90000 - 400 * score)}

            def segments(score):
                return {f"q{i}Millis": round(90000 - 400 * score - 300 * i) for i in (1, 2, 3)}

            for name in ("fp1",) if sprint else ("fp1", "fp2", "fp3"):
                out[name] += ranked(0.5, lap)
            if sprint:
                out["sq"] += ranked(0.4, segments)
            qualifying = ranked(0.4, segments)
            out["qualifying"] += qualifying
            out["grid"] += [{k: row[k] for k in list(row)[:7]} for row in qualifying]
            out["results"] += ranked(0.7, lambda s: {})
        out["entrants"] += [dict(year=season, driverId=d, constructorId=t, rounds=None, testDriver=False)
                            for d, t in teams.items()]
    out["races"].append(race_row(FUTURE, 1, date(FUTURE, 3, 1), timed=True))
    out["entrants"] += [dict(year=FUTURE, driverId=d, constructorId="new-grey" if t == "old-grey" else t,
                             rounds=None, testDriver=False) for d, t in TEAMS.items()]
    out["entrants"].append(dict(year=FUTURE, driverId="tester", constructorId="red", rounds=None, testDriver=True))
    names = {"races": "races", "grid": "races-starting-grid-positions", "qualifying": "races-qualifying-results",
             "results": "races-race-results", "fp1": "races-free-practice-1-results",
             "fp2": "races-free-practice-2-results", "fp3": "races-free-practice-3-results",
             "sq": "races-sprint-qualifying-results",
             "entrants": "seasons-entrants-drivers"}
    tables = {full: pd.DataFrame(out[short]) for short, full in names.items()}
    people = [*TEAMS, "tester"]
    tables["drivers"] = pd.DataFrame({"id": people, "name": [f"Driver {d.upper()}" for d in people]})
    tables["constructors"] = pd.DataFrame({"id": ["red", "blue", "green", "old-grey", "new-grey"],
                                           "name": ["Red", "Blue", "Green", "Old <Grey>", "New <Grey>"]})
    tables["constructors-chronology"] = pd.DataFrame(
        [(parent, order, team) for parent in ("old-grey", "new-grey")
         for order, team in ((1, "old-grey"), (2, "new-grey"))],
        columns=["parentConstructorId", "positionDisplayOrder", "constructorId"])
    return tables


def sprint_times(day):
    friday, saturday = f"{day - timedelta(days=2)}", f"{day - timedelta(days=1)}"
    return {"sprintQualifyingFormat": "SPRINT_SHOOTOUT", "freePractice1Date": friday, "freePractice1Time": "10:30",
            "sprintQualifyingDate": friday, "sprintQualifyingTime": "14:30",
            "qualifyingDate": saturday, "qualifyingTime": "14:00"}


def race_row(season, number, day, timed=False, **changes):
    row = {"id": season * 100 + number, "year": season, "round": number, "date": f"{day:%Y-%m-%d}",
           "time": "14:00" if timed else None, "circuitId": f"track-{number}", "grandPrixId": f"race-{number}",
           "officialName": f"Synthetic Grand Prix {number} {season}", "qualifyingFormat": "KNOCKOUT",
           "sprintQualifyingFormat": None}
    for name in ("freePractice1", "freePractice2", "freePractice3", "sprintQualifying", "qualifying"):
        row[f"{name}Date"] = row[f"{name}Time"] = None
    return {**row, **changes}


def as_zip(tables):
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, table in tables.items():
            archive.writestr(f"f1db-{name}.csv", table.to_csv(index=False))
    return stream.getvalue()


def as_tgz(tables):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, table in tables.items():
            raw = table.to_csv(index=False).encode("utf-8")
            member = tarfile.TarInfo(f"package/data/f1db-{name}.csv")
            member.size = len(raw)
            archive.addfile(member, BytesIO(raw))
    return stream.getvalue()
