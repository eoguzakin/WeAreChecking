"""Practice of the current weekend from OpenF1, with invented answers in its real layout."""
from datetime import datetime, timezone
import json
import shutil
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import requests

from f1db_sample import FUTURE, STRENGTH, TEAMS, release_tables, save_both
from test_interface import in_browser
from wearechecking import cli, openf1, racelaps
from wearechecking.contracts import DataContractError
from wearechecking.f1db import entry_list, save_archive
from wearechecking.interface import AFTER_PRACTICE, page_data, save_page
from wearechecking.winner import build_features, forecast_race

EVENT = f"{FUTURE}-01"
NUMBERS = {driver: number for number, driver in enumerate(TEAMS, 1)}
SESSIONS = [(1, "Practice 1", "02-27T10:00", "02-27T11:00"), (2, "Practice 2", "02-27T14:00", "02-27T15:00"),
            (3, "Practice 3", "02-28T10:00", "02-28T11:00"), (4, "Qualifying", "02-28T14:00", "02-28T15:00"),
            (5, "Race", "03-01T14:00", "03-01T16:00")]


class OpenF1:
    """Answers like the API. `swap` puts a stand-in into the car of one driver."""

    def __init__(self, swap=None, status=None, cancelled=()):
        self.swap, self.status, self.cancelled, self.asked = swap or {}, status, cancelled, []

    def get(self, url, query):
        table = url.rsplit("/", 1)[1]
        self.asked.append((table, query.get("session_key")))
        if self.status and table != "sessions":
            response = requests.Response()
            response.status_code = self.status
            raise requests.HTTPError(response=response)
        return getattr(self, table)(query.get("session_key")), url

    def sessions(self, _):
        return [{"session_key": key, "session_name": name, "meeting_key": 7, "is_cancelled": key in self.cancelled,
                 "date_start": f"{FUTURE}-{start}:00+00:00", "date_end": f"{FUTURE}-{end}:00+00:00"}
                for key, name, start, end in SESSIONS]

    def drivers(self, _):
        rows = []
        for driver, number in NUMBERS.items():
            driver_id = self.swap.get(driver, driver)
            rows.append({"driver_number": number, "team_name": f"Team {TEAMS[driver]}", "full_name": f"Driver {driver_id.upper()}",
                         "name_acronym": f"{driver_id:X<3}".upper() if driver_id == driver else "???"})
        return rows

    def session_result(self, _):
        return [{"driver_number": number, "duration": 90 - STRENGTH[driver] / 5} for driver, number in NUMBERS.items()]

    def laps(self, key):
        return [{"driver_number": number, "lap_number": lap, "is_pit_out_lap": lap in (1, 4),
                 "date_start": f"{FUTURE}-02-27T{10 + key}:{lap:02d}:30+00:00" if lap > 1 else None,
                 "lap_duration": None if lap == 1 else (94 if lap > 3 else 90) - STRENGTH[driver] / 5 + 0.05 * lap}
                for driver, number in NUMBERS.items() for lap in range(1, 14)]

    def stints(self, _):
        return [{"driver_number": number, "stint_number": stint, "lap_start": first, "lap_end": last, "compound": tyre,
                 "tyre_age_at_start": 0} for number in NUMBERS.values()
                for stint, first, last, tyre in ((1, 1, 3, "SOFT"), (2, 4, 13, "MEDIUM"))]


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return racelaps.load_data(*save_both(tmp_path_factory.mktemp("data"), release_tables()))


def event_of(data):
    return data["events"].loc[data["events"].event_id.eq(EVENT)].iloc[0]


def at(day, hour, minute=0):
    return datetime(FUTURE, 2, day, hour, minute, tzinfo=timezone.utc)


def test_only_finished_sessions_before_qualifying_are_read(data, tmp_path):
    def codes(now, **answers):
        folder = openf1.fetch_practice(event_of(data), tmp_path, OpenF1(**answers), now)
        return list(json.loads((folder / "practice.json").read_text())["sessions"])
    assert codes(at(27, 14, 30)) == ["FP1"]
    assert codes(at(27, 15, 29)) == ["FP1"] and codes(at(27, 15, 30)) == ["FP1", "FP2"]
    assert codes(datetime(FUTURE, 3, 2, tzinfo=timezone.utc)) == ["FP1", "FP2", "FP3"]
    assert codes(at(28, 12), cancelled=[2]) == ["FP1", "FP3"]
    with pytest.raises(DataContractError, match="no finished practice"):
        codes(at(27, 11))
    with pytest.raises(DataContractError, match="closed to free users"):
        codes(at(28, 12), status=401)
    with pytest.raises(DataContractError, match="no finished practice"):
        codes(at(28, 12), status=404)


def test_forecast_after_practice_uses_the_weekend(data, tmp_path):
    folder = openf1.fetch_practice(event_of(data), tmp_path, OpenF1(), at(28, 12))
    live = openf1.add_practice(data, folder)
    assert not data["practice"].event_id.eq(EVENT).any()  # The original stays as it was.
    gaps = live["practice"].loc[live["practice"].event_id.eq(EVENT)]
    best = 90 - max(STRENGTH.values()) / 5
    fp1 = gaps.loc[gaps.session.eq("FP1")].set_index("driver_id").gap
    assert fp1["d8"] == pytest.approx(100 * ((90 - STRENGTH["d8"] / 5) / best - 1)) and len(gaps) == 24
    pace = live["practice_pace"].loc[live["practice_pace"].event_id.eq(EVENT)].set_index("driver_id")
    # Laps 5 to 12: lap 4 leaves the pits and lap 13 returns to them.
    assert pace.long_run_laps.eq(8).all() and pace.long_run.loc[list(TEAMS)].is_monotonic_increasing
    report = forecast_race(live, FUTURE, 1, "qualifying")
    assert report["mode"] == "forecast" and report["practice_source"]["source"] == "OpenF1"
    assert report["entry_source"] == "last session before qualifying" and "openf1.org" in report["attribution"]
    assert any("FP1, FP2, FP3" in text for text in report["limitations"])
    assert "practice_source" not in forecast_race(live, FUTURE, 1, "weekend")


