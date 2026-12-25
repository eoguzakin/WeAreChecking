"""Win and podium probabilities before the weekend, before qualifying and before the race.

The model ranks the field with one linear score per driver. The chance of each driver being
picked first is the exponential of the score divided by the field's total, so every race sums
to one. The same rule picks second and third from the drivers who remain. RaceModel keeps those
winning chances and works out the podium from a race with retirements and team days, see race.py.
"""
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from pathlib import Path
import json
import uuid

import numpy as np
import pandas as pd

from .contracts import DataContractError
from .f1db import ATTRIBUTION, PRACTICE, entry_list
from .practicelaps import ATTRIBUTION as PRACTICE_ATTRIBUTION, FIRST_SEASON as FIRST_PRACTICE_SEASON
from .race import TEAM_DAY, race_chances, top_three_chance
from .racelaps import ATTRIBUTION as LAPS_ATTRIBUTION
from .paths import prepare_dirs

# In-race refuelling ended after 2009; earlier grids also reflect the fuel each car carried.
FIRST_TRAINING_SEASON = 2010
GAP_CAP = 5.0  # Percent. A crash or a wet lap should not look like 20% slower car pace.
# Ratings move toward each race's finishing order. Teams learn faster than drivers, because
# cars change more than people do. Over the winter every rating loses a fifth.
RATED_PLACES, DRIVER_STEP, TEAM_STEP, RATING_KEPT = 10, 0.1, 0.3, 0.8
# New rules shuffle the cars, so in these seasons pace from the year before counts half. Only large
# changes belong here. After smaller ones (2019, 2021) the discount made the forecasts slightly worse.
# 2027 shifts some engine power from electric to combustion without large changes to the cars, so it is not listed.
RULE_CHANGES, OLD_PACE_TRUST = {2014, 2017, 2022, 2026}, 0.5

HISTORY = ["driver_pace", "team_pace", "driver_race_pace", "team_race_pace", "driver_race_pace_long",
           "team_race_pace_long", "driver_rating", "team_rating", "season_points"]
# The same pace, with the discount after a rule change.
DISCOUNTED = {name: f"{name}_discounted" for name in HISTORY if "pace" in name}
SECOND_FEATURES = {
    "weekend": HISTORY,
    "qualifying": HISTORY + ["practice_before_qualifying", "best_before_qualifying", "last_before_qualifying"],
    "race": HISTORY + ["practice_before_race", "best_before_race", "last_before_race", "qualifying_gap",
                       "scaled_qualifying_gap", "log_grid", "grid", "pole"],
}
# Once the grid is known the discount changes nothing, so it stays out there.
FEATURES = {stage: [DISCOUNTED.get(name, name) if stage != "race" else name for name in names]
            for stage, names in SECOND_FEATURES.items()}
# Practice pace on equal tyres, as the difference from what everything else already led to expect.
EXPECTED_PACE_INPUTS = FEATURES["qualifying"]
PRACTICE_SURPRISES = {"long_run_surprise": ("long_run", 6), "one_lap_surprise": ("one_lap", 2)}
FEATURES["qualifying"] = EXPECTED_PACE_INPUTS + list(PRACTICE_SURPRISES)


@dataclass(frozen=True)
class Settings:
    """places: how many finishing places the fit learns from. penalty: shrinkage of the weights."""
    places: int
    penalty: float


# Settings chosen by win-benchmark on seasons 2014 to 2025.
SELECTED_THROUGH = 2025
# One input was removed after the model had been scored on 2026, so 2026 is no clean test either.
SEEN_THROUGH = 2026
SELECTED = {"weekend": Settings(3, 30.0), "qualifying": Settings(3, 100.0), "race": Settings(3, 100.0)}

# The first published model, kept as it was to compare with.
FORM = ["driver_form", "team_form", "driver_wins", "team_wins", "driver_pace", "team_pace"]
FIRST_FEATURES = {
    "weekend": FORM,
    "qualifying": FORM + ["practice_before_qualifying"],
    "race": FORM + ["practice_before_race", "qualifying_gap", "log_grid"],
}
FIRST_SELECTED = {"weekend": Settings(3, 3.0), "qualifying": Settings(3, 10.0), "race": Settings(3, 30.0)}


