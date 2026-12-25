"""Practice pace from synthetic laps, and the two model inputs made from it."""
import json

import numpy as np
import pandas as pd
import pytest

from f1db_sample import STRENGTH, TEAMS, release_tables, save_both
from wearechecking import practicelaps, racelaps, winner
from wearechecking.contracts import DataContractError
from wearechecking.winner import build_features, forecast_race

SLOWER = dict(zip(TEAMS, np.arange(8) * 0.2))  # Percent.


def run(driver, session, tyre, laps, base, started=600.0, age=1):
    """A run in which tyres cost 0.1% per lap, soft ones are 1% faster and the track gains 1% per hour."""
    ended = started + 90 * np.arange(1, laps + 1)
    log = SLOWER[driver] - 1.0 * (tyre == "SOFT") + 0.1 * (age + np.arange(laps)) - ended / 3600
    return pd.DataFrame({"driver_id": driver, "session": session, "tyre": tyre, "time": base * np.exp(log / 100),
                         "stint": started, "tyre_age": age + np.arange(laps), "ended": ended, "pit_out": np.nan,
                         "pit_in": np.nan, "status": "1"})


def session(number=2):
    """One fast lap and two long runs each. Slower drivers do more of their laps on the faster tyre."""
    return pd.concat([part for i, d in enumerate(TEAMS) for part in (
        run(d, number, "SOFT", 1, 90.0, 300 + 100 * i),
        run(d, number, "SOFT", 6 + i, 94.0, 1200 + 400 * (i % 3), age=1 + i % 4),
        run(d, number, "MEDIUM", 13 - i, 94.0, 3000 + 500 * (i % 2), age=1 + i % 3))], ignore_index=True)


def test_long_runs_are_compared_on_equal_tyres_and_track():
    laps = session()
    pace = practicelaps.long_run_pace(laps)
    assert pace.long_run_laps.eq(19).all()  # The single fast laps are not part of a long run.
    raw = np.log(laps.loc[laps.time > 92].groupby("driver_id").time.mean()) * 100
    truth = pd.Series(SLOWER)
    error = (pace.long_run - pace.long_run.mean()) - (truth - truth.mean())
    assert error.abs().max() < 0.1 < ((raw - raw.mean()) - (truth - truth.mean())).abs().max()
    slow = laps.assign(status="4")
    assert practicelaps.long_run_pace(slow).empty and practicelaps.long_run_pace(laps.assign(tyre="WET")).empty


def test_one_lap_pace_leaves_out_long_runs_and_pit_laps():
    laps = session()
    pace = practicelaps.one_lap_pace(laps)
    assert pace.one_lap_laps.eq(1).all() and pace.one_lap.is_monotonic_increasing
    laps.loc[laps.time.lt(92) & laps.driver_id.eq("d1"), "pit_in"] = 1.0
    assert practicelaps.one_lap_pace(laps).loc["d1", "one_lap_laps"] > 1  # Its next best laps count instead.
    assert practicelaps.one_lap_pace(laps.loc[laps.driver_id.isin(["d1", "d2"])]).empty


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    return racelaps.load_data(*save_both(tmp_path_factory.mktemp("data"), release_tables()))


def test_files_become_pace_for_the_right_race_without_late_sessions(data, tmp_path):
    events = data["events"].set_index("event_id")
    normal, sprint = "2015-03", "2015-04"
    for event, name in ((normal, "A Grand Prix"), (sprint, "B Grand Prix"), (None, "Pre-Season Testing")):
        day = pd.Timestamp(events.date[event]) - pd.Timedelta(days=2) if event else pd.Timestamp("2015-01-20")
        for number in (1, 2):
            for driver, laps in session(number).groupby("driver_id"):
                laps = laps.astype(object).where(laps.notna(), None)
                file = tmp_path / name / f"Practice {number}" / data["codes"][driver] / "laptimes.json"
                file.parent.mkdir(parents=True)
                file.write_text(json.dumps({
                    "time": laps.time.tolist(), "stint": laps.stint.tolist(), "life": laps.tyre_age.tolist(),
                    "sesT": laps.ended.tolist(), "pout": laps.pit_out.tolist(), "pin": laps.pit_in.tolist(),
                    "compound": laps.tyre.tolist(), "status": laps.status.tolist(),
                    "lSD": [f"{day:%Y-%m-%d}T12:00:00"] * len(laps)}))
    pace = practicelaps.practice_pace(practicelaps.read_laps(tmp_path), data, 2015).set_index("event_id")
    assert set(pace.index) == {normal, sprint}  # The test is not a race weekend.
    assert pace.loc[normal].long_run_laps.eq(19).all() and pace.loc[normal].one_lap_laps.eq(2).all()
    # On the sprint weekend only the first session comes before qualifying, and it has no race rehearsal.
    assert pace.loc[sprint].long_run.isna().all() and pace.loc[sprint].one_lap_laps.eq(1).all()
    with pytest.raises(DataContractError, match="No 2014"):
        practicelaps.practice_pace(practicelaps.read_laps(tmp_path), data, 2014)


def test_inputs_are_measured_minus_expected_from_earlier_seasons(data, monkeypatch):
    monkeypatch.setattr(winner, "FIRST_PRACTICE_SEASON", 2014)
    drivers = list(TEAMS)
    pace = pd.DataFrame({"event_id": "2015-02", "driver_id": drivers, "long_run": [-STRENGTH[d] / 3 for d in drivers],
                         "long_run_laps": 12, "one_lap": np.nan, "one_lap_laps": np.nan})
    known = {**data, "practice_pace": pace}
    table = build_features(known)
    here = table.event_id.eq("2015-02")
    assert table.loc[~here, "long_run_surprise"].eq(0).all() and table.one_lap_surprise.eq(0).all()
    assert table.loc[here, "long_run_surprise"].ne(0).any()
    slower = pace.assign(long_run=pace.long_run + 0.3 * pace.driver_id.eq("d1"))
    moved = build_features({**data, "practice_pace": slower}).long_run_surprise - table.long_run_surprise
    assert moved[here & table.driver_id.eq("d1")].iloc[0] == pytest.approx(0.3 * 12 / 18)
    # What happened in 2015 or later cannot change an input of 2015.
    later = data["race_pace"].assign(pace=lambda t: t.pace.where(t.event_id < "2015-02", 4.0))
    pd.testing.assert_series_equal(build_features({**known, "race_pace": later}).long_run_surprise[here],
                                   table.long_run_surprise[here])


def test_forecast_says_when_the_pace_is_missing(data):
    report = forecast_race(data, 2015, 2, "qualifying")
    assert any("tyre-corrected" in text for text in report["limitations"])
    assert not any("tyre-corrected" in text for text in forecast_race(data, 2015, 2, "race")["limitations"])


def test_saved_pace_is_complete():
    pace = practicelaps.load_practice_pace()
    assert not pace.duplicated(["event_id", "driver_id"]).any()
    assert pace.event_id[pace.event_id < "2025"].nunique() == 141
    assert pace.event_id.min() >= str(practicelaps.FIRST_SEASON)