def test_session_without_results_needs_enough_laps(data, tmp_path):
    folder = openf1.fetch_practice(event_of(data), tmp_path, OpenF1(), at(27, 16))
    content = json.loads((folder / "practice.json").read_text())

    def sessions(drivers):
        first = content["sessions"]["FP1"]
        first["session_result"] = []
        first["laps"] = [lap for lap in first["laps"] if lap["driver_number"] <= drivers]
        saved = save_archive("OpenF1", "openf1", EVENT, "none", json.dumps(content).encode(), None, "", tmp_path, "practice.json")
        rows = openf1.add_practice(data, saved)["practice"]
        return rows.loc[rows.event_id.eq(EVENT)].groupby("session").size().to_dict()
    assert sessions(8) == {"FP1": 8, "FP2": 8}
    assert sessions(3) == {"FP2": 8}


def test_stand_in_takes_the_team_of_the_car(data, tmp_path):
    def after(now, **answers):
        return openf1.add_practice(data, openf1.fetch_practice(event_of(data), tmp_path, OpenF1(**answers), now))
    entries, _ = entry_list(after(at(28, 12), swap={"d3": "tester"}), event_of(data))
    teams = entries.set_index("driver_id").team_id
    assert teams["tester"] == teams["d4"] and "d3" not in teams and len(teams) == 8
    # In the first session teams also run drivers who will not race.
    early = after(at(27, 12), swap={"d3": "tester"})
    entries, source = entry_list(early, event_of(data))
    assert set(entries.driver_id) == set(TEAMS) and source == "season entry list"
    assert "tester" not in set(early["practice_pace"].driver_id)
    with pytest.raises(DataContractError, match="does not know"):
        after(at(28, 12), swap={"d3": "stranger"})


def test_next_race_in_a_running_season_starts_from_the_last_line_up(data):
    entrants = pd.DataFrame({"year": FUTURE, "driver_id": ["a", "b", "b", "c"], "team_id": ["x", "x", "y", "y"],
                             "constructor_id": ["x", "x", "y", "y"], "rounds": ["1;2;3", "1", "2;3", "1;2"]})
    season = {**data, "entrants": entrants}

    def event(number):
        return SimpleNamespace(event_id=f"{FUTURE}-{number:02d}", season=FUTURE, round=number)
    rows, _ = entry_list(season, event(4))
    assert list(zip(rows.driver_id, rows.team_id)) == [("a", "x"), ("b", "y")]
    rows, _ = entry_list(season, event(1))
    assert rows.driver_id.tolist() == ["a", "b", "c"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_page_shows_the_forecast_after_practice(data, tmp_path):
    live = openf1.add_practice(data, openf1.fetch_practice(event_of(data), tmp_path, OpenF1(), at(27, 16)))
    content = page_data(live, first_season=2016)
    race = content["races"][-1]
    assert race["practice"] == ["FP1", "FP2"] and race["inputs"] == AFTER_PRACTICE
    assert "OpenF1" in {source["name"] for source in content["sources"]}
    shown = in_browser(save_page(content, tmp_path), """(() => {
        const race = F1_DATA.races.at(-1)
        const field = race.entries.map((entry, i) => ({driver: entry.driver, team: entry.team, slot: i + 1,
          values: Object.fromEntries(entry.inputs.map((value, k) => [race.inputs[k], value]))}))
        return F1_MODEL.predict(F1_DATA.models[race.season].qualifying, field, F1_DATA.groups, F1_DATA.race)
      })()""")
    expected = {row["driver_id"]: row for row in forecast_race(live, FUTURE, 1, "qualifying")["ranking"]}
    for row in shown:
        assert row["win"] == pytest.approx(expected[row["driver"]]["win_probability"], abs=1e-4)
        assert row["podium"] == pytest.approx(expected[row["driver"]]["podium_probability"], abs=1e-4)
        assert "Practice this weekend" in {reason["name"] for reason in row["reasons"]}


def test_command_reads_openf1_only_when_f1db_has_no_practice(data, tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('name = "wearechecking"')
    monkeypatch.chdir(tmp_path)
    fetch, api = openf1.fetch_practice, OpenF1()
    monkeypatch.setattr(openf1, "fetch_practice", lambda event, root: fetch(event, root, api, at(28, 12)))
    monkeypatch.setattr(racelaps, "load_data", lambda *folders: data)
    where = ["--archive", str(tmp_path), "--laps", str(tmp_path)]
    cli.main(["winner", "--year", "2016", "--round", "5", "--before", "qualifying", *where])
    assert not api.asked
    cli.main(["winner", "--year", str(FUTURE), "--round", "1", "--before", "qualifying", *where])
    assert api.asked and "from OpenF1" in capsys.readouterr().out