def recent(values, half_life, prior, prior_weight, old=0):
    """Average that favours the newest values and starts from a neutral prior. The first `old` values are trusted less."""
    if not values:
        return prior
    weights = 0.5 ** (np.arange(len(values))[::-1] / half_life)
    weights[:old] *= OLD_PACE_TRUST
    return float((weights @ np.asarray(values) + prior_weight * prior) / (weights.sum() + prior_weight))


class History:
    """What earlier races say about each driver and team."""

    def __init__(self):
        self.past = defaultdict(lambda: deque(maxlen=40))
        self.ratings, self.points = defaultdict(float), defaultdict(float)
        self.season, self.races = None, 0
        self.this_season = defaultdict(int)  # How many of the values in `past` are from this season.

    def start(self, season):
        if season != self.season:
            self.ratings = defaultdict(float, {key: RATING_KEPT * value for key, value in self.ratings.items()})
            self.points, self.season, self.races = defaultdict(float), season, 0
            self.this_season.clear()

    def inputs(self, driver, team):
        def average(name, key, half_life, prior, prior_weight):
            return recent(self.past[name, key], half_life, prior, prior_weight)
        paces = {"driver_pace": ("qualifying", driver, 4), "team_pace": ("qualifying", team, 4),
                 "driver_race_pace": ("race pace", driver, 3), "team_race_pace": ("race pace", team, 3),
                 "driver_race_pace_long": ("race pace", driver, 12), "team_race_pace_long": ("race pace", team, 12)}
        plain = {column: average(*pace, 2.0, 1) for column, pace in paces.items()}
        discounted = dict(plain)
        if self.season in RULE_CHANGES:
            for column, (name, key, half_life) in paces.items():
                values = self.past[name, key]
                old = max(len(values) - self.this_season[name, key], 0)
                discounted[column] = recent(values, half_life, 2.0, 1, old)
        return {
            "driver_form": average("finish", driver, 4, 0.5, 1),
            "team_form": average("finish", team, 8, 0.5, 2),
            "driver_wins": np.log(average("win", driver, 6, 0.05, 1)),
            "team_wins": np.log(average("win", team, 12, 0.05, 2)),
            **plain, **{DISCOUNTED[column]: value for column, value in discounted.items()},
            "driver_rating": self.ratings[driver], "team_rating": self.ratings[team],
            # Share of all points, as if everyone had first taken 5% of them in three races.
            "season_points": np.log((self.points[driver] + 0.15) / (self.races + 3))}

    def add(self, race, qualifying, laps):
        """Add one finished race. The gaps are in percent, the best driver has zero."""
        size, total = max(len(race) - 1, 1), max(float(race.points.sum()), 1.0)
        for result in race.itertuples():
            for key in (("driver", result.driver_id), ("team", result.team_id)):
                self.past["finish", key].append((result.position - 1) / size)
                self.past["win", key].append(float(result.position == 1 and result.classified))
            self.points["driver", result.driver_id] += result.points / total
        for name, gaps in (("qualifying", qualifying), ("race pace", laps)):
            for row in gaps.itertuples():
                self.past[name, ("driver", row.driver_id)].append(row.gap)
                self.this_season[name, ("driver", row.driver_id)] += 1
            for team, gap in gaps.groupby("team_id").gap.min().items():
                self.past[name, ("team", team)].append(gap)
                self.this_season[name, ("team", team)] += 1
        self.races += 1
        self._rate(race.sort_values(["classified", "position"], ascending=[False, True]))

    def _rate(self, race):
        """One step toward the finishing order: beating a stronger field moves a rating further."""
        keys = [(("driver", row.driver_id), ("team", row.team_id)) for row in race.itertuples()]
        score, step = np.array([self.ratings[d] + self.ratings[t] for d, t in keys]), np.zeros(len(keys))
        for place in range(min(RATED_PLACES, int(race.classified.sum()))):
            chance = np.exp(score[place:] - score[place:].max())
            step[place:] -= chance / chance.sum()
            step[place] += 1
        for (driver, team), move in zip(keys, step):
            self.ratings[driver] += DRIVER_STEP * move
            self.ratings[team] += TEAM_STEP * move


