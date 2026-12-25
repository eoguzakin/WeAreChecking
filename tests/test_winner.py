"""Win probabilities on invented races: information boundary, arithmetic and saved files."""
from copy import deepcopy
from itertools import permutations
import json

import numpy as np
import pandas as pd
import pytest

from f1db_sample import FUTURE, TEAMS, as_zip, lap_zip, release_tables, save_both
from wearechecking import f1db, racelaps
from wearechecking.cli import main
from wearechecking.contracts import DataContractError
from wearechecking.winner import (DISCOUNTED, FEATURES, FIRST_FEATURES, History, Settings, WinModel, _fit, add_outcomes,
                                  build_features, evaluate_forecast, forecast_race, place_probabilities,
                                  save_forecast)


@pytest.fixture(scope="module")
def tables():
    return release_tables()


@pytest.fixture(scope="module")
def archive(tables, tmp_path_factory):
    return racelaps.load_data(*save_both(tmp_path_factory.mktemp("data"), tables))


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
    results.loc[later, "points"] = 99.0
    pace = data["race_pace"]
    pace.loc[pace.event_id.ge("2015-03"), "pace"] = 4.0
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
    weekend, qualifying = (forecast_race(data, 2015, 4, stage) for stage in ("weekend", "qualifying"))
    target = data["grid"].event_id.eq("2015-04")
    data["qualifying"].loc[data["qualifying"].event_id.eq("2015-04"), "gap"] = 4.0
    data["grid"].loc[target, "grid"] = data["grid"].loc[target, "grid"].to_numpy()[::-1]
    pd.testing.assert_frame_equal(chances(forecast_race(data, 2015, 4, "qualifying")), chances(qualifying))
    laps = data["practice"]
    laps.loc[laps.event_id.eq("2015-04"), "gap"] = 4.0
    pd.testing.assert_frame_equal(chances(forecast_race(data, 2015, 4, "weekend")), chances(weekend))


def test_session_after_qualifying_only_counts_before_the_race(data):
    events, laps = data["events"], data["practice"]
    data["practice"] = laps = laps.loc[laps.event_id.eq("2015-03") & laps.session.isin(["FP1", "FP2"])]
    events.loc[events.event_id.eq("2015-03"), "FP2_before_qualifying"] = False
    table = build_features(data, target=(2015, 3))
    rows = table.loc[table.event_id.eq("2015-03")].set_index("driver_id")
    first = laps.loc[laps.session.eq("FP1")].set_index("driver_id").gap
    second = laps.loc[laps.session.eq("FP2")].set_index("driver_id").gap
    for name in ("practice", "best", "last"):
        np.testing.assert_allclose(rows[f"{name}_before_qualifying"], first[rows.index])
    np.testing.assert_allclose(rows.practice_before_race, laps.groupby("driver_id").gap.mean()[rows.index])
    np.testing.assert_allclose(rows.best_before_race, np.minimum(first, second)[rows.index])
    np.testing.assert_allclose(rows.last_before_race, second[rows.index])


def test_replacement_driver_does_not_inherit_history(data):
    for name in ("grid", "qualifying", "practice", "results", "race_pace"):
        rows = data[name].event_id.eq("2015-03") & data[name].driver_id.eq("d1")
        data[name].loc[rows, "driver_id"] = "newcomer"
    table = build_features(data, target=(2015, 3))
    rows = table.loc[table.event_id.eq("2015-03")].set_index("driver_id")
    assert rows.loc["newcomer", "driver_form"] == 0.5
    assert rows.loc["newcomer", "driver_wins"] == pytest.approx(np.log(0.05))
    assert rows.loc["newcomer", "driver_rating"] == 0.0 and rows.loc["newcomer", "driver_race_pace"] == 2.0
    assert rows.loc["newcomer", "season_points"] == pytest.approx(np.log(0.15 / 5))
    for name in ("team_form", "team_rating", "team_race_pace"):
        assert rows.loc["newcomer", name] == rows.loc["d2", name] not in (0.0, 0.5, 2.0)


