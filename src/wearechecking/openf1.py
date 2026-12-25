"""Practice of the current race weekend from OpenF1, in the same form as F1DB and the saved practice pace.

F1DB publishes practice only after the race. OpenF1 has it 30 minutes after each session, free and without an account.
"""
from datetime import datetime, timedelta, timezone
import json

import numpy as np
import pandas as pd
import requests

from .contracts import DataContractError
from .f1db import best_lap_gap, open_archive, save_archive
from .http import PublicClient
from .practicelaps import MIN_DRIVERS, weekend_pace
from .racelaps import letters

URL = "https://api.openf1.org/v1"
ATTRIBUTION = "Practice of this weekend from OpenF1 (https://openf1.org), licensed under CC BY-NC-SA 4.0, no commercial use."
CODES = {"Practice 1": "FP1", "Practice 2": "FP2", "Practice 3": "FP3", "Sprint Qualifying": "SQ", "Sprint Shootout": "SQ"}
TABLES = ["session_result", "laps", "stints", "drivers"]
FREE_AFTER = timedelta(minutes=30)


def fetch_practice(event, root=None, client=None, now=None):
    """Save every finished session of one weekend that came before qualifying."""
    client, now = client or PublicClient(root, cached=False), now or datetime.now(timezone.utc)

    def get(table, **query):
        try:
            return client.get(f"{URL}/{table}", query)[0]
        except requests.HTTPError as exc:
            status = exc.response.status_code
            if status == 404:  # OpenF1's answer for "no rows".
                return []
            if status in (401, 403):
                raise DataContractError("OpenF1 is closed to free users during a session, and for 30 minutes before "
                                        "and after it. Try again later.") from exc
            raise
    sessions = pd.DataFrame(get("sessions", year=int(event.season)))
    if sessions.empty:
        raise DataContractError(f"OpenF1 has no sessions for {event.season} yet.")
    sessions = sessions.loc[~sessions.is_cancelled.eq(True)] if "is_cancelled" in sessions else sessions
    start, end = (pd.to_datetime(sessions[name], utc=True, format="ISO8601") for name in ("date_start", "date_end"))
    race_day = pd.Timestamp(event.date, tz="UTC")
    # Las Vegas races on the next day in UTC.
    race = sessions.loc[sessions.session_name.eq("Race") & ((start.dt.normalize() - race_day).abs() <= timedelta(days=1))]
    if len(race) != 1:
        raise DataContractError(f"OpenF1 has no single race on {event.date}.")
    meeting = int(race.meeting_key.iloc[0])
    here = sessions.meeting_key.eq(meeting)
    qualifying = start[here & sessions.session_name.eq("Qualifying")]
    if qualifying.empty:
        raise DataContractError(f"OpenF1 has no qualifying session for {event.event_id}.")
    ready = here & sessions.session_name.isin(CODES) & (start < qualifying.min()) & (end + FREE_AFTER <= now)
    found = {}
    for session in sessions.assign(start=start).loc[ready].sort_values("start").itertuples():
        tables = {table: get(table, session_key=int(session.session_key)) for table in TABLES}
        if tables["laps"] and tables["drivers"]:
            found[CODES[session.session_name]] = {"start": session.date_start, **tables}
    if not found:
        raise DataContractError(f"OpenF1 has no finished practice session for {event.event_id} yet.")
    content = json.dumps({"event_id": event.event_id, "sessions": found}, ensure_ascii=False).encode()
    return save_archive("OpenF1", "openf1", event.event_id, f"{URL}/sessions?meeting_key={meeting}", content, None,
                        ATTRIBUTION, root, "practice.json")


def add_practice(data, folder):
    """A copy of the data in which this weekend's practice comes from OpenF1."""
    target, manifest = open_archive(folder)
    content = json.loads(target.read_text(encoding="utf-8"))
    event_id, sessions = content["event_id"], content["sessions"]
    season = int(event_id[:4])
    # A session that was called off can still hold a few laps, and those say nothing about pace.
    sessions = {code: tables for code, tables in sessions.items() if tables["session_result"]
                or len({lap["driver_number"] for lap in tables["laps"] if lap["lap_duration"]}) >= MIN_DRIVERS}
    if not sessions:
        raise DataContractError(f"OpenF1 has no usable practice session for {event_id} yet.")
    people = {code: _identify(pd.DataFrame(tables["drivers"]), data, season) for code, tables in sessions.items()}
    gaps, laps = [], []
    for code, tables in sessions.items():
        gap = _session_gaps(tables, code)
        gaps.append(pd.DataFrame({"event_id": event_id, "session": code, "driver_id": gap.index.map(people[code].driver_id),
                                  "gap": gap.to_numpy()}))
        if code != "SQ":
            laps.append(_session_laps(tables, int(code[-1])).assign(
                driver_id=lambda t, code=code: t.driver_number.map(people[code].driver_id)))
    out, events = dict(data), data["events"].copy()
    for code in sessions:  # OpenF1's own times say that these came first.
        events.loc[events.event_id.eq(event_id), f"{code}_before_qualifying"] = True
    out.update(events=events, openf1_manifest={**manifest, "sessions": list(sessions)})
    last = list(sessions)[-1]
    if last in ("FP3", "SQ"):  # Earlier sessions are open to drivers who will not race.
        out["lineups"] = {**data.get("lineups", {}), event_id: _lineup(people[last], data, season)}
        racing = set(out["lineups"][event_id].driver_id)
    else:
        racing = set(data["entrants"].driver_id[data["entrants"].year.eq(season)])
    new = {"practice": pd.concat(gaps).dropna(subset=["driver_id", "gap"])}
    if laps:
        laps = pd.concat(laps, ignore_index=True)
        new["practice_pace"] = weekend_pace(laps.loc[laps.driver_id.isin(racing)], event_id)
    for name, rows in new.items():
        kept = data[name].loc[data[name].event_id.ne(event_id)]
        out[name] = pd.concat([part for part in (kept, rows) if len(part)], ignore_index=True)
    return out