def _practice_gaps(practice, events):
    """Mean, best and latest session gap per driver, from sessions before GP qualifying and from all."""
    known = pd.concat([events[["event_id"]].assign(
        session=session, order=order, early=events[f"{session}_before_qualifying"].astype(bool))
        for order, session in enumerate(PRACTICE)])
    laps = practice.merge(known, on=["event_id", "session"]).sort_values("order", kind="stable")
    laps["gap"] = laps.gap.clip(upper=GAP_CAP)
    tables = [part.groupby(["event_id", "driver_id"]).gap.agg(["mean", "min", "last"])
              for part in (laps[laps.early], laps)]
    return [dict(zip(table.index, table.to_numpy())) for table in tables]


def build_features(data, target=None):
    """One row per entry. A race's own outcome is added to the history only after its rows exist.

    With target=(season, round) the table stops at that race and its results are never read.
    """
    events = data["events"]
    results = data["results"]
    if target:
        order, last = events.season * 100 + events["round"], target[0] * 100 + target[1]
        if not order.eq(last).any():
            raise DataContractError(f"This F1DB release has no race {target[0]} round {target[1]}. "
                                    "Download a newer one with: python -m wearechecking f1db --version VERSION")
        results = results.loc[results.event_id.isin(events.event_id.loc[order < last])]
        events = events.loc[order <= last]
    before_qualifying, before_race = _practice_gaps(data["practice"], events)
    finished, laps = (dict(list(table.groupby("event_id"))) for table in (results, data["race_pace"]))
    qualified = data["qualifying"].assign(gap=data["qualifying"].gap.clip(upper=GAP_CAP)).dropna(subset=["gap"])
    qualified = dict(list(qualified.groupby("event_id")))
    raced = set(data["grid"].event_id)
    history, rows = History(), []
    for event in events.itertuples():
        history.start(event.season)
        has_grid = event.event_id in raced
        # A race without a grid has not happened yet. Only the requested one gets rows.
        wanted = has_grid or bool(target) and (event.season, event.round) == tuple(target)
        entries, source = entry_list(data, event) if wanted else (data["grid"].iloc[:0], None)
        gaps = {}
        if event.event_id in qualified:
            gaps = qualified[event.event_id].set_index("driver_id").gap.to_dict()
        race = []
        for entry in entries.itertuples():
            row = {"event_id": event.event_id, "season": event.season, "round": event.round,
                   "sprint_weekend": event.sprint_weekend, "driver_id": entry.driver_id,
                   "team_id": entry.team_id, "constructor_id": entry.constructor_id, "entry_source": source,
                   **history.inputs(("driver", entry.driver_id), ("team", entry.team_id))}
            # Without a lap this weekend, fall back to earlier pace. Never to zero.
            lap, pace = (event.event_id, entry.driver_id), row["driver_pace"]
            for stage, known in (("qualifying", before_qualifying), ("race", before_race)):
                mean, best, last_session = known.get(lap, (pace, pace, pace))
                row.update({f"practice_before_{stage}": mean, f"best_before_{stage}": best,
                            f"last_before_{stage}": last_session})
            row["qualifying_gap"] = gaps.get(entry.driver_id, pace)
            if has_grid:
                row.update(grid=entry.grid, pit_lane=entry.pit_lane, log_grid=np.log(entry.grid),
                           pole=float(entry.grid == 1))
            race.append(row)
        if race:
            # The same gap means more when the field is close.
            spread = max(0.2, float(np.median(np.sort([row["qualifying_gap"] for row in race])[:10])))
            for row in race:
                row["scaled_qualifying_gap"] = min(row["qualifying_gap"] / spread, 5.0)
        rows += race
        if event.event_id in finished:
            result = finished[event.event_id]
            pace = laps.get(event.event_id, data["race_pace"].iloc[:0]).merge(result[["driver_id", "team_id"]], on="driver_id")
            history.add(result, qualified.get(event.event_id, data["qualifying"].iloc[:0]),
                        pace.assign(gap=pace.pace.clip(upper=GAP_CAP)))
    return _add_practice_surprises(pd.DataFrame(rows), data)


