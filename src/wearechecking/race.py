"""One Grand Prix as a race between cars that can retire, with good and bad days shared by a team.

Every car gets a random finishing time. A faster car's time is shorter on average. Both cars of a
team share the same luck on the day, and any car can drop out. Repeating this race many times and
counting would give the chances. The functions here work out the same numbers exactly, so there is
no random noise and the browser page gets identical chances.
"""
import numpy as np

# Spread of a team's shared day, in units of the score. Chosen on training seasons in a study of 2014 to 2024.
TEAM_DAY = 0.6
DAYS, DAY_WEIGHTS = np.polynomial.hermite_e.hermegauss(7)
DAY_WEIGHTS = DAY_WEIGHTS / DAY_WEIGHTS.sum()
STEP = 0.2


def _finished(score, team_day):
    """Clock times, and each car's rate per kind of day: (cars, days, 1) times one clock."""
    clock = np.exp(np.arange(-score.max() - 4 * team_day - 11, -score.min() + 4 * team_day + 4, STEP))
    return clock, np.exp(score[:, None] + team_day * DAYS)[:, :, None]


def _add_cars(first, second):
    """Chances that zero, one or two cars are ahead, for two groups together."""
    return np.stack([first[0] * second[0], first[1] * second[0] + first[0] * second[1],
                     first[2] * second[0] + first[1] * second[1] + first[0] * second[2]])


def race_chances(score, teams, retirement, team_day=TEAM_DAY):
    """Chance of each car to win and to finish in the top three."""
    score, teams = np.asarray(score, dtype=float), np.unique(np.asarray(teams), return_inverse=True)[1]
    clock, rate = _finished(score, team_day)
    still_running = np.exp(-rate * clock)
    done = (1 - retirement) * (1 - still_running)
    arriving = (1 - retirement) * rate * clock * still_running * STEP
    nobody = np.stack([np.ones(done.shape[1:]), np.zeros(done.shape[1:]), np.zeros(done.shape[1:])])

    def ahead(cars):
        count = nobody
        for car in cars:
            count = _add_cars(count, np.stack([1 - done[car], done[car], np.zeros_like(done[car])]))
        return count
    groups = [np.flatnonzero(teams == team) for team in range(teams.max() + 1)]
    counts = [np.einsum("d,kdt->kt", DAY_WEIGHTS, ahead(cars)) for cars in groups]
    win, podium = np.zeros(len(score)), np.zeros(len(score))
    for team, cars in enumerate(groups):
        others = nobody[:, 0]
        for other, count in enumerate(counts):
            if other != team:
                others = _add_cars(others, count)
        for car in cars:
            count = _add_cars(ahead(cars[cars != car]), others[:, None])
            win[car] = np.einsum("d,dt,dt->", DAY_WEIGHTS, arriving[car], count[0])
            podium[car] = np.einsum("d,dt,dt->", DAY_WEIGHTS, arriving[car], count.sum(axis=0))
    return win, podium


def top_three_chance(score, teams, retirement, team_day=TEAM_DAY):
    """Chance that the first three cars given finish first, second and third, in that order."""
    score, teams = np.asarray(score, dtype=float), np.asarray(teams)
    clock, rate = _finished(score, team_day)
    done = (1 - retirement) * -np.expm1(-rate * clock)
    on_podium = list(dict.fromkeys(teams[:3]))
    behind, others = [], 1.0
    for team in dict.fromkeys(teams):
        cars = [car for car in range(3, len(score)) if teams[car] == team]
        none_ahead = np.prod(1 - done[cars], axis=0) if cars else np.ones(done.shape[1:])
        if team in on_podium:
            behind.append((team, none_ahead))
        else:
            others = others * (DAY_WEIGHTS @ none_ahead)

    def per_team(values, team):
        """One axis for the day of each team on the podium, then one for the clock."""
        shape = [1] * len(on_podium)
        shape[on_podium.index(team)] = len(DAYS)
        return values.reshape(*shape, -1)
    first, second, third = (per_team(rate[car], teams[car]) for car in range(3))
    # The first car is in before the second, and both before the clock time.
    both = -np.expm1(-second * clock) + second / (first + second) * np.expm1(-(first + second) * clock)
    chance = both * third * clock * np.exp(-third * clock) * others
    for team, none_ahead in behind:
        chance = chance * per_team(none_ahead, team) * per_team(DAY_WEIGHTS, team)
    return float((1 - retirement) ** 3 * chance.sum() * STEP)
