"""Chronological test of win probabilities. Every season is predicted from earlier seasons only."""
from dataclasses import asdict
from datetime import datetime, timezone
import json
import uuid

import numpy as np
import pandas as pd

from .contracts import DataContractError
from .f1db import ATTRIBUTION
from .paths import prepare_dirs
from .practicelaps import ATTRIBUTION as PRACTICE_ATTRIBUTION
from .racelaps import ATTRIBUTION as LAPS_ATTRIBUTION, load_data
from .winner import (EXPECTED_PACE_INPUTS, FEATURES, FIRST_FEATURES, FIRST_SELECTED, FIRST_TRAINING_SEASON,
                     PRACTICE_SURPRISES, RULE_CHANGES,
                     SECOND_FEATURES, SEEN_THROUGH, SELECTED, RaceModel, Settings, WinModel, add_outcomes,
                     build_features, source_record)

# The first model did best with three places at every cutoff, so only the penalty is chosen.
CANDIDATES = [Settings(3, penalty) for penalty in (10.0, 30.0, 100.0, 300.0)]
FIRST_SCORED_SEASON = 2014  # Four training seasons come first.
FIRST_REPORTED_SEASON = 2018  # Four scored seasons come first, so settings are chosen on them.
# Same cutoff, simplest useful inputs. The grid model beat raw win rates per grid slot in development.
BASELINES = {
    "weekend": ["driver_form", "team_form"],
    "qualifying": ["driver_form", "team_form", "practice_before_qualifying"],
    "race": ["log_grid", "pole"],
}
BASELINE_SETTINGS = Settings(places=1, penalty=1.0)
BINS = [0, 0.01, 0.05, 0.1, 0.2, 0.4, 0.6, 0.8, 1.0]
# The race model was designed on these seasons, and 2025 and later were never scored with it.
RACE_PERIODS = [(2014, 2017), (2018, 2024)]
PRACTICE_PACE_PERIOD = (2019, 2024)  # One season with tyre data comes first.
METRICS = ["log_loss", "podium_order_log_loss", "podium_brier", "position_mae"]


def predict_season(table, season, columns, settings, kind=WinModel):
    train = table.loc[table.season.between(FIRST_TRAINING_SEASON, season - 1)]
    test = table.loc[table.season.eq(season)].reset_index(drop=True)
    if train.empty or test.empty:
        raise DataContractError(f"Season {season} needs both earlier races and its own races.")
    model = kind(columns, settings).fit(train)
    prediction = model.predict(test).join(test[["season", "sprint_weekend", "won", "podium", "position"]])
    return prediction.assign(podium_order_loss=prediction.event_id.map(model.podium_order_loss(test)))


def grid_slot_rates(table, season):
    """Share of earlier races won from each grid slot, lightly smoothed and rescaled per race."""
    train = table.loc[table.season.between(FIRST_TRAINING_SEASON, season - 1)]
    test = table.loc[table.season.eq(season)].reset_index(drop=True)
    slots = pd.Index(range(1, int(table.grid.max()) + 1))
    count = train.groupby("grid").won.agg(["sum", "size"]).reindex(slots, fill_value=0)
    rate = (count["sum"] + 0.3 / slots) / (count["size"] + 1)
    out = test[["event_id", "driver_id", "season", "sprint_weekend", "won", "podium", "position"]].copy()
    out["win_probability"] = test.grid.map(rate)
    out["win_probability"] /= out.groupby("event_id").win_probability.transform("sum")
    return out


def order_errors(frame, predicted):
    """Position error against the official order, for entries that have a final position."""
    known = frame.loc[frame.position.notna()].assign(predicted=predicted)
    known["predicted"] = known.groupby("event_id").predicted.rank(method="first")
    known["actual"] = known.groupby("event_id").position.rank(method="first")
    groups = known.groupby("event_id")
    return pd.DataFrame({
        "position_mae": (known.predicted - known.actual).abs().groupby(known.event_id).mean(),
        "spearman": groups[["predicted", "actual"]].apply(lambda race: race.predicted.corr(race.actual)),
        "top3_overlap": (known.predicted.le(3) & known.actual.le(3)).groupby(known.event_id).sum() / 3})


