"""Win probabilities on invented races: information boundary, arithmetic and saved files."""
from copy import deepcopy
from itertools import permutations
import json

import numpy as np
import pandas as pd
import pytest

from f1db_sample import FUTURE, TEAMS, as_zip, release_tables
from wearechecking import f1db
from wearechecking.cli import main
from wearechecking.contracts import DataContractError
from wearechecking.winner import (FEATURES, Settings, WinModel, _fit, add_outcomes, build_features,
                                  evaluate_forecast, forecast_race, place_probabilities, save_forecast)


@pytest.fixture(scope="module")
def release():
    return as_zip(release_tables())


@pytest.fixture(scope="module")
def archive(release, tmp_path_factory):
    folder = tmp_path_factory.mktemp("f1db")
    (folder / "f1db-csv.zip").write_bytes(release)
    (folder / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "status": "complete", "source": "F1DB", "version": "synthetic", "url": "none",
        "observed_at": "2026-01-01T00:00:00Z", "archive": "f1db-csv.zip",
        "sha256": f1db.sha256(release).hexdigest()}))
    return f1db.load_archive(folder)


@pytest.fixture
def data(archive):
    return deepcopy(archive)


def chances(report):
    return pd.DataFrame(report["ranking"]).set_index("driver_id")[["win_probability", "podium_probability"]]


@pytest.mark.parametrize("before", FEATURES)
def test_target_and_later_outcomes_cannot_change_a_forecast(data, before):
    first = forecast_race(data, 2015, 3, before)
    results = data["results"]
    later = results.event_id.ge("2015-03")
    results.loc[later, "position"] = results.loc[later].groupby("event_id").position.transform(lambda p: p[::-1].values)
    results.loc[later, "classified"] = False
    for name in ("grid", "qualifying", "practice"):
        data[name] = data[name].loc[data[name].event_id.le("2015-03")]
    assert forecast_race(data, 2015, 3, before) == first


def test_earlier_races_this_season_update_history_but_not_weights(data):
    first = forecast_race(data, 2015, 3)
    results = data["results"]
    recent = results.event_id.eq("2015-02")
    results.loc[recent, "position"] = results.loc[recent, "position"].to_numpy()[::-1]
    second = forecast_race(data, 2015, 3)
    assert second["model"] == first["model"] and second["model"]["trained_seasons"] == [2010, 2014]
    assert not np.allclose(chances(second), chances(first))


def test_stage_only_sees_its_own_inputs(data):
    weekend, qualifying = (forecast_race(data, 2015, 3, stage) for stage in ("weekend", "qualifying"))
    target = data["grid"].event_id.eq("2015-03")
    data["qualifying"].loc[data["qualifying"].event_id.eq("2015-03"), "gap"] = 4.0
    data["grid"].loc[target, "grid"] = data["grid"].loc[target, "grid"].to_numpy()[::-1]
    pd.testing.assert_frame_equal(chances(forecast_race(data, 2015, 3, "qualifying")), chances(qualifying))
    laps = data["practice"]
    laps.loc[laps.event_id.eq("2015-03"), "gap"] = 4.0
    pd.testing.assert_frame_equal(chances(forecast_race(data, 2015, 3, "weekend")), chances(weekend))


def test_session_after_qualifying_only_counts_before_the_race(data):
    events, laps = data["events"], data["practice"]
    data["practice"] = laps = laps.loc[laps.event_id.eq("2015-03") & laps.session.isin(["FP1", "FP2"])]
    events.loc[events.event_id.eq("2015-03"), "FP2_before_qualifying"] = False
    table = build_features(data, target=(2015, 3))
    rows = table.loc[table.event_id.eq("2015-03")].set_index("driver_id")
    first = laps.loc[laps.session.eq("FP1")].set_index("driver_id").gap
    np.testing.assert_allclose(rows.practice_before_qualifying, first[rows.index])
    np.testing.assert_allclose(rows.practice_before_race, laps.groupby("driver_id").gap.mean()[rows.index])


def test_replacement_driver_does_not_inherit_history(data):
    for name in ("grid", "qualifying", "practice", "results"):
        rows = data[name].event_id.eq("2015-03") & data[name].driver_id.eq("d1")
        data[name].loc[rows, "driver_id"] = "newcomer"
    table = build_features(data, target=(2015, 3))
    rows = table.loc[table.event_id.eq("2015-03")].set_index("driver_id")
    assert rows.loc["newcomer", "driver_form"] == 0.5
    assert rows.loc["newcomer", "driver_wins"] == pytest.approx(np.log(0.05))
    assert rows.loc["newcomer", "team_form"] == rows.loc["d2", "team_form"] != 0.5


def test_missing_laps_fall_back_to_earlier_pace(data):
    laps = data["practice"]
    data["practice"] = laps.loc[~(laps.event_id.eq("2015-03") & laps.driver_id.eq("d4"))]
    data["qualifying"].loc[data["qualifying"].event_id.eq("2015-03") & data["qualifying"].driver_id.eq("d4"), "gap"] = np.nan
    table = build_features(data, target=(2015, 3))
    row = table.loc[table.event_id.eq("2015-03") & table.driver_id.eq("d4")].iloc[0]
    assert row.practice_before_race == row.qualifying_gap == row.driver_pace > 0