def test_missing_laps_fall_back_to_earlier_pace(data):
    laps = data["practice"]
    data["practice"] = laps.loc[~(laps.event_id.eq("2015-03") & laps.driver_id.eq("d4"))]
    data["qualifying"].loc[data["qualifying"].event_id.eq("2015-03") & data["qualifying"].driver_id.eq("d4"), "gap"] = np.nan
    table = build_features(data, target=(2015, 3))
    row = table.loc[table.event_id.eq("2015-03") & table.driver_id.eq("d4")].iloc[0]
    assert row.practice_before_race == row.best_before_race == row.qualifying_gap == row.driver_pace > 0


def test_race_history_uses_earlier_races_only(data):
    table = build_features(data).set_index(["event_id", "driver_id"])
    first = data["race_pace"].query("event_id == '2010-01'").set_index("driver_id").pace
    weight = 0.5 ** 0 + 1
    assert (table.loc["2010-01", "driver_race_pace"] == 2.0).all()
    assert table.driver_race_pace["2010-02", "d3"] == pytest.approx((first["d3"] + 2.0) / weight)
    assert table.team_race_pace["2010-02", "d3"] == pytest.approx((min(first["d3"], first["d4"]) + 2.0) / weight)
    results = data["results"].query("event_id == '2010-01'").set_index("driver_id")
    expected = np.log((results.points / results.points.sum() + 0.15) / 4)
    pd.testing.assert_series_equal(table.season_points["2010-02"].sort_index(), expected.sort_index(), check_names=False)
    # A new season starts with no points and with ratings a fifth closer to average.
    assert table.season_points["2011-01"].nunique() == 1


def test_pace_from_before_a_rule_change_counts_half(data):
    table = build_features(data).set_index(["event_id", "driver_id"])
    pace = data["race_pace"].loc[lambda t: t.driver_id.eq("d3")].sort_values("event_id")
    pace = pace.set_index("event_id").pace.clip(upper=5.0)

    def expected(event, trust):
        values = pace[pace.index < event]
        weight = 0.5 ** (np.arange(len(values))[::-1] / 3) * np.where(values.index.str[:4] == event[:4], 1.0, trust)
        return (weight @ values + 2.0) / (weight.sum() + 1)
    for event in ("2014-01", "2014-03"):
        assert table.driver_race_pace[event, "d3"] == pytest.approx(expected(event, 1.0))
        assert table.driver_race_pace_discounted[event, "d3"] == pytest.approx(expected(event, 0.5))
    # Any other season, and every forecast made after the grid is known, uses the plain pace.
    ordinary = table.loc[~table.index.get_level_values(0).str.startswith("2014")]
    for name, discounted in DISCOUNTED.items():
        np.testing.assert_array_equal(ordinary[name], ordinary[discounted])
    assert not set(DISCOUNTED.values()) & set(FEATURES["race"])


def test_ratings_move_toward_the_finishing_order():
    history = History()
    history.start(2020)
    race = pd.DataFrame({"driver_id": list("abcd"), "team_id": list("xxyy"), "position": [1, 2, 3, 4],
                         "classified": [True, True, True, False], "points": [25.0, 18.0, 15.0, 0.0]})
    none = pd.DataFrame(columns=["driver_id", "team_id", "gap"])
    history.add(race, none, none)
    drivers = [history.ratings["driver", d] for d in "abcd"]
    assert drivers == sorted(drivers, reverse=True) and sum(drivers) == pytest.approx(0)
    # The first step is known by hand: first place out of four equals, and so on down the order.
    assert drivers[0] == pytest.approx(0.1 * (1 - 1 / 4)) and drivers[1] == pytest.approx(0.1 * (1 - 1 / 4 - 1 / 3))
    assert history.ratings["team", "x"] == pytest.approx(3 * (drivers[0] + drivers[1]))
    before = dict(history.ratings)
    history.start(2021)
    assert history.ratings["team", "x"] == pytest.approx(0.8 * before["team", "x"]) and not history.points