def race_scores(prediction):
    winner = prediction.loc[prediction.won].set_index("event_id").win_probability
    groups = prediction.groupby("event_id")
    scores = pd.DataFrame({
        "log_loss": -np.log(winner),
        "brier": ((prediction.win_probability - prediction.won) ** 2).groupby(prediction.event_id).sum(),
        "top_pick": prediction.loc[groups.win_probability.idxmax()].set_index("event_id").won.astype(float),
        "winner_probability": winner,
        "season": groups.season.first(), "sprint_weekend": groups.sprint_weekend.first()})
    if "podium_probability" in prediction:
        scores["podium_brier"] = ((prediction.podium_probability - prediction.podium) ** 2
                                  ).groupby(prediction.event_id).mean()
        scores["podium_order_log_loss"] = groups.podium_order_loss.first()
    if "predicted_position" in prediction:
        scores = scores.join(order_errors(prediction, prediction.predicted_position))
    return scores


def summary(scores):
    return {"races": len(scores), **{
        name: round(float(scores[name].mean()), 4)
        for name in scores.columns.difference(["season", "sprint_weekend"], sort=False)}}


def paired(model, baseline, metric="log_loss"):
    """Mean difference per race, with a race-level bootstrap interval. Negative favours the model."""
    difference = (model[metric] - baseline[metric]).to_numpy()
    if np.isnan(difference).any():
        raise DataContractError("The compared methods must cover the same races.")
    rng = np.random.default_rng(42)
    means = rng.choice(difference, size=(4000, len(difference)), replace=True).mean(axis=1)
    return {"metric": metric, "races": len(difference), "mean_difference": round(float(difference.mean()), 4),
            "bootstrap_95_interval": np.quantile(means, [0.025, 0.975]).round(4).tolist(),
            "races_improved": int((difference < 0).sum())}


def calibration(prediction):
    groups = prediction.groupby(pd.cut(prediction.win_probability, BINS, include_lowest=True), observed=True)
    return [{"from": max(float(bin.left), 0.0), "to": float(bin.right), "drivers": len(group),
             "mean_probability": round(float(group.win_probability.mean()), 4),
             "win_rate": round(float(group.won.mean()), 4)} for bin, group in groups]


def by_race(frames):
    """Each race's winner, the chance every method gave that driver, and the model's favourite."""
    model = frames["model"]
    won = model.loc[model.won].set_index("event_id")
    favourite = model.loc[model.groupby("event_id").win_probability.idxmax()].set_index("event_id")
    chances = {f"{name}_probability": frame.loc[frame.won].set_index("event_id").win_probability.round(4)
               for name, frame in frames.items()}
    return pd.DataFrame({
        "winner": won.driver_id, **chances, "favourite": favourite.driver_id,
        "favourite_probability": favourite.win_probability.round(4)}).reset_index().to_dict("records")


def _compare(frames):
    scores = {name: race_scores(frame) for name, frame in frames.items()}
    model = scores["model"]
    groups = {"standard": ~model.sprint_weekend, "sprint": model.sprint_weekend}

    def means(rows):
        return {name: round(float(part.log_loss[rows].mean()), 4) for name, part in scores.items()}
    return {
        **{name: summary(part) for name, part in scores.items()},
        "model_minus": {name: {metric: paired(model, scores[name], metric) for metric in METRICS}
                        for name in ("first_model", "baseline")},
        "log_loss_by_season": {str(season): means(model.season == season) for season in sorted(model.season.unique())},
        "log_loss_by_weekend_format": {name: {"races": int(rows.sum()), **means(rows)}
                                       for name, rows in groups.items() if rows.any()},
        "calibration": calibration(frames["model"])}


