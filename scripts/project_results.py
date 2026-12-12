"""Project official race outcomes for display only, after the forecasts are saved."""
from html import unescape
import json
from hashlib import sha256
from pathlib import Path
import re
import unicodedata

from scripts.collect_2026 import Archive
from scripts.official_results import HOST
from scripts.replay_2026 import classifications, check
from wearechecking.data import latest_snapshot
from wearechecking.paths import prepare_dirs


def normalized(name):
    return "".join(c for c in unicodedata.normalize("NFKD", name).casefold() if c.isalpha())


def finish(position, time):
    # Use Formula 1's classification column. A provider's row index is never a finish.
    status = time if time in {"DNF", "DNS", "DSQ", "DNC", "DQ", "DNQ"} else None
    if position.isdigit() and int(position) > 0 and status not in {"DNS", "DSQ", "DNC", "DQ", "DNQ"}:
        return int(position), status
    return None, status or position or "Unranked"


def read_rows(html, identities):
    table = re.search(r"<tbody[^>]*>(.*?)</tbody>", html, re.S)
    check(table, "Missing official classification")
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", table.group(1), re.S):
        cells = [" ".join(unescape(re.sub("<[^>]+>", " ", cell)).split())
                 for cell in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        check(len(cells) == 7, "Unexpected results layout")
        place, _, name, team, _, time, _ = cells
        code = name.split()[-1]
        matches = [d for d in identities if d["code"] == code and
                   (normalized(name[:-len(code)]).endswith(normalized(d["familyName"])) or
                    normalized(name[:-len(code)]) == normalized(d["familyName"] + d["givenName"]))]
        check(len(matches) == 1, f"Review official identity for {name}")
        pos, status = finish(place, time)
        rows.append(dict(id=matches[0]["driverId"], driver=code, team=team, finish=pos, status=status))
    check(len(rows) == len({x["id"] for x in rows}) == len(identities), "Roster mismatch")
    numbers = [x["finish"] for x in rows if x["finish"]]
    check(numbers.count(1) == 1 and len(numbers) == len(set(numbers)), "Ambiguous finish")
    return rows


def main():
    root = prepare_dirs()
    races = json.loads((root/"dashboard/calendar.json").read_text(encoding="utf8"))["races"]
    events = {r["round"]:r for r in races if r["sessions"]["Race"].startswith("2026-")}
    results = classifications(Archive(root), "results", "Results", events)
    folder = latest_snapshot(2024, 1, root).path
    bahrain = json.loads((folder/"R/raw/classification.json").read_text())["MRData"]["RaceTable"]["Races"]
    check(len(bahrain) == 1 and bahrain[0]["Circuit"]["circuitId"] == "bahrain", "Wrong Bahrain snapshot")
    official = {}
    for race in races:
        path = race.get("resultPath")
        if not path:
            continue
        source = root / "data/official" / (path.split("/")[-3] + ".json")
        page = json.loads(source.read_text(encoding="utf8"))
        check(page["url"] == HOST+path and sha256(page["html"].encode()).hexdigest() == page["sha256"],
              "Invalid classification archive")
        start = race["sessions"]["Race"]
        event = results[race["round"]] if start.startswith("2026") else bahrain[0]["Results"]
        rows = read_rows(page["html"], [x["Driver"] for x in event])
        official[start] = dict(rows=rows, observed=page["observed"], sha256=page["sha256"])
        print(start, len(rows), sum(x["finish"] is not None for x in rows), "classified")
    (root/"reports/official.json").write_text(json.dumps(official), encoding="utf8")


if __name__ == "__main__":
    main()