def _add_practice_surprises(table, data):
    """Measured minus expected practice pace, in percent. Zero without a measurement."""
    measured = table[["event_id", "driver_id"]].merge(data["practice_pace"], on=["event_id", "driver_id"], how="left")
    actual = table[["event_id", "driver_id"]].merge(data["race_pace"], on=["event_id", "driver_id"], how="left")
    table = table.assign(**dict.fromkeys(PRACTICE_SURPRISES, 0.0))
    has_pace = measured[[name for name, _ in PRACTICE_SURPRISES.values()]].notna().any(axis=1).to_numpy()
    for season in table.season[has_pace & table.season.ge(FIRST_PRACTICE_SEASON)].unique():
        earlier = table.season.between(FIRST_TRAINING_SEASON, season - 1).to_numpy()
        now = table.season.eq(season).to_numpy()
        expected = _expected_pace(table[earlier], actual.pace[earlier].clip(upper=GAP_CAP), table[now])
        for column, (name, prior_laps) in PRACTICE_SURPRISES.items():
            pace, laps, event = measured.loc[now, name], measured.loc[now, f"{name}_laps"], table.event_id[now]
            known = expected.where(pace.notna())
            surprise = (pace - pace.groupby(event).transform("median")) - (known - known.groupby(event).transform("median"))
            # A few laps say less than many, and one odd run should not decide a race.
            table.loc[now, column] = (surprise.clip(-1.5, 1.5) * laps / (laps + prior_laps)).fillna(0.0)
    return table


def _expected_pace(earlier, pace, now):
    """Race pace, relative to the field, that the other inputs point to. Learned from earlier seasons only."""
    def centered(values, events):
        return values - values.groupby(events).transform("mean")
    ran = pace.notna()
    if not ran.any():
        return pd.Series(0.0, index=now.index)
    inputs = centered(earlier.loc[ran, EXPECTED_PACE_INPUTS], earlier.event_id[ran])
    scale = inputs.std(ddof=0).replace(0, 1)
    x, y = (inputs / scale).to_numpy(), centered(pace[ran], earlier.event_id[ran]).to_numpy()
    weights = np.linalg.solve(x.T @ x + 20 * np.eye(x.shape[1]), x.T @ y)
    return centered(now[EXPECTED_PACE_INPUTS], now.event_id) / scale @ weights


def add_outcomes(features, results):
    """Join labels after the features exist. Races without one clear winner on the grid are reported."""
    table = features.merge(results[["event_id", "driver_id", "position", "classified"]],
                           on=["event_id", "driver_id"], how="left", validate="one_to_one")
    table["classified"] = table.classified.eq(True)
    table["won"] = table.position.eq(1) & table.classified
    table["podium"] = table.position.le(3) & table.classified
    winners = table.groupby("event_id").won.sum()
    excluded = [{"event_id": event, "reason": "no single classified winner on the starting grid"}
                for event in winners.index[winners.ne(1)]]
    keep = table.event_id.isin(winners.index[winners.eq(1)])
    return table.loc[keep].sort_values(["season", "round", "driver_id"]).reset_index(drop=True), excluded


def _choices(table, places):
    """Row numbers of each pick: the chosen driver first, then everyone still unplaced."""
    picks = []
    position, classified = table.position.fillna(99).to_numpy(), table.classified.to_numpy()
    for rows in table.groupby(["season", "round"], sort=True).indices.values():
        order = rows[np.argsort(position[rows], kind="stable")]
        picks.append([order[place:] for place in range(min(places, int(classified[rows].sum())))])
    return picks