class Backtest:
    """Scores each input set, setting and season once, so later selections can reuse them."""

    def __init__(self, table):
        self.table, self.known = table, {}

    def scores(self, columns, settings, season):
        key = (tuple(columns), settings, season)
        if key not in self.known:
            self.known[key] = race_scores(predict_season(self.table, season, columns, settings))
        return self.known[key]

    def choose(self, columns, season):
        """Lowest mean winner log loss over earlier seasons, each predicted without seeing itself."""
        def loss(settings):
            races = [self.scores(columns, settings, past).log_loss for past in range(FIRST_SCORED_SEASON, season)]
            return float(pd.concat(races).mean())
        return min(CANDIDATES, key=loss)

    def evaluate(self, before, seasons):
        """The model picks its penalty on earlier seasons. The first model keeps its published settings."""
        chosen = {season: self.choose(SECOND_FEATURES[before], season) for season in seasons}
        methods = {"model": (SECOND_FEATURES[before], chosen),
                   "first_model": (FIRST_FEATURES[before], dict.fromkeys(seasons, FIRST_SELECTED[before])),
                   "baseline": (BASELINES[before], dict.fromkeys(seasons, BASELINE_SETTINGS))}
        frames = {name: pd.concat([predict_season(self.table, season, columns, settings[season])
                                   for season in seasons], ignore_index=True)
                  for name, (columns, settings) in methods.items()}
        model = frames["model"]
        report = {"settings_by_season": {str(s): asdict(chosen[s]) for s in seasons}, **_compare(frames)}
        if len(seasons) == 1:
            report["races"] = by_race(frames)
        if before == "race":
            known = self.table.loc[self.table.season.isin(seasons)]
            errors = {"model": race_scores(model), "starting_grid": order_errors(known, known.grid),
                      "qualifying_order": order_errors(known, known.qualifying_position)}
            names = ["position_mae", "spearman", "top3_overlap"]
            report["finishing_order"] = {
                **{name: summary(frame[names]) for name, frame in errors.items()},
                "model_minus_grid": paired(errors["model"], errors["starting_grid"], "position_mae"),
                "model_minus_qualifying": paired(errors["model"], errors["qualifying_order"], "position_mae")}
            slots = pd.concat([grid_slot_rates(self.table, s) for s in seasons], ignore_index=True)
            report["grid_slot_win_rates"] = summary(race_scores(slots))
        return report, model

    def feature_groups(self, seasons, settings):
        """Add inputs one group at a time and score the same races."""
        steps = [("starting grid", ["log_grid", "grid", "pole"]),
                 ("qualifying gaps", ["qualifying_gap", "scaled_qualifying_gap"]),
                 ("qualifying pace in earlier races", ["driver_pace", "team_pace"]),
                 ("race pace in earlier races", ["driver_race_pace", "team_race_pace",
                                                 "driver_race_pace_long", "team_race_pace_long"]),
                 ("ratings and points", ["driver_rating", "team_rating", "season_points"]),
                 ("practice", ["practice_before_race", "best_before_race", "last_before_race"])]
        columns, rows, previous = [], [], None
        for name, added in steps:
            columns = columns + added
            scores = pd.concat([self.scores(columns, settings, season) for season in seasons])
            rows.append({"added": name, "inputs": added, "log_loss": round(float(scores.log_loss.mean()), 4),
                         "position_mae": round(float(scores.position_mae.mean()), 4),
                         **({"change": paired(scores, previous)} if previous is not None else {})})
            previous = scores
        return rows


