"""The race arithmetic against races that are really simulated, and against cases known by hand."""
from itertools import permutations

import numpy as np
import pytest

from f1db_sample import release_tables, save_both
from wearechecking import backtest
from wearechecking.race import race_chances, top_three_chance
from wearechecking.racelaps import load_data
from wearechecking.winner import RaceModel, Settings, WinModel, _lowest, add_outcomes, build_features

SCORE, TEAMS = np.array([2.1, 1.4, 1.0, 0.2, 0.0, -0.9, -1.5]), list("abacbcd")


def test_chances_match_simulated_races():
    rng, races, retirement, team_day = np.random.default_rng(5), 200_000, 0.2, 0.8
    day = rng.standard_normal((races, 4))[:, ["abcd".index(team) for team in TEAMS]]
    time = rng.exponential(size=(races, len(SCORE))) / np.exp(SCORE + team_day * day)
    time[rng.random(time.shape) < retirement] = np.inf
    order = np.argsort(time, axis=1)[:, :3]
    order = order[np.isfinite(np.take_along_axis(time, order, axis=1)).all(axis=1)]
    win, podium = race_chances(SCORE, TEAMS, retirement, team_day)
    np.testing.assert_allclose(np.bincount(order[:, 0], minlength=7) / races, win, atol=0.006)
    np.testing.assert_allclose(np.bincount(order.ravel(), minlength=7) / races, podium, atol=0.012)
    real = (order == [0, 1, 2]).all(axis=1).sum() / races
    assert top_three_chance(SCORE, TEAMS, retirement, team_day) == pytest.approx(real, abs=0.003)


def test_every_possible_top_three_adds_up():
    wins, podiums, total = np.zeros(7), np.zeros(7), 0.0
    for order in permutations(range(7), 3):
        rows = [*order, *(car for car in range(7) if car not in order)]
        chance = top_three_chance(SCORE[rows], [TEAMS[car] for car in rows], 0.15)
        wins[order[0]] += chance
        podiums[list(order)] += chance
        total += chance
    win, podium = race_chances(SCORE, TEAMS, 0.15)
    # Fewer than three of seven cars finish in about one race in a thousand. Those have no full podium.
    assert 0.995 < total < 1
    np.testing.assert_allclose(wins, win, atol=0.004)
    np.testing.assert_allclose(podiums, podium, atol=0.004)


def test_without_retirements_and_team_days_it_is_the_plain_formula():
    win, podium = race_chances(SCORE, TEAMS, 0.0, team_day=0.0)
    np.testing.assert_allclose(win, np.exp(SCORE) / np.exp(SCORE).sum(), atol=1e-4)
    assert podium.sum() == pytest.approx(3, abs=1e-3)
    chance = np.prod([np.exp(SCORE[i]) / np.exp(SCORE[i:]).sum() for i in range(3)])
    assert top_three_chance(SCORE, TEAMS, 0.0, team_day=0.0) == pytest.approx(chance, abs=1e-4)


def test_search_finds_the_minimum():
    assert _lowest(lambda k: np.log(k / 1.7) ** 2, 0.2, 5.0) == pytest.approx(1.7, rel=0.02)


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    data = load_data(*save_both(tmp_path_factory.mktemp("data"), release_tables()))
    return add_outcomes(build_features(data), data["results"])[0]


def test_race_model_keeps_winning_chances_and_uses_recent_retirements(table):
    table = table.copy()
    table.loc[table.season.eq(2010), "classified"] = False
    late = table.season.eq(2014) & table.position.eq(8)
    table.loc[late, "classified"] = False
    train, race = table.loc[table.season < 2015], table.loc[table.event_id.eq("2015-03")]
    columns, settings = ["log_grid", "driver_pace"], Settings(3, 3.0)
    old, new = WinModel(columns, settings).fit(train), RaceModel(columns, settings).fit(train)
    assert new.retirement == pytest.approx(late.sum() / train.season.ge(2012).sum())
    first, second = old.predict(race), new.predict(race)
    np.testing.assert_array_equal(first.win_probability, second.win_probability)
    assert first.predicted_position.tolist() == second.predicted_position.tolist()
    assert not np.allclose(first.podium_probability, second.podium_probability)
    podium = race.sort_values("position").reset_index(drop=True)
    chance = top_three_chance(new.race_sharpness * new.score(podium), podium.team_id.to_numpy(), new.retirement)
    assert new.podium_order_loss(race) == {"2015-03": pytest.approx(-np.log(chance))}


def test_benchmark_drops_later_seasons_first(tmp_path, monkeypatch):
    monkeypatch.setattr(backtest, "RACE_PERIODS", [(2013, 2013), (2014, 2015)])
    seen = []

    def spy(data, *args, **kwargs):
        seen.extend(data[name].event_id.max() for name in ("events", "grid", "qualifying", "practice", "results",
                                                           "race_pace"))
        assert data["practice_pace"].empty
        return build_features(data, *args, **kwargs)
    monkeypatch.setattr(backtest, "build_features", spy)
    _, report = backtest.race_benchmark(*save_both(tmp_path / "a", release_tables()), root=tmp_path)
    first = "rule-change seasons, rounds 1-5"
    assert all(periods.pop(first)["model"]["races"] == 5 for periods in report["stages"].values())  # 2014 only.
    assert set(seen) == {"2015-05"} and set(report["stages"]) == {"weekend", "qualifying", "race"}
    for periods in report["stages"].values():
        assert {name: part["model"]["races"] for name, part in periods.items()} == {
            "2013-2013": 5, "2014-2015": 10, "2013-2015": 15}