def _fit(values, picks, penalty):
    """Penalized maximum likelihood with Newton steps. The objective is convex."""
    width = max(map(len, picks))
    index = np.full((len(picks), width), -1)
    for i, pick in enumerate(picks):
        index[i, :len(pick)] = pick
    present = index >= 0
    x = np.where(present[..., None], values[np.maximum(index, 0)], 0.0)
    weights = np.zeros(values.shape[1])

    def objective(w):
        score = np.where(present, x @ w, -np.inf)
        top = score.max(axis=1, keepdims=True)
        mass = np.exp(score - top)
        total = mass.sum(axis=1, keepdims=True)
        loss = (np.log(total) + top)[:, 0] - score[:, 0]
        return loss.sum() + 0.5 * penalty * w @ w, mass / total

    loss, chance = objective(weights)
    for _ in range(50):
        mean = np.einsum("ij,ijk->ik", chance, x)
        gradient = (mean - x[:, 0]).sum(axis=0) + penalty * weights
        curvature = (np.einsum("ij,ijk,ijl->kl", chance, x, x, optimize=True) - mean.T @ mean
                     + (penalty + 1e-9) * np.eye(len(weights)))
        step, size = np.linalg.solve(curvature, gradient), 1.0
        while True:
            new_loss, new_chance = objective(weights - size * step)
            if new_loss <= loss + 1e-10 or size < 1e-6:
                break
            size /= 2
        weights, change = weights - size * step, loss - new_loss
        loss, chance = new_loss, new_chance
        if change < 1e-9:
            return weights
    raise DataContractError("The probability fit did not converge.")


class WinModel:
    """Linear score plus one sharpness factor per podium place."""

    def __init__(self, columns, settings):
        self.columns, self.settings = list(columns), settings

    def fit(self, table):
        values = table[self.columns].to_numpy(dtype=float)
        if not np.isfinite(values).all():
            raise DataContractError("Model inputs must be finite.")
        self.mean, self.scale = values.mean(axis=0), values.std(axis=0)
        self.scale[self.scale == 0] = 1.0
        picks = _choices(table.reset_index(drop=True), max(self.settings.places, 3))
        scaled = (values - self.mean) / self.scale
        self.weights = _fit(scaled, [p for race in picks for p in race[:self.settings.places]],
                            self.settings.penalty)
        # Learning from several places makes the score too cautious or too bold about any one
        # of them, so each podium place gets its own factor, fitted on the training races only.
        score = (scaled @ self.weights)[:, None]
        self.sharpness = [float(_fit(score, [race[place] for race in picks if len(race) > place], 0.0)[0])
                          for place in range(3)]
        return self

    def score(self, table):
        return (table[self.columns].to_numpy(dtype=float) - self.mean) / self.scale @ self.weights

    def predict(self, table):
        """Probabilities and predicted order for each race in the table."""
        score = self.score(table)
        if not np.isfinite(score).all():
            raise DataContractError("Model inputs must be finite.")
        out = table[["event_id", "driver_id"]].reset_index(drop=True)
        win, podium, position = np.zeros(len(out)), np.zeros(len(out)), np.zeros(len(out), dtype=int)
        drivers = out.driver_id.to_numpy()
        for rows in out.groupby("event_id").indices.values():
            win[rows], podium[rows] = place_probabilities(score[rows], self.sharpness)
            order = np.lexsort((drivers[rows], -score[rows]))  # Driver ID breaks exact ties.
            position[rows[order]] = np.arange(1, len(rows) + 1)
        return out.assign(win_probability=win, podium_probability=podium, predicted_position=position)

    def podium_order_loss(self, table):
        """Per race: minus the log of the chance given to the real top three, in the right order."""
        table = table.reset_index(drop=True)
        score, losses = self.score(table), {}
        for race in _choices(table, 3):
            losses[table.event_id[race[0][0]]] = sum(
                np.logaddexp.reduce(k * score[pick]) - k * score[pick[0]] for k, pick in zip(self.sharpness, race))
        return losses