def _save(report, name, root):
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    folder = prepare_dirs(root) / "reports" / name / token
    folder.mkdir(parents=True)
    (folder / "benchmark.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    return folder


def race_benchmark(archive, laps, root=None):
    """The current model against the second one, and against itself without one part at a time.

    Later seasons are dropped before anything is computed.
    """
    data = load_data(archive, laps)
    last = RACE_PERIODS[-1][1]
    for name in ("events", "grid", "qualifying", "practice", "results", "race_pace", "practice_pace"):
        data[name] = data[name].loc[data[name].event_id.str[:4].astype(int) <= last]
    table, _ = add_outcomes(build_features(data), data["results"])
    stages = {}
    for before in FEATURES:
        def scores(columns, kind):
            return pd.concat([race_scores(predict_season(table, season, columns, SELECTED[before], kind))
                              for first, end in RACE_PERIODS for season in range(first, end + 1)])
        model = scores(FEATURES[before], RaceModel)
        practice = [name for name in FEATURES[before] if name in PRACTICE_SURPRISES]
        others = {"without_discount": scores(SECOND_FEATURES[before] + practice, RaceModel),
                  "second_model": scores(SECOND_FEATURES[before], WinModel)}
        if practice:
            others["without_practice_pace"] = scores(EXPECTED_PACE_INPUTS, RaceModel)

        def compare(rows):
            return {"model": summary(model[rows]), **{name: summary(other[rows]) for name, other in others.items()},
                    "model_minus": {name: {metric: paired(model[rows], other[rows], metric) for metric in METRICS}
                                    for name, other in others.items()}}
        stages[before] = {}
        for first, end in [*RACE_PERIODS, (RACE_PERIODS[0][0], last), PRACTICE_PACE_PERIOD]:
            rows = model.season.between(first, end)
            if rows.any():
                stages[before][f"{first}-{end}"] = compare(rows)
        first_races = model.index.str[-2:].astype(int) <= 5
        stages[before]["rule-change seasons, rounds 1-5"] = compare(model.season.isin(RULE_CHANGES) & first_races)
    report = {
        "schema_version": 1, "status": "under active development", "mode": "reconstructed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": source_record(data["manifest"]), "laps_source": source_record(data["laps_manifest"]),
        "attribution": f"{ATTRIBUTION} {LAPS_ATTRIBUTION} {PRACTICE_ATTRIBUTION}", "clean_test": False,
        "training": f"every season from {FIRST_TRAINING_SEASON} to the one before the predicted season",
        "rule_changes": sorted(season for season in RULE_CHANGES if season <= last),
        "features": FEATURES, "settings": {name: asdict(chosen) for name, chosen in SELECTED.items()},
        "stages": stages}
    return _save(report, "race-benchmarks", root), report


def win_benchmark(archive, laps, test_season=2026, development_only=False, root=None):
    """Report earlier seasons first. Settings for the test season are chosen before it."""
    if test_season <= FIRST_REPORTED_SEASON:
        raise DataContractError(f"The test season must be after {FIRST_REPORTED_SEASON}.")
    data = load_data(archive, laps)
    last = test_season - 1 if development_only else test_season
    for name in ("events", "grid", "qualifying", "practice", "results", "race_pace", "practice_pace"):
        season = data[name].event_id.str[:4].astype(int)
        data[name] = data[name].loc[season <= last]
    table, excluded = add_outcomes(build_features(data), data["results"])
    table = table.loc[table.season >= FIRST_TRAINING_SEASON].merge(
        data["qualifying"][["event_id", "driver_id", "qualifying_position"]],
        on=["event_id", "driver_id"], how="left", validate="one_to_one")
    # Drivers without a qualifying classification go last, in grid order.
    table["qualifying_position"] = table.qualifying_position.fillna(100 + table.grid)
    development = list(range(FIRST_REPORTED_SEASON, test_season))
    backtest = Backtest(table)
    stages, predictions = {}, []
    for before in SECOND_FEATURES:
        stage = {"features": SECOND_FEATURES[before], "first_model_features": FIRST_FEATURES[before],
                 "first_model_settings": asdict(FIRST_SELECTED[before]), "baseline_features": BASELINES[before]}
        stage["development"], rows = backtest.evaluate(before, development)
        predictions.append(rows.assign(stage=before, split="development"))
        stage["settings_for_test"] = asdict(backtest.choose(SECOND_FEATURES[before], test_season))
        if not development_only:
            stage["test"], rows = backtest.evaluate(before, [test_season])
            predictions.append(rows.assign(stage=before, split="test"))
        stages[before] = stage
    settings = Settings(**stages["race"]["settings_for_test"])
    report = {
        "schema_version": 2, "status": "under active development", "mode": "reconstructed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": source_record(data["manifest"]), "laps_source": source_record(data["laps_manifest"]),
        "attribution": f"{ATTRIBUTION} {LAPS_ATTRIBUTION}",
        "protocol": {
            "target": "official Grand Prix winner; podium and finishing order are secondary",
            "training": f"every season from {FIRST_TRAINING_SEASON} to the one before the predicted season",
            "within_season": "weights stay fixed; driver and team history updates after each race",
            "first_model": "inputs and settings as published in win_probability_2026.json",
            "selection": f"lowest mean winner log loss over seasons {FIRST_SCORED_SEASON} to the one before",
            "candidates": [asdict(c) for c in CANDIDATES], "baseline_settings": asdict(BASELINE_SETTINGS),
            "development_seasons": [development[0], development[-1]],
            "test_season": None if development_only else test_season,
            "clean_test": not development_only and test_season > SEEN_THROUGH},
        "stages": stages, "feature_groups": backtest.feature_groups(development, settings),
        "excluded_events": [e for e in excluded if int(e["event_id"][:4]) >= FIRST_TRAINING_SEASON],
        "limitations": [
            "Inputs were designed on development seasons, so those scores are optimistic.",
            "An input was removed after the model had been scored on 2026, so 2026 is not a clean test.",
            "Classifications are today's and can include corrections made after the next race.",
            "Rosters before qualifying are taken from the later starting grid.",
            "The bootstrap treats races as independent; form carries over between races.",
            "No weather, tyre, upgrade, injury or team-order information."]}
    folder = _save(report, "win-benchmarks", root)
    pd.concat(predictions, ignore_index=True).to_csv(folder / "predictions.csv", index=False)
    return folder, report
