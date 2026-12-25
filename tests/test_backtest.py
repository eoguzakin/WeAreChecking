"""The test season must stay out of every choice. Invented races, except for the published result."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from f1db_sample import release_tables, save_both
from wearechecking import backtest, f1db, racelaps
from wearechecking.contracts import DataContractError
from wearechecking.racelaps import load_data
from wearechecking.winner import (FEATURES, FIRST_FEATURES, FIRST_SELECTED, RULE_CHANGES, SECOND_FEATURES, SELECTED,
                                  SELECTED_THROUGH, Settings, add_outcomes, build_features)


@pytest.fixture
def short_protocol(monkeypatch):
    monkeypatch.setattr(backtest, "FIRST_SCORED_SEASON", 2012)
    monkeypatch.setattr(backtest, "FIRST_REPORTED_SEASON", 2014)
    monkeypatch.setattr(backtest, "CANDIDATES", [Settings(3, 3.0), Settings(3, 30.0)])


def test_test_season_cannot_change_settings_or_development(short_protocol, tmp_path):
    tables = release_tables()
    _, first = backtest.win_benchmark(*save_both(tmp_path / "a", tables), 2016, root=tmp_path)
    results = tables["races-race-results"]
    last = results.year.eq(2016)
    results.loc[last, "driverId"] = results.loc[last, "driverId"].to_numpy()[::-1]
    _, second = backtest.win_benchmark(*save_both(tmp_path / "b", tables), 2016, root=tmp_path)
    for before, stage in first["stages"].items():
        assert stage["development"] == second["stages"][before]["development"]
        assert stage["settings_for_test"] == second["stages"][before]["settings_for_test"]
        assert stage["test"]["model"] != second["stages"][before]["test"]["model"]
        assert stage["test"]["model"]["races"] == 5 and stage["development"]["model"]["races"] == 10
        listed = pd.DataFrame(stage["test"]["races"])
        for name in ("model", "first_model", "baseline"):
            loss = -np.log(listed[f"{name}_probability"]).mean()
            assert loss == pytest.approx(stage["test"][name]["log_loss"], abs=2e-3)
        assert listed.winner.eq(listed.favourite).mean() == stage["test"]["model"]["top_pick"]
    assert first["feature_groups"] == second["feature_groups"]


def test_settings_are_chosen_on_earlier_seasons(short_protocol, monkeypatch):
    seen = []

    def scores(self, columns, settings, season):
        seen.append(season)
        return pd.DataFrame({"log_loss": [2.0 if settings.penalty == 3 else 1.0]})
    monkeypatch.setattr(backtest.Backtest, "scores", scores)
    assert backtest.Backtest(None).choose(["log_grid"], 2016) == Settings(3, 30.0)
    assert set(seen) == {2012, 2013, 2014, 2015}


def test_season_outcomes_cannot_change_its_own_prediction(tmp_path):
    data = load_data(*save_both(tmp_path / "a", release_tables()))
    table, _ = add_outcomes(build_features(data), data["results"])
    columns, settings = ["log_grid", "driver_form"], Settings(3, 3.0)
    first = backtest.predict_season(table, 2015, columns, settings).win_probability
    later = table.season >= 2015
    table.loc[later, "position"] = 9 - table.position[later]
    pd.testing.assert_series_equal(backtest.predict_season(table, 2015, columns, settings).win_probability, first)


def test_development_run_never_reads_the_test_season(short_protocol, tmp_path, monkeypatch):
    seen = []

    def spy(data):
        seen.extend(data[name].event_id.max() for name in ("events", "grid", "qualifying", "practice", "results",
                                                           "race_pace"))
        return build_features(data)
    monkeypatch.setattr(backtest, "build_features", spy)
    folder, report = backtest.win_benchmark(*save_both(tmp_path / "a", release_tables()), 2016,
                                            development_only=True, root=tmp_path)
    assert set(seen) == {"2015-05"}
    assert report["protocol"]["test_season"] is None
    assert all("test" not in stage for stage in report["stages"].values())
    saved = pd.read_csv(folder / "predictions.csv")
    assert set(saved.season) == {2014, 2015} and set(saved.split) == {"development"}


def published(name):
    file = Path(__file__).parents[1] / "docs/evaluation" / name
    return json.loads(file.read_text(encoding="utf-8"))


def test_forecasts_use_the_settings_that_were_tested():
    report = published("win_probability_2.json")
    assert report["protocol"]["clean_test"] is False
    assert report["protocol"]["test_season"] == SELECTED_THROUGH + 1
    assert report["source"]["sha256"] == f1db.KNOWN_SHA256[report["source"]["version"]]
    assert report["laps_source"]["sha256"] == racelaps.KNOWN_SHA256[report["laps_source"]["version"]]
    assert {name: stage["features"] for name, stage in report["stages"].items()} == SECOND_FEATURES
    assert {name: Settings(**stage["settings_for_test"]) for name, stage in report["stages"].items()} == SELECTED
    current = published("race_simulation.json")
    assert current["features"] == FEATURES and current["clean_test"] is False
    assert current["rule_changes"] == sorted(season for season in RULE_CHANGES if season <= 2024)
    assert {name: Settings(**chosen) for name, chosen in current["settings"].items()} == SELECTED


def test_first_model_stays_as_it_was_published():
    first, second = published("win_probability_2026.json"), published("win_probability_2.json")
    assert {name: stage["features"] for name, stage in first["stages"].items()} == FIRST_FEATURES
    assert {name: Settings(**stage["settings_for_test"]) for name, stage in first["stages"].items()} == FIRST_SELECTED
    for name, stage in first["stages"].items():  # The new code gives the first model the same 2026 scores.
        again = second["stages"][name]["test"]
        assert {key: again["first_model"][key] for key in stage["test"]["model"]} == stage["test"]["model"]
        assert {key: again["baseline"][key] for key in stage["test"]["baseline"]} == stage["test"]["baseline"]


def test_reference_methods_use_earlier_seasons_only(tmp_path):
    data = load_data(*save_both(tmp_path / "a", release_tables()))
    table, _ = add_outcomes(build_features(data), data["results"])
    rates = backtest.grid_slot_rates(table, 2015)
    np.testing.assert_allclose(rates.groupby("event_id").win_probability.sum(), 1.0)
    table.loc[table.season >= 2015, "won"] = False
    np.testing.assert_allclose(backtest.grid_slot_rates(table, 2015).win_probability, rates.win_probability)


def test_order_errors_and_paired_comparison():
    frame = pd.DataFrame({"event_id": ["a"] * 4, "position": [1, 2, 3, 4]})
    assert backtest.order_errors(frame, frame.position).position_mae.tolist() == [0.0]
    assert backtest.order_errors(frame, pd.Series([4, 3, 2, 1])).loc["a"].tolist() == [2.0, -1.0, 2 / 3]
    one = pd.DataFrame({"log_loss": [1.0, 2.0]}, index=["a", "b"])
    result = backtest.paired(one, one + 0.5)
    assert result["mean_difference"] == -0.5 and result["races_improved"] == 2
    with pytest.raises(DataContractError, match="same races"):
        backtest.paired(one, one.rename(index={"b": "c"}))