class RaceModel(WinModel):
    """The same score and winning chances. The podium comes from a race with retirements and team days."""

    def fit(self, table):
        super().fit(table)
        # One rate for everyone: which car retires next is close to a coin toss.
        self.retirement = float((~table.classified[table.season > table.season.max() - 3]).mean())
        table = table.reset_index(drop=True)
        score, teams = self.score(table), table.team_id.to_numpy()
        races = [picks[0] for picks in _choices(table, 3) if len(picks) == 3]

        def loss(k):
            return -sum(np.log(top_three_chance(k * score[race], teams[race], self.retirement)) for race in races)
        self.race_sharpness = _lowest(loss, 0.2, 5.0)
        return self

    def predict(self, table):
        out, score, teams = super().predict(table), self.score(table), table.team_id.to_numpy()
        podium = np.zeros(len(out))
        for rows in out.groupby("event_id").indices.values():
            podium[rows] = race_chances(self.race_sharpness * score[rows], teams[rows], self.retirement)[1]
        # The two chances come from different formulas, and a podium cannot be less likely than a win.
        return out.assign(podium_probability=np.maximum(podium, out.win_probability))

    def podium_order_loss(self, table):
        table = table.reset_index(drop=True)
        score, teams = self.race_sharpness * self.score(table), table.team_id.to_numpy()
        losses = {}
        for picks in _choices(table, 3):
            if len(picks) == 3:
                race = picks[0]
                losses[table.event_id[race[0]]] = -np.log(top_three_chance(score[race], teams[race], self.retirement))
        return losses


def _lowest(loss, low, high, steps=10):
    """Golden-section search on a logarithmic scale, for a loss with one minimum."""
    ratio, low, high = (np.sqrt(5) - 1) / 2, np.log(low), np.log(high)
    left, right = high - ratio * (high - low), low + ratio * (high - low)
    at_left, at_right = loss(np.exp(left)), loss(np.exp(right))
    for _ in range(steps):
        if at_left < at_right:
            high, right, at_right = right, left, at_left
            left = high - ratio * (high - low)
            at_left = loss(np.exp(left))
        else:
            low, left, at_left = left, right, at_right
            right = low + ratio * (high - low)
            at_right = loss(np.exp(right))
    return float(np.exp((low + high) / 2))


def place_probabilities(score, sharpness):
    """Exact chance of first, and of any podium place, over every ordered top three."""
    if len(score) < 3:
        raise DataContractError("A podium needs at least three entries.")
    first, second, third = (np.exp(k * score - (k * score).max()) for k in sharpness)
    win = first / first.sum()
    pair = win[:, None] * second[None, :] / (second.sum() - second)[:, None]
    np.fill_diagonal(pair, 0.0)
    left = third.sum() - third[:, None] - third[None, :]
    np.fill_diagonal(left, 1.0)
    rest = pair / left
    third_place = third * (rest.sum() - rest.sum(axis=0) - rest.sum(axis=1))
    return win, win + pair.sum(axis=0) + third_place


