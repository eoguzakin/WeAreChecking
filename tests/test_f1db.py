"""Release handling and normalization, checked on an invented F1DB release."""
from datetime import date
import json

import pandas as pd
import pytest

from f1db_sample import FUTURE, as_tgz, as_zip, race_row, release_tables, sprint_times
from wearechecking import f1db
from wearechecking.contracts import DataContractError


@pytest.fixture
def serve(monkeypatch):
    requested = []

    def use(content):
        class Response:
            def raise_for_status(self):
                pass
        Response.content = content

        def get(url, timeout):
            requested.append(url)
            return Response()
        monkeypatch.setattr(f1db.requests, "get", get)
        return requested
    return use


def test_release_keeps_its_source_and_detects_edits(serve, tmp_path):
    requested = serve(as_zip(release_tables(range(2010, 2012), races=4)))
    folder = f1db.fetch_archive("2016.5.0", tmp_path)
    manifest = json.loads((folder / "manifest.json").read_text())
    assert requested == ["https://github.com/f1db/f1db/releases/download/v2016.5.0/f1db-csv.zip"]
    assert manifest["version"] == "2016.5.0" and "CC BY 4.0" in manifest["attribution"]
    assert f1db.latest_archive(tmp_path) == f1db.latest_archive(tmp_path, "2016.5.0") == folder
    with pytest.raises(FileNotFoundError):
        f1db.latest_archive(tmp_path, "2016.6.0")
    archive, _ = f1db.open_archive(folder)
    archive.write_bytes(archive.read_bytes() + b"x")
    with pytest.raises(DataContractError, match="changed"):
        f1db.load_archive(folder)


def test_recorded_release_must_match_its_checksum(serve, tmp_path):
    serve(b"not the published file")
    with pytest.raises(DataContractError, match="checksum"):
        f1db.fetch_archive(f1db.DEFAULT_VERSION, tmp_path)
    assert not list(tmp_path.glob("data/f1db/*"))


def test_release_version_cannot_change_the_address(serve, tmp_path):
    requested = serve(b"")
    with pytest.raises(DataContractError, match="version"):
        f1db.fetch_archive("../../other/repo", tmp_path)
    assert requested == []


def test_2027_layout_gives_the_same_tables(serve, tmp_path):
    tables = release_tables(range(2010, 2012), races=4)
    serve(as_zip(tables))
    old = f1db.load_archive(f1db.fetch_archive("2026.1.0", tmp_path))
    requested = serve(as_tgz(tables))
    new = f1db.load_archive(f1db.fetch_archive("2027.1.0", tmp_path))
    assert requested[-1].endswith("v2027.1.0/f1db-csv.tgz")
    for name in ("events", "grid", "qualifying", "practice", "results", "sprints"):
        pd.testing.assert_frame_equal(old[name], new[name])


def test_only_sessions_that_came_first_count_before_qualifying():
    day = date(2024, 6, 30)
    late = dict(sprint_times(day), sprintQualifyingDate="2024-06-29", sprintQualifyingTime="18:00")
    events = f1db._event_frame(pd.DataFrame([
        race_row(2019, 1, day), race_row(2022, 1, day, qualifyingFormat="SPRINT_RACE"),
        race_row(2023, 1, day, sprintQualifyingFormat="SPRINT_SHOOTOUT"),
        race_row(2024, 1, day, timed=True, **sprint_times(day)),
        race_row(2024, 2, day, timed=True, **late)]))
    known = {code: events[f"{code}_before_qualifying"].tolist() for code in ("FP1", "FP2", "SQ")}
    assert known == {"FP1": [True] * 5, "FP2": [True, False, False, False, False],
                     "SQ": [False, False, False, True, False]}
    assert events.start_utc.iloc[3] == pd.Timestamp("2024-06-30T14:00Z") and pd.isna(events.start_utc.iloc[0])


def test_gap_compares_laps_within_the_last_segment_reached():
    laps = pd.DataFrame({"event_id": ["a"] * 4, "q1Millis": [90000, 90450, 91800, None],
                         "q2Millis": [80000, 80800, None, None], "q3Millis": [70000, None, None, None]})
    gap = f1db.best_lap_gap(laps, f1db.SEGMENTS)
    assert gap.iloc[:3].round(6).tolist() == [0.0, 1.0, 2.0]
    assert pd.isna(gap.iloc[3])


def test_renamed_team_and_test_drivers(serve, tmp_path):
    serve(as_zip(release_tables(range(2012, 2014), races=4)))
    data = f1db.load_archive(f1db.fetch_archive("2026.1.0", tmp_path))
    seventh = data["grid"].loc[data["grid"].driver_id.eq("d7")]
    assert seventh.constructor_id.tolist() == ["old-grey"] * 4 + ["new-grey"] * 4
    assert seventh.team_id.nunique() == 1
    future = data["events"].loc[data["events"].season.eq(FUTURE)].iloc[0]
    entries, source = f1db.entry_list(data, future)
    assert source == "season entry list" and len(entries) == 8 and "tester" not in set(entries.driver_id)