def test_retired_leader_is_not_a_winner_and_bad_races_are_reported(data):
    results = data["results"]
    leader = results.event_id.eq("2011-02") & results.position.eq(1)
    results.loc[leader, "classified"] = False
    features = build_features(data)
    history = features.loc[features.driver_id.eq(results.driver_id[leader].iloc[0])].set_index("event_id").driver_wins
    assert history["2011-03"] < history["2011-02"]
    table, excluded = add_outcomes(features, results)
    assert [item["event_id"] for item in excluded] == ["2011-02"]
    assert table.groupby("event_id").won.sum().eq(1).all()


def test_place_probabilities_match_every_possible_podium():
    score, sharpness = np.array([1.3, 0.4, 0.0, -0.7, -2.0]), [1.4, 0.9, 0.6]
    win, podium = np.zeros(5), np.zeros(5)
    for order in permutations(range(5), 3):
        chance, left = 1.0, list(range(5))
        for driver, k in zip(order, sharpness):
            chance *= np.exp(k * score[driver]) / np.exp(k * score[left]).sum()
            left.remove(driver)
        win[order[0]] += chance
        podium[list(order)] += chance
    actual = place_probabilities(score, sharpness)
    np.testing.assert_allclose(actual[0], win)
    np.testing.assert_allclose(actual[1], podium)


def test_fit_recovers_known_weights():
    rng = np.random.default_rng(3)
    values, truth, picks = rng.normal(size=(4000 * 6, 2)), np.array([1.2, -0.5]), []
    for race in range(4000):
        rows = np.arange(6) + 6 * race
        picks.append(rows[np.argsort(-(values[rows] @ truth + rng.gumbel(size=6)))])
    np.testing.assert_allclose(_fit(values, picks, 0.0), truth, atol=0.06)
    assert np.abs(_fit(values, picks, 1e5)).max() < 0.1


@pytest.mark.parametrize("before", FEATURES)
def test_each_race_sums_to_one_winner_and_three_podium_places(data, before):
    table, _ = add_outcomes(build_features(data), data["results"])
    model = WinModel(FEATURES[before], Settings(3, 3.0)).fit(table.loc[table.season < 2015])
    prediction = model.predict(table.loc[table.season >= 2015])
    totals = prediction.groupby("event_id")[["win_probability", "podium_probability"]].sum()
    np.testing.assert_allclose(totals, np.tile([1.0, 3.0], (len(totals), 1)))
    assert prediction.podium_probability.between(prediction.win_probability, 1 + 1e-12).all()
    for _, race in prediction.groupby("event_id"):
        assert sorted(race.predicted_position) == list(range(1, 9))
        assert race.sort_values("predicted_position").win_probability.is_monotonic_decreasing


def test_race_that_has_not_happened_uses_the_entry_list(data):
    report = forecast_race(data, FUTURE, 1, "weekend")
    assert report["mode"] == "forecast" and report["entry_source"] == "season entry list"
    assert {row["driver_id"] for row in report["ranking"]} == set(TEAMS)
    with pytest.raises(DataContractError, match="starting grid is not"):
        forecast_race(data, FUTURE, 1, "race")
    with pytest.raises(DataContractError, match="Practice results are not"):
        forecast_race(data, FUTURE, 1, "qualifying")
    with pytest.raises(DataContractError, match="no race"):
        forecast_race(data, 2015, 99)
    assert forecast_race(data, 2015, 3)["mode"] == "reconstructed"


def test_saved_forecast_is_scored_only_if_unchanged(data, tmp_path):
    report = forecast_race(data, 2015, 3)
    folder = save_forecast(report, tmp_path)
    outcome = evaluate_forecast(folder, data)
    winner = data["results"].query("event_id == '2015-03' and position == 1").driver_id.iloc[0]
    assert outcome["winner"] == data["driver_names"][winner]
    assert outcome["winner_probability"] == round(float(chances(report).win_probability[winner]), 4)
    page = (folder / "forecast.html").read_text(encoding="utf-8")
    assert "New &lt;Grey&gt;" in page and "<Grey>" not in page and "CC BY 4.0" in page
    file = folder / "forecast.json"
    file.write_bytes(file.read_bytes().replace(b'"reconstructed"', b'"forecast"'))
    with pytest.raises(DataContractError, match="modified"):
        evaluate_forecast(folder, data)


def test_one_command_downloads_predicts_and_scores(release, tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('name = "wearechecking"')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(f1db, "KNOWN_SHA256", {})

    class Response:
        content = release

        def raise_for_status(self):
            pass
    monkeypatch.setattr(f1db.requests, "get", lambda url, timeout: Response())
    main(["winner", "--year", "2016", "--round", "5", "--evaluate"])
    shown = capsys.readouterr().out
    assert "Downloading F1DB" in shown and "Driver D1" in shown and '"winner_log_loss"' in shown
    assert len(list(tmp_path.glob("reports/winner/2016-05-before_race-*/forecast.html"))) == 1
