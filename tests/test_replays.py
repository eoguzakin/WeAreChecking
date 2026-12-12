"""Synthetic regression checks for the historical replay path."""
import pandas as pd
import pytest
from scripts.replay_2026 import cutoffs, prior_history
from scripts.project_results import finish, read_rows


def test_target_outcomes_never_enter_form():
    base = pd.DataFrame({"start_utc": pd.to_datetime(["2025-12-01", "2026-03-09"], utc=True)})
    calendar = {1: {"sessions": {"Practice 1": "2026-03-06T01:30Z"}}}
    # Access to even one field of the target outcome would fail.
    history = prior_history(base, {1: None}, calendar, 1)
    assert history.start_utc.tolist() == [pd.Timestamp("2025-12-01", tz="UTC")]


def test_sprint_boundaries():
    sessions = {"Practice 1": "2026-03-13T03:30Z", "Sprint Qualifying": "2026-03-13T07:30Z",
                "Sprint": "2026-03-14T03:00Z", "Qualifying": "2026-03-14T07:00Z",
                "Race": "2026-03-15T07:00Z"}
    a, b, c, d = cutoffs({"sessions": sessions})
    fp, sq, sprint, q, gp = map(pd.Timestamp, sessions.values())
    assert a < fp < b < sq < sprint < c < q < d < gp


@pytest.mark.parametrize("position,detail,expected", [
    ("NC", "DNS", (None, "DNS")), ("NC", "DNF", (None, "DNF")),
    ("DSQ", "", (None, "DSQ")), ("NC", "+15 laps", (None, "NC")),
    ("16", "DNF", (16, "DNF")), ("4", "DSQ", (None, "DSQ"))])
def test_official_status(position, detail, expected):
    assert finish(position, detail) == expected


def test_crosswalk_requires_surname_and_code():
    html = ("<tbody><tr><td>1</td><td>5</td><td>Example Test XYZ</td>"
            "<td>Team</td><td>42</td><td>1:00</td><td>25</td></tr></tbody>")
    driver = dict(code="XYZ", familyName="Test", givenName="Example", driverId="test_id")
    assert read_rows(html, [driver])[0]["id"] == "test_id"
    with pytest.raises(ValueError, match="identity"):
        read_rows(html, [dict(driver, familyName="Another")])
