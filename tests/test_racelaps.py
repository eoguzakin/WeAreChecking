"""Race pace from lap times, checked on invented laps with a known answer."""
import json

import numpy as np
import pandas as pd
import pytest

from f1db_sample import release_tables, save_both
from wearechecking import racelaps
from wearechecking.contracts import DataContractError
from wearechecking.f1db import load_archive


def test_download_is_pinned_and_checked(monkeypatch, tmp_path):
    requested = []

    class Response:
        content = b"not the published file"

        def raise_for_status(self):
            pass
    monkeypatch.setattr(racelaps.requests, "get", lambda url, timeout: requested.append(url) or Response())
    with pytest.raises(DataContractError, match="checksum"):
        racelaps.fetch_race_laps(root=tmp_path)
    with pytest.raises(DataContractError, match="commit"):
        racelaps.fetch_race_laps("../../other/repo/main", tmp_path)
    assert requested == [f"https://raw.githubusercontent.com/TracingInsights/RaceData/{racelaps.DEFAULT_REVISION}/data.zip"]
    folder = racelaps.fetch_race_laps("main", tmp_path)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "main" and "CC BY-NC-SA 4.0" in manifest["attribution"]
    assert racelaps.latest_race_laps(tmp_path) == folder
    with pytest.raises(FileNotFoundError, match="wearechecking racelaps"):
        racelaps.latest_race_laps(tmp_path, racelaps.DEFAULT_REVISION)


def test_race_pace_ignores_pit_stops_safety_cars_and_early_retirements():
    rng, rows = np.random.default_rng(1), []
    slower = {"a": 0.0, "b": 0.4, "c": 1.0, "d": 2.5, "retired": 0.2}
    for driver, percent in slower.items():
        for lap in range(1, 41):
            if driver == "retired" and lap > 6 or driver == "d" and lap > 20:
                continue  # The slowest driver stops halfway, which moves the middle of the field.
            time = 90000 * (1 + percent / 100) - 60 * lap + 60 * rng.normal()
            time += 22000 * (lap == 12 + len(driver) + ord(driver[0]) % 5) + 35000 * (lap in (25, 26, 27)) + 4000 * (lap == 1)
            rows.append((driver, lap, time))
    pace = racelaps.race_pace(pd.DataFrame(rows, columns=["driver_id", "lap", "milliseconds"]))
    assert "retired" not in pace
    np.testing.assert_allclose(pace[["a", "b", "c", "d"]], [0.0, 0.4, 1.0, 2.5], atol=0.1)


def test_race_without_normal_laps_gives_no_pace():
    laps = pd.DataFrame([(d, lap, 200000.0) for d in "ab" for lap in (1, 2)], columns=["driver_id", "lap", "milliseconds"])
    assert racelaps.race_pace(laps).empty


def test_drivers_match_on_birth_date_and_name():
    drivers = pd.DataFrame({"driverId": [1, 2, 3], "surname": ["Pérez", "Hülkenberg", "Zhou"],
                            "dob": ["1990-01-26", "1987-08-19", "1990-01-26"]})
    data = {"driver_births": {"sergio-perez": "1990-01-26", "guanyu-zhou": "1990-01-26", "other": "1987-08-19"},
            "driver_names": {"sergio-perez": "Sergio Perez", "guanyu-zhou": "Guanyu Zhou", "other": "Someone Else"}}
    assert racelaps.match_drivers(drivers, data) == {1: "sergio-perez", 3: "guanyu-zhou"}


def test_every_synthetic_race_gets_a_pace(tmp_path):
    tables = release_tables(range(2010, 2012), races=4)
    data = racelaps.load_data(*save_both(tmp_path, tables))
    assert data["race_pace"].event_id.nunique() == 8 and len(data["race_pace"]) == 64
    mean = data["race_pace"].groupby("driver_id").pace.mean()
    assert mean.idxmin() == "d1" and mean.idxmax() == "d8"


def test_sources_that_disagree_are_refused(tmp_path):
    tables = release_tables(range(2010, 2011), races=4)
    archive, laps = save_both(tmp_path, tables)
    data = load_archive(archive)
    second = data["events"].event_id.eq("2010-02")
    date = data["events"].loc[second, "date"].iloc[0]
    data["events"].loc[second, "date"] = "2010-06-30"
    with pytest.raises(DataContractError, match="date of \\['2010-02'\\]"):
        racelaps.load_race_pace(laps, data)
    data["events"].loc[second, "date"] = date
    data["driver_births"]["d5"] = "1900-01-01"
    with pytest.raises(DataContractError, match="without an F1DB entry: \\['ref-d5'\\]"):
        racelaps.load_race_pace(laps, data)