def _identify(drivers, data, season):
    """F1DB driver per car number: by code among this season's drivers, otherwise by full name."""
    entered = data["entrants"].loc[data["entrants"].year.eq(season)].driver_id
    by_code = {data["codes"][driver]: driver for driver in entered}
    by_name = {letters(name): driver for driver, name in data["driver_names"].items()}
    drivers = drivers.drop_duplicates("driver_number").set_index("driver_number")
    ids = [by_code.get(row.name_acronym) or by_name.get(letters(row.full_name)) for row in drivers.itertuples()]
    return pd.DataFrame({"driver_id": ids, "team": drivers.team_name}, index=drivers.index)


def _lineup(people, data, season):
    """Who drives for which team now. A stand-in gets the team of the car, known from the other driver."""
    teams = data["entrants"].loc[data["entrants"].year.eq(season)].drop_duplicates("driver_id", keep="last")
    lineup = people.dropna(subset=["driver_id"]).merge(teams[["driver_id", "team_id", "constructor_id"]], on="driver_id",
                                                       how="left")
    for name in ("team_id", "constructor_id"):
        lineup[name] = lineup.groupby("team")[name].transform(lambda team: team.mode().iloc[0] if team.notna().any() else None)
    if len(lineup) < len(people) or lineup.team_id.isna().any():
        unknown = people.team[people.driver_id.isna()].tolist() + lineup.driver_id[lineup.team_id.isna()].tolist()
        raise DataContractError(f"OpenF1 drivers that F1DB does not know yet: {unknown}. Use --before weekend.")
    return lineup[["driver_id", "team_id", "constructor_id"]]


def _session_gaps(tables, code):
    """Percent off the best lap, from the official result, or from the laps until that is published."""
    result = pd.DataFrame(tables["session_result"])
    if len(result):
        result = result.set_index("driver_number")
        times = pd.DataFrame([time if isinstance(time, list) else [time] for time in result.duration], index=result.index)
    elif code == "SQ":
        raise DataContractError("The sprint qualifying result is not published yet. Try again in a few minutes.")
    else:
        laps = pd.DataFrame(tables["laps"])
        times = laps.groupby("driver_number")[["lap_duration"]].min()
    times = times.assign(event_id=code)
    return best_lap_gap(times, [name for name in times if name != "event_id"])


def _session_laps(tables, number):
    """The columns that practicelaps works with."""
    laps, stints = pd.DataFrame(tables["laps"]), pd.DataFrame(tables["stints"])
    laps = laps.drop_duplicates(["driver_number", "lap_number"]).sort_values(["driver_number", "lap_number"])
    if stints.empty:
        raise DataContractError("OpenF1 has no tyre data for this session yet. Try again later.")
    stints = stints.dropna(subset=["lap_start", "lap_end"])
    joined = laps[["driver_number", "lap_number"]].merge(stints, on="driver_number")
    joined = joined.loc[joined.lap_number.between(joined.lap_start, joined.lap_end)]
    joined = joined.drop_duplicates(["driver_number", "lap_number"], keep="last")
    laps = laps.merge(joined[["driver_number", "lap_number", "stint_number", "lap_start", "compound", "tyre_age_at_start"]],
                      on=["driver_number", "lap_number"], how="left")
    pit_out = laps.is_pit_out_lap.eq(True)
    # The lap before a pit exit ended in the pits, and so did each driver's last lap.
    pit_in = pit_out.groupby(laps.driver_number).shift(-1, fill_value=True)
    began = pd.to_datetime(laps.date_start, utc=True, format="ISO8601")
    time = pd.to_numeric(laps.lap_duration, errors="coerce")
    return pd.DataFrame({
        "driver_number": laps.driver_number, "session": number, "time": time, "stint": laps.stint_number,
        "tyre": laps.compound.astype(str), "tyre_age": laps.tyre_age_at_start + laps.lap_number - laps.lap_start + 1,
        "ended": (began - began.min()).dt.total_seconds() + time, "status": "1",
        "pit_out": np.where(pit_out, 1.0, np.nan), "pit_in": np.where(pit_in, 1.0, np.nan)})