def forecast_race(data, season, round_number, before="race"):
    """Train on earlier seasons only, then predict one race from what was known at that stage."""
    if before not in FEATURES:
        raise DataContractError(f"Choose a stage from {sorted(FEATURES)}.")
    settings = SELECTED[before]
    features = build_features(data, target=(season, round_number))
    earlier, _ = add_outcomes(features.loc[features.season.between(FIRST_TRAINING_SEASON, season - 1)],
                              data["results"])
    entries = features.loc[(features.season == season) & (features["round"] == round_number)]
    event = data["events"].loc[(data["events"].season == season)
                               & (data["events"]["round"] == round_number)].iloc[0]
    if earlier.empty:
        raise DataContractError("There are no earlier training seasons for this race.")
    if before == "race" and ("grid" not in entries or entries.grid.isna().any()):
        raise DataContractError("The starting grid is not in this F1DB release. Use --before weekend.")
    if before == "qualifying" and not data["practice"].event_id.eq(event.event_id).any():
        raise DataContractError("There are no practice results for this race yet. Use --before weekend.")
    model = RaceModel(FEATURES[before], settings).fit(earlier)
    ranking = model.predict(entries).merge(
        entries.drop(columns=["event_id", "season", "round", "sprint_weekend"]), on="driver_id",
        validate="one_to_one").sort_values("predicted_position")
    ranking["driver"] = ranking.driver_id.map(data["driver_names"])
    ranking["team"] = ranking.constructor_id.map(data["team_names"])
    now = pd.Timestamp.now(tz="UTC")
    starts = event.start_utc if pd.notna(event.start_utc) else pd.Timestamp(event.date, tz="UTC")
    shown = ["predicted_position", "driver_id", "driver", "team", "win_probability", "podium_probability"]
    if before == "race":
        shown += ["grid", "pit_lane"]
    shown = list(dict.fromkeys(shown + FEATURES[before]))
    records = json.loads(ranking[shown].to_json(orient="records", double_precision=10))
    limitations = [
        "Experimental. Not yet shown to beat a simple baseline on races it had never seen.",
        "Past results are as F1DB lists them now and can include corrections made later.",
        "Weather, upgrades, injuries and team orders are not modelled."]
    if before != "weekend":
        limitations.append("Practice pace is each driver's best lap. Fuel, tyres and engine modes are unknown.")
    past = data["events"].loc[data["events"].event_id.isin(earlier.event_id) | (data["events"].season == season)]
    past = past.loc[past.event_id.isin(data["results"].event_id) & (past.event_id < event.event_id)].event_id.tail(5)
    missing = past[~past.isin(data["race_pace"].event_id)].tolist()
    if missing:
        limitations.append(f"The lap times do not cover {', '.join(missing)}, so race pace is older than the results.")
    if before == "qualifying" and event.event_id not in set(data["practice_pace"].event_id):
        limitations.append("There is no tyre-corrected practice pace for this race, so those two inputs are zero.")
    live = data.get("openf1_manifest", {}) if before == "qualifying" else {}
    if live.get("version") != event.event_id:
        live = {}
    if live:
        limitations.append(f"Practice comes from OpenF1 and covers {', '.join(live['sessions'])}.")
    if entries.entry_source.iloc[0] == "last session before qualifying":
        limitations.append("The entries are the drivers of the last session and can still change.")
    elif entries.entry_source.iloc[0] != "starting grid":
        limitations.append("The entries are F1DB's list for the season and can still change.")
    elif before != "race":
        limitations.append("The entry list was taken from the later starting grid.")
    if season <= SEEN_THROUGH:
        limitations.append(f"The model was designed with the seasons through {SEEN_THROUGH} in view, "
                           "so this race is not an out-of-sample test.")
    return {
        "schema_version": 1, "kind": "win_probability", "status": "under active development",
        # Only a forecast made before the race starts may be called one.
        "mode": "forecast" if now < starts else "reconstructed",
        "event_id": event.event_id, "event_name": event.event_name, "circuit_id": event.circuit_id,
        "race_date": event.date, "start_utc": starts.isoformat() if pd.notna(event.start_utc) else None,
        "stage": f"before_{before}", "entry_source": entries.entry_source.iloc[0],
        "model": {"settings": asdict(settings), "features": FEATURES[before],
                  "weights": dict(zip(FEATURES[before], model.weights.round(6).tolist())),
                  "sharpness": [round(k, 6) for k in model.sharpness],
                  "race": {"sharpness": round(model.race_sharpness, 6), "retirement": round(model.retirement, 6),
                           "team_day": TEAM_DAY},
                  "trained_seasons": [int(earlier.season.min()), int(earlier.season.max())],
                  "trained_races": int(earlier.event_id.nunique())},
        "source": source_record(data["manifest"]), "laps_source": source_record(data["laps_manifest"]),
        **({"practice_source": source_record(live)} if live else {}),
        "attribution": " ".join([ATTRIBUTION, LAPS_ATTRIBUTION, PRACTICE_ATTRIBUTION, *([live["attribution"]] if live else [])]),
        "ranking": records, "limitations": limitations,
    }


def source_record(manifest):
    return {key: manifest[key] for key in ("source", "version", "url", "sha256", "observed_at")}


def save_forecast(report, root=None):
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    folder = prepare_dirs(root) / "reports/winner" / f'{report["event_id"]}-{report["stage"]}-{token}'
    folder.mkdir(parents=True)
    report = dict(report, created_at=datetime.now(timezone.utc).isoformat())
    files = {"forecast.json": json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False),
             "forecast.html": render_forecast(report)}
    for name, text in files.items():
        # Bytes, so Windows line endings cannot change the file after it is hashed.
        (folder / name).write_bytes(text.encode("utf-8"))
    (folder / "checksums.json").write_text(json.dumps(
        {name: sha256(text.encode("utf-8")).hexdigest() for name, text in files.items()}, indent=2), encoding="utf-8")
    return folder


