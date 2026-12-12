"""Reproducible, compound- and tyre-age-matched practice pace."""
from collections import defaultdict
from statistics import median

import numpy as np
import pandas as pd

MIN_LAPS = 3
MAX_START_GAP = pd.Timedelta(minutes=15)


def _records(frame, *columns):
    return frame[list(columns)].itertuples(index=False, name=None) if set(columns) <= set(frame) else ()


def _neutralizations(frame):
    """Treat laps overlapping track or sector flags conservatively."""
    if frame is None or not {"date", "category"} <= set(frame):
        return []
    control = frame.copy()
    control["date"] = pd.to_datetime(control.date, utc=True, format="mixed", errors="coerce")
    active = {}
    intervals = []
    for row in control.dropna(subset=["date"]).sort_values("date", kind="stable").to_dict("records"):
        flag = str(row.get("flag")).upper()
        category = str(row["category"]).upper()
        message = str(row.get("message")).upper()
        scope = str(row.get("scope")).upper()
        key = ("flag", row.get("sector")) if scope == "SECTOR" else ("flag", "track")
        if flag in {"YELLOW", "DOUBLE YELLOW", "RED"} and scope != "DRIVER":
            active.setdefault(key, row["date"])
        elif flag in {"GREEN", "CLEAR"} and scope != "DRIVER" and key in active:
            intervals.append((active.pop(key), row["date"]))
        if category == "SAFETYCAR":
            if "DEPLOYED" in message:
                active.setdefault("safety_car", row["date"])
            elif "ENDING" in message or "IN THIS LAP" in message:
                # The race remains neutralized until the track goes green.
                continue
        if flag == "GREEN" and scope not in {"SECTOR", "DRIVER"} and "safety_car" in active:
            intervals.append((active.pop("safety_car"), row["date"]))
    return intervals + [(start, None) for start in active.values()]


def practice_pace(laps, stints, pit=None, race_control=None):
    """Return one comparable cohort; do not score unpaired or incomplete runs.

    Select by coverage rather than speed. Compare consecutive laps of the same
    compound at identical tyre ages within a 15-minute window of start times.
    """
    required = {"DriverNumber", "LapNumber", "LapTime", "LapStartDate"}
    if not required <= set(laps) or stints is None:
        return {}
    frame = laps.copy()
    frame["LapNumber"] = pd.to_numeric(frame.LapNumber, errors="coerce")
    frame["seconds"] = pd.to_timedelta(frame.LapTime, errors="coerce").dt.total_seconds()
    frame["start"] = pd.to_datetime(frame.LapStartDate, utc=True, format="mixed", errors="coerce")
    good = frame.seconds.gt(0) & np.isfinite(frame.seconds) & frame.start.notna()
    good &= ~frame.duplicated(["DriverNumber", "LapNumber"], keep=False)
    if "is_pit_out_lap" in frame:
        good &= ~frame.is_pit_out_lap.eq(True).fillna(False)
    if "is_deleted" in frame:
        good &= ~frame.is_deleted.eq(True).fillna(False)
    if pit is not None:
        stops = {(str(d), n) for d, n in _records(pit, "driver_number", "lap_number")}
        good &= ~pd.Series([(str(d), n) in stops for d, n in zip(frame.DriverNumber, frame.LapNumber)],
                           index=frame.index, dtype=bool)
    lap_end = frame.start + pd.to_timedelta(frame.seconds.where(good, 0), unit="s")
    for start, end in _neutralizations(race_control):
        overlaps = lap_end.gt(start)
        if end is not None:
            overlaps &= frame.start.lt(end)
        good &= ~overlaps
    field = {str(d): rows for d, rows in frame.loc[good].groupby("DriverNumber")}
    groups = defaultdict(list)
    for driver, start, end, compound, age in _records(
            stints, "driver_number", "lap_start", "lap_end", "compound", "tyre_age_at_start"):
        numeric = pd.to_numeric(pd.Series([start, end, age]), errors="coerce")
        if not (numeric.notna().all() and np.isfinite(numeric).all() and numeric.mod(1).eq(0).all()):
            continue
        start, end, age = map(int, numeric)
        compound = str(compound).upper()
        driver = str(driver)
        if (start < 1 or end <= start or age < 0 or driver not in field
                or compound not in {"SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"}):
            continue
        # The edges can contain unmarked in/out laps in old snapshots.
        rows = field[driver].loc[field[driver].LapNumber.between(start + 1, end - 1)].sort_values("LapNumber")
        for _, run in rows.groupby(rows.LapNumber.diff().ne(1).cumsum()):
            times = run.seconds.to_numpy()
            lap_ages = (run.LapNumber + age - start + 1).tolist()
            for left in range(len(run) - MIN_LAPS + 1):
                for right in range(left + MIN_LAPS, len(run) + 1):
                    groups[(compound, int(lap_ages[left]), right - left)].append(
                        (run.start.iloc[left], driver, float(median(times[left:right]))))

    best_key = (0, 0)
    best = {}
    for (compound, age, laps_used), windows in sorted(groups.items()):
        windows.sort()
        for start, _, _ in windows:
            comparable = {}
            for time, driver, pace in windows:
                if start <= time <= start + MAX_START_GAP:
                    comparable.setdefault(driver, pace)
            key = (len(comparable), laps_used)
            if len(comparable) < 2 or key <= best_key:
                continue
            best_key = key
            best = {d: {"seconds_per_lap": pace, "compound": compound,
                        "first_tyre_lap": age, "last_tyre_lap": age + laps_used - 1,
                        "lap_count": laps_used, "cohort_start_utc": start.isoformat(),
                        "flag_feed_available": race_control is not None,
                        "pit_feed_available": pit is not None}
                    for d, pace in comparable.items()}
    return best
