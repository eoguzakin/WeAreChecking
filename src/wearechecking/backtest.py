"""Chronological test of win probabilities. Every season is predicted from earlier seasons only."""
from dataclasses import asdict
from datetime import datetime, timezone
import json
import uuid

import numpy as np
import pandas as pd

from .contracts import DataContractError
from .f1db import ATTRIBUTION, load_archive
from .paths import prepare_dirs
from .winner import FEATURES, FIRST_TRAINING_SEASON, Settings, WinModel, add_outcomes, build_features

CANDIDATES = [Settings(places, penalty) for places in (1, 3, 10) for penalty in (3.0, 10.0, 30.0)]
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


def predict_season(table, season, columns, settings):
    train = table.loc[table.season.between(FIRST_TRAINING_SEASON, season - 1)]
    test = table.loc[table.season.eq(season)].reset_index(drop=True)
    if train.empty or test.empty:
        raise DataContractError(f"Season {season} needs both earlier races and its own races.")
    prediction = WinModel(columns, settings).fit(train).predict(test)
    return prediction.join(test[["season", "sprint_weekend", "won", "podium", "position"]])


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


def by_race(model, baseline):
    """Each race's winner, the chance both methods gave that driver, and the model's favourite."""
    won = model.loc[model.won].set_index("event_id")
    favourite = model.loc[model.groupby("event_id").win_probability.idxmax()].set_index("event_id")
    return pd.DataFrame({
        "winner": won.driver_id, "winner_probability": won.win_probability.round(4),
        "baseline_probability": baseline.loc[baseline.won].set_index("event_id").win_probability.round(4),
        "favourite": favourite.driver_id, "favourite_probability": favourite.win_probability.round(4),
    }).reset_index().to_dict("records")


def _compare(model, baseline):
    scores, reference = race_scores(model), race_scores(baseline)
    groups = {"standard": ~scores.sprint_weekend, "sprint": scores.sprint_weekend}
    return {
        "model": summary(scores), "baseline": summary(reference),
        "log_loss_difference": paired(scores, reference),
        "podium_brier_difference": paired(scores, reference, "podium_brier"),
        "log_loss_by_season": {str(season): {"model": round(float(part.log_loss.mean()), 4),
                                             "baseline": round(float(reference.log_loss[part.index].mean()), 4)}
                               for season, part in scores.groupby("season")},
        "log_loss_by_weekend_format": {name: {"races": int(rows.sum()),
                                              "model": round(float(scores.log_loss[rows].mean()), 4),
                                              "baseline": round(float(reference.log_loss[rows].mean()), 4)}
                                       for name, rows in groups.items() if rows.any()},
        "calibration": calibration(model)}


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
        chosen = {season: self.choose(FEATURES[before], season) for season in seasons}
        model, baseline = (pd.concat([predict_season(self.table, season, columns, settings[season])
                                      for season in seasons], ignore_index=True)
                           for columns, settings in ((FEATURES[before], chosen),
                                                     (BASELINES[before], dict.fromkeys(seasons, BASELINE_SETTINGS))))
        report = {"settings_by_season": {str(s): asdict(chosen[s]) for s in seasons}, **_compare(model, baseline)}
        if len(seasons) == 1:
            report["races"] = by_race(model, baseline)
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
        steps = [("starting grid", ["log_grid"]), ("qualifying gap", ["qualifying_gap"]),
                 ("driver and team form", FEATURES["weekend"]), ("practice", ["practice_before_race"])]
        columns, rows, previous = [], [], None
        for name, added in steps:
            columns = columns + added
            scores = pd.concat([self.scores(columns, settings, season) for season in seasons])
            rows.append({"added": name, "log_loss": round(float(scores.log_loss.mean()), 4),
                         "position_mae": round(float(scores.position_mae.mean()), 4),
                         **({"change": paired(scores, previous)} if previous is not None else {})})
            previous = scores
        return rows


def win_benchmark(archive, test_season=2026, development_only=False, root=None):
    """Report earlier seasons first. The test season is used once, with settings chosen before it."""
    if test_season <= FIRST_REPORTED_SEASON:
        raise DataContractError(f"The test season must be after {FIRST_REPORTED_SEASON}.")
    data = load_archive(archive)
    last = test_season - 1 if development_only else test_season
    for name in ("events", "grid", "qualifying", "practice", "results"):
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
    for before in FEATURES:
        stage = {"features": FEATURES[before], "baseline_features": BASELINES[before]}
        stage["development"], rows = backtest.evaluate(before, development)
        predictions.append(rows.assign(stage=before, split="development"))
        stage["settings_for_test"] = asdict(backtest.choose(FEATURES[before], test_season))
        if not development_only:
            stage["test"], rows = backtest.evaluate(before, [test_season])
            predictions.append(rows.assign(stage=before, split="test"))
        stages[before] = stage
    settings = Settings(**stages["race"]["settings_for_test"])
    report = {
        "schema_version": 1, "status": "under active development", "mode": "reconstructed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": {k: data["manifest"][k] for k in ("source", "version", "url", "sha256", "observed_at")},
        "attribution": ATTRIBUTION,
        "protocol": {
            "target": "official Grand Prix winner; podium and finishing order are secondary",
            "training": f"every season from {FIRST_TRAINING_SEASON} to the one before the predicted season",
            "within_season": "weights stay fixed; driver and team history updates after each race",
            "selection": f"lowest mean winner log loss over seasons {FIRST_SCORED_SEASON} to the one before",
            "candidates": [asdict(c) for c in CANDIDATES], "baseline_settings": asdict(BASELINE_SETTINGS),
            "development_seasons": [development[0], development[-1]],
            "test_season": None if development_only else test_season},
        "stages": stages, "feature_groups": backtest.feature_groups(development, settings),
        "excluded_events": [e for e in excluded if int(e["event_id"][:4]) >= FIRST_TRAINING_SEASON],
        "limitations": [
            "Inputs were designed on development seasons, so those scores are optimistic. Only the test season is not.",
            "Classifications are today's and can include corrections made after the next race.",
            "Rosters before qualifying are taken from the later starting grid.",
            "The bootstrap treats races as independent; form carries over between races.",
            "No weather, tyre, upgrade, injury or team-order information."]}
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    folder = prepare_dirs(root) / "reports/win-benchmarks" / token
    folder.mkdir(parents=True)
    (folder / "benchmark.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    pd.concat(predictions, ignore_index=True).to_csv(folder / "predictions.csv", index=False)
    return folder, report
