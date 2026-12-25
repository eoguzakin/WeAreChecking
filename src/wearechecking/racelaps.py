"""Race pace from lap times in RaceData, an archive by TracingInsights (CC BY-NC-SA 4.0)."""
from io import BytesIO
import re
import unicodedata
import zipfile

import numpy as np
import pandas as pd
import requests

from .contracts import DataContractError, require_columns
from .f1db import latest_archive, load_archive, open_archive, save_archive
from .practicelaps import load_practice_pace

DEFAULT_REVISION = "e3dc87c4862e1cfeb2fbfec758233484defd3bc3"  # 7 December 2026, after the last race of 2026.
KNOWN_SHA256 = {DEFAULT_REVISION: "78d881ccb565527dd3a2171fc67ba7bc85233a625669bfd40c439c2cbfa20e9f"}
FILES = "https://raw.githubusercontent.com/TracingInsights/RaceData"
ATTRIBUTION = ("Race lap times from RaceData by TracingInsights (https://github.com/TracingInsights/RaceData), "
               "licensed under CC BY-NC-SA 4.0, no commercial use.")


def fetch_race_laps(revision=DEFAULT_REVISION, root=None):
    """Save the archive as it was at one commit, or as it is now with revision="main"."""
    if not re.fullmatch(r"main|[0-9a-f]{40}", revision):
        raise DataContractError('Use "main" or the full commit ID of a RaceData version.')
    url = f"{FILES}/{revision}/data.zip"
    response = requests.get(url, timeout=(10, 120))
    response.raise_for_status()
    return save_archive("RaceData", "racelaps", revision, url, response.content, KNOWN_SHA256.get(revision),
                        ATTRIBUTION, root)


def latest_race_laps(root=None, revision=None):
    return latest_archive(root, revision, "racelaps")


def load_data(archive, laps):
    """F1DB tables plus the race pace of every past race and the saved practice pace."""
    data = load_archive(archive)
    data["race_pace"], data["laps_manifest"] = load_race_pace(laps, data)
    data["practice_pace"] = load_practice_pace()
    return data


def load_race_pace(folder, data):
    target, manifest = open_archive(folder)
    with zipfile.ZipFile(target) as archive:
        races, drivers, laps = (pd.read_csv(BytesIO(archive.read(f"{name}.csv")))
                                for name in ("races", "drivers", "lap_times"))
    require_columns(laps, ["raceId", "driverId", "lap", "milliseconds"], "RaceData lap times")
    races["event_id"] = races.year.astype(str) + "-" + races["round"].astype(str).str.zfill(2)
    # Las Vegas is a day apart in the two sources because of time zones. Anything more is another race.
    races = races.merge(data["events"][["event_id", "date"]], on="event_id", suffixes=("", "_f1db"))
    apart = (pd.to_datetime(races.date) - pd.to_datetime(races.date_f1db)).abs().dt.days > 1
    if apart.any():
        raise DataContractError(f"RaceData and F1DB disagree on the date of {races.event_id[apart].tolist()}.")
    laps = laps.merge(races[["raceId", "event_id"]], on="raceId")
    laps["driver_id"] = laps.driverId.map(match_drivers(drivers, data))
    if laps.driver_id.isna().any():
        unknown = drivers.loc[drivers.driverId.isin(laps.driverId[laps.driver_id.isna()]), "driverRef"]
        raise DataContractError(f"RaceData drivers without an F1DB entry: {sorted(unknown)}")
    pace = [race_pace(race).rename("pace").rename_axis("driver_id").reset_index().assign(event_id=event)
            for event, race in laps.groupby("event_id")]
    return pd.concat([race for race in pace if len(race)], ignore_index=True)[["event_id", "driver_id", "pace"]], manifest


def match_drivers(drivers, data):
    """RaceData number to F1DB ID. Same birth date, and the surname is part of the F1DB name."""
    known = pd.DataFrame({"born": pd.Series(data["driver_births"]), "name": pd.Series(data["driver_names"])})
    pairs = drivers.merge(known.rename_axis("driver_id").reset_index(), left_on="dob", right_on="born")
    same = [_letters(surname) in _letters(name) or _letters(name.split()[-1]) in _letters(surname)
            for surname, name in zip(pairs.surname, pairs.name)]
    return pairs.loc[same].drop_duplicates("driverId").set_index("driverId").driver_id.to_dict()


def _letters(text):
    plain = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub("[^a-z]", "", plain.lower())


def race_pace(laps):
    """Percent each driver lapped slower than the fastest driver, over normal racing laps.

    Every lap is compared with the field on that same lap, so fuel and track changes cancel out.
    """
    times = laps.drop_duplicates(["driver_id", "lap"]).pivot(index="driver_id", columns="lap", values="milliseconds")
    distance = times.shape[1]
    times = times.astype(float).drop(columns=1, errors="ignore")
    typical = times.median()
    times = times.loc[:, typical < 1.07 * typical.quantile(0.25)]  # Safety cars and red flags slow everyone.
    gap = times / times.median() - 1
    gap = gap.where(gap.sub(gap.median(axis=1), axis=0).abs() < 0.03)  # Pit stops and mistakes.
    for _ in range(3):  # Slow drivers drop out, so correct each lap for who was still running.
        gap = gap.sub(gap.sub(gap.median(axis=1), axis=0).median())
    pace = gap.median(axis=1)[gap.notna().sum(axis=1) >= np.maximum(8, 0.2 * distance)]
    return 100 * (pace - pace.min())