def test_close_qualifying_makes_the_same_gap_count_more(data):
    rows = data["qualifying"].event_id.eq("2015-03")
    before = build_features(data, target=(2015, 3)).query("event_id == '2015-03'").set_index("driver_id")
    data["qualifying"].loc[rows, "gap"] *= 0.5
    after = build_features(data, target=(2015, 3)).query("event_id == '2015-03'").set_index("driver_id")
    np.testing.assert_allclose(after.qualifying_gap, 0.5 * before.qualifying_gap)
    np.testing.assert_allclose(after.scaled_qualifying_gap, before.scaled_qualifying_gap)


def test_missing_lap_times_are_reported(data):
    assert not any("lap times" in item for item in forecast_race(data, 2015, 3)["limitations"])
    data["race_pace"] = data["race_pace"].loc[data["race_pace"].event_id.ne("2015-02")]
    assert any("do not cover 2015-02" in item for item in forecast_race(data, 2015, 3)["limitations"])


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


def test_podium_order_loss_is_the_chance_of_the_real_podium(data):
    table, _ = add_outcomes(build_features(data), data["results"])
    model = WinModel(["log_grid", "driver_pace"], Settings(3, 3.0)).fit(table.loc[table.season < 2015])
    race = table.loc[table.event_id.eq("2015-03")].sort_values("position").reset_index(drop=True)
    score, chance = model.score(race), 1.0
    for place, k in enumerate(model.sharpness):
        chance *= np.exp(k * score[place]) / np.exp(k * score[place:]).sum()
    shuffled = race.sample(frac=1, random_state=1)
    assert model.podium_order_loss(shuffled) == {"2015-03": pytest.approx(-np.log(chance))}


def test_fit_recovers_known_weights():
    rng = np.random.default_rng(3)
    values, truth, picks = rng.normal(size=(4000 * 6, 2)), np.array([1.2, -0.5]), []
    for race in range(4000):
        rows = np.arange(6) + 6 * race
        picks.append(rows[np.argsort(-(values[rows] @ truth + rng.gumbel(size=6)))])
    np.testing.assert_allclose(_fit(values, picks, 0.0), truth, atol=0.06)
    assert np.abs(_fit(values, picks, 1e5)).max() < 0.1


@pytest.mark.parametrize("features", [*FEATURES.values(), *FIRST_FEATURES.values()])
def test_each_race_sums_to_one_winner_and_three_podium_places(data, features):
    table, _ = add_outcomes(build_features(data), data["results"])
    model = WinModel(features, Settings(3, 3.0)).fit(table.loc[table.season < 2015])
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
    assert "New &lt;Grey&gt;" in page and "<Grey>" not in page
    assert "CC BY 4.0" in page and "CC BY-NC-SA 4.0" in page
    file = folder / "forecast.json"
    file.write_bytes(file.read_bytes().replace(b'"reconstructed"', b'"forecast"'))
    with pytest.raises(DataContractError, match="modified"):
        evaluate_forecast(folder, data)


def test_one_command_downloads_predicts_and_scores(tables, tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('name = "wearechecking"')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(f1db, "KNOWN_SHA256", {})
    monkeypatch.setattr(racelaps, "KNOWN_SHA256", {})

    def get(url, timeout):
        class Response:
            content = lap_zip(tables) if "RaceData" in url else as_zip(tables)

            def raise_for_status(self):
                pass
        return Response()
    monkeypatch.setattr(f1db.requests, "get", get)
    main(["winner", "--year", "2016", "--round", "5", "--evaluate"])
    shown = capsys.readouterr().out
    assert "Downloading F1DB" in shown and "Downloading race lap times" in shown
    assert "Driver D1" in shown and '"winner_log_loss"' in shown
    assert len(list(tmp_path.glob("reports/winner/2016-05-before_race-*/forecast.html"))) == 1
    main(["winner", "--year", "2016", "--round", "5"])
    assert "Downloading" not in capsys.readouterr().out