def evaluate_forecast(folder, data):
    """Compare a saved, unmodified forecast with the official result."""
    saved = (Path(folder) / "forecast.json").read_bytes()
    checksums = json.loads((Path(folder) / "checksums.json").read_text(encoding="utf-8"))
    if sha256(saved).hexdigest() != checksums["forecast.json"]:
        raise DataContractError("The saved forecast was modified.")
    report = json.loads(saved)
    results = data["results"].loc[data["results"].event_id.eq(report["event_id"])]
    table = pd.DataFrame(report["ranking"]).merge(
        results[["driver_id", "position", "classified"]], on="driver_id", validate="one_to_one")
    podium = table.loc[table.classified & table.position.le(3)].sort_values("position")
    if podium.empty or podium.position.iloc[0] != 1:
        raise DataContractError("This F1DB release has no official result for the race.")
    winner = podium.iloc[0]
    known = table.loc[table.position.notna()]
    error = (known.predicted_position.rank() - known.position.rank()).abs().mean()
    return {"event_id": report["event_id"], "stage": report["stage"],
            "winner": winner.driver, "winner_probability": round(float(winner.win_probability), 4),
            "winner_predicted_position": int(winner.predicted_position),
            "winner_log_loss": round(float(-np.log(winner.win_probability)), 4),
            "podium": podium.driver.tolist(), "podium_drivers_in_predicted_top3": int(podium.predicted_position.le(3).sum()),
            "position_mae": round(float(error), 4)}


def render_forecast(report):
    top = max(row["win_probability"] for row in report["ranking"])
    grid = "grid" in report["ranking"][0]
    body = []
    for row in report["ranking"]:
        slot = "" if not grid else f'<td>{"Pit lane" if row["pit_lane"] else int(row["grid"])}</td>'
        body.append(
            f'<tr><td>{row["predicted_position"]}</td><td>{escape(row["driver"])}'
            f'<small>{escape(row["team"])}</small></td>{slot}'
            f'<td class="bar"><i style="width:{100 * row["win_probability"] / top:.1f}%"></i>'
            f'<b>{percent(row["win_probability"])}</b></td><td>{percent(row["podium_probability"])}</td></tr>')
    stage = report["stage"].replace("before_", "before ").replace("weekend", "the weekend").replace(
        " race", " the race")
    kind = "Forecast" if report["mode"] == "forecast" else "Reconstructed after the event"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>WeAreChecking | Win probabilities</title>
<style>body{{font:16px system-ui;background:#0c1420;color:#e7edf5;max-width:860px;margin:3rem auto;padding:0 24px}}
h1{{font-size:30px;margin:0 0 8px}}.tag{{color:#ffca80}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
td,th{{text-align:left;padding:9px;border-bottom:1px solid #334158}}small{{display:block;color:#a9bad0}}
.bar{{position:relative;width:38%}}.bar i{{position:absolute;inset:8px auto 8px 0;background:#1f6f66;border-radius:3px}}
.bar b{{position:relative;padding-left:8px}}footer{{color:#a9bad0;margin-top:28px;font-size:14px}}</style>
<p class="tag">{escape(kind)}, made with what was known {escape(stage)}</p>
<h1>{escape(report["event_name"])}</h1>
<p>{escape(report["race_date"])}. Trained on {report["model"]["trained_races"]} races,
{report["model"]["trained_seasons"][0]} to {report["model"]["trained_seasons"][1]}.</p>
<table><tr><th>#</th><th>Driver</th>{"<th>Grid</th>" if grid else ""}<th>Win</th><th>Podium</th></tr>
{"".join(body)}</table>
<footer><ul>{"".join(f"<li>{escape(item)}</li>" for item in report["limitations"])}</ul>
<p>{escape(report["attribution"])} F1DB release {escape(report["source"]["version"])},
RaceData version {escape(report["laps_source"]["version"][:10])}.</p></footer></html>"""


def percent(value):
    return "<0.1%" if value < 0.001 else f"{100 * value:.1f}%"
