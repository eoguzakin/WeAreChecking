import pandas as pd
import pytest

from wearechecking.pace import practice_pace


@pytest.fixture
def sample():
    start = pd.Timestamp("2024-03-01T10:00Z")
    laps = []
    stints = []
    for driver, times, compound in [
        ("1", [80, 94.1, 94.3, 94.5, 94.7, 95.0, 81], "MEDIUM"),
        ("2", [82, 94.6, 94.7, 94.8, 94.9, 95.2, 83], "MEDIUM"),
        ("3", [84, 91.0, 91.1, 91.2, 91.3, 91.4, 85], "SOFT"),
    ]:
        stints.append((int(driver), 1, len(times), compound, 0))
        for number, seconds in enumerate(times, 1):
            laps.append((driver, number, pd.Timedelta(seconds=seconds),
                         start + pd.Timedelta(minutes=2 * (number - 1))))
    return (pd.DataFrame(laps, columns=["DriverNumber", "LapNumber", "LapTime", "LapStartDate"]),
            pd.DataFrame(stints, columns=["driver_number", "lap_start", "lap_end",
                                          "compound", "tyre_age_at_start"]))


def test_takes_median_of_comparable_stint_not_fastest_laps(sample):
    result = practice_pace(*sample)
    assert set(result) == {"1", "2"}
    assert result["1"]["seconds_per_lap"] == 94.5
    assert result["2"]["seconds_per_lap"] == 94.8
    assert result["1"]["first_tyre_lap"] == 2
    assert result["1"]["lap_count"] == 5
    assert not result["1"]["flag_feed_available"]


def test_pit_and_flag_laps_are_not_eligible(sample):
    laps, stints = sample
    # Each dirty lap splits the five-lap run; no three-lap matched segment survives.
    pit = pd.DataFrame({"driver_number": [1], "lap_number": [4]})
    assert practice_pace(laps, stints, pit=pit) == {}
    flags = pd.DataFrame({"date": ["2024-03-01T10:06:10Z", "2024-03-01T10:07:00Z"],
                          "category": ["Flag", "Flag"], "scope": ["Track", "Track"],
                          "flag": ["YELLOW", "GREEN"]})
    assert practice_pace(laps, stints, race_control=flags) == {}


def test_no_comparison_across_old_tyre_or_nonoverlapping_time(sample):
    laps, stints = sample
    older = stints.copy()
    older.loc[older.driver_number.eq(2), "tyre_age_at_start"] = 10
    assert practice_pace(laps, older) == {}
    late = laps.copy()
    late.loc[late.DriverNumber.eq("2"), "LapStartDate"] += pd.Timedelta(minutes=25)
    assert practice_pace(late, stints) == {}


def test_duplicate_laps_and_absent_stints_do_not_create_evidence(sample):
    laps, stints = sample
    duplicate = laps.loc[laps.DriverNumber.eq("1") & laps.LapNumber.eq(4)]
    assert practice_pace(pd.concat([laps, duplicate], ignore_index=True), stints) == {}
    assert practice_pace(laps, None) == {}
