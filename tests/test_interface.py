"""The page on invented races: what it may know, the same chances as Python, and the command that builds it."""
from copy import deepcopy
import json
import shutil
import subprocess

import numpy as np
import pytest

from f1db_sample import FUTURE, TEAMS, release_tables, save_both
from wearechecking import racelaps
from wearechecking.cli import main
from wearechecking.contracts import DataContractError
from wearechecking.interface import BEFORE_WEEKEND, STORED, VERSIONS, page_data, save_page
from wearechecking.winner import HISTORY, RaceModel, add_outcomes, build_features

RUN = """
const fs = require('fs'), vm = require('vm'), [folder, code] = process.argv.slice(1)
globalThis.window = globalThis
for (const name of ['data.js', 'model.js']) vm.runInThisContext(fs.readFileSync(`${folder}/${name}`, 'utf8'))
console.log(JSON.stringify(vm.runInThisContext(code)))
"""
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")


@pytest.fixture(scope="module")
def folders(tmp_path_factory):
    return save_both(tmp_path_factory.mktemp("data"), release_tables())


@pytest.fixture(scope="module")
def data(folders):
    return racelaps.load_data(*folders)


@pytest.fixture(scope="module")
def content(data):
    return page_data(data, first_season=2015)


def in_browser(page, code):
    """What the page's own scripts work out."""
    done = subprocess.run(["node", "-e", RUN, str(page.parent), code], capture_output=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def test_next_race_holds_only_what_is_known_before_it(content):
    race = content["races"][-1]
    assert race["upcoming"] and race["id"] == f"{FUTURE}-01" and race["name"] == "Synthetic 1 Grand Prix"
    assert {entry["driver"] for entry in race["entries"]} == set(TEAMS)
    assert all(set(entry) == {"driver", "team", "inputs"} for entry in race["entries"])
    assert {len(entry["inputs"]) for entry in race["entries"]} == {len(BEFORE_WEEKEND)}
    assert STORED[:len(BEFORE_WEEKEND)] == BEFORE_WEEKEND and set(HISTORY) <= set(BEFORE_WEEKEND)
    assert [race["upcoming"] for race in content["races"]].count(True) == 1


def test_a_season_cannot_change_its_own_models(data, content):
    changed = deepcopy(data)
    results = changed["results"]
    last = results.event_id.str.startswith("2016")
    results.loc[last, "position"] = results.loc[last].groupby("event_id").position.transform(lambda p: p[::-1].values)
    models = page_data(changed, first_season=2015)["models"]
    assert models["2016"] == content["models"]["2016"] and models[str(FUTURE)] != content["models"][str(FUTURE)]


def test_release_without_a_next_race_shows_past_races(data):
    ended = dict(data, events=data["events"].loc[lambda t: t.season.ne(FUTURE)])
    races = page_data(ended, first_season=2016)["races"]
    assert [race["id"] for race in races] == [f"2016-0{i}" for i in range(1, 6)] and not races[-1]["upcoming"]
    with pytest.raises(DataContractError, match="earlier seasons"):
        page_data(ended, first_season=2010)


@needs_node
def test_page_and_python_give_the_same_chances(data, content, tmp_path):
    page = save_page(content, tmp_path)
    shown = in_browser(page, """F1_DATA.races.flatMap(race =>
      (race.upcoming ? ['weekend', 'grid_only'] : ['weekend', 'race']).map(version => [race.id, version, F1_MODEL.predict(
        F1_DATA.models[race.season][version],
        race.entries.map((entry, i) => ({driver: entry.driver, team: entry.team, slot: i + 1,
          values: Object.fromEntries(entry.inputs.map((value, k) => [F1_DATA.inputs[k], value]))})),
        F1_DATA.groups, F1_DATA.race)]))""")
    features = build_features(data, target=(FUTURE, 1))
    table, _ = add_outcomes(features, data["results"])
    # The page starts the next race with the cars in the order of its entries, and the driver may be moved from there.
    rows = features.loc[features.event_id.eq(f"{FUTURE}-01")].copy()
    rows["grid"] = np.arange(1.0, len(rows) + 1)
    rows["log_grid"], rows["pole"] = np.log(rows.grid), rows.grid.eq(1).astype(float)
    assert len(shown) == 2 * (5 + 5 + 1)
    for event, version, entries in shown:
        columns, settings = VERSIONS[version]
        model = RaceModel(columns, settings).fit(table.loc[table.season < int(event[:4])])
        race = rows if event.startswith(str(FUTURE)) else table.loc[table.event_id.eq(event)]
        expected = model.predict(race).set_index("driver_id")
        for entry in entries:
            row = expected.loc[entry["driver"]]
            assert entry["win"] == pytest.approx(row.win_probability, abs=2e-4), (event, version)
            assert entry["podium"] == pytest.approx(row.podium_probability, abs=2e-4), (event, version)
            assert all(reason["factor"] > 0 for reason in entry["reasons"])
            assert {"Race pace in earlier races", "Qualifying pace in earlier races"} <= {
                reason["name"] for reason in entry["reasons"]}


@needs_node
def test_pasted_text_gives_the_grid(content, tmp_path):
    drivers = [{"driver": "perez", "surname": "Pérez", "code": "PER"}, {"driver": "norris", "surname": "Norris", "code": "NOR"},
               {"driver": "devries", "surname": "De Vries", "code": "DEV"}, {"driver": "albon", "surname": "Albon", "code": "ALB"}]
    page = save_page(content, tmp_path)

    def read(text):
        return in_browser(page, f"F1_MODEL.readGrid({json.dumps(text)}, {json.dumps(drivers)})")
    assert read("1\tLando NORRIS\tNOR\t1:29.1\n2 Nyck de Vries\n3 Sergio Perez") == ["norris", "devries", "perez"]
    assert read("1. PER 2. Albon 3. NOR") == ["perez", "albon", "norris"]
    assert read("dev nor alb per") == ["devries", "norris", "albon", "perez"]
    assert read("nothing here") == []


def test_command_saves_and_opens_the_page(folders, tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('name = "wearechecking"')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("wearechecking.interface.page_data", lambda data: page_data(data, first_season=2016))
    opened = []
    monkeypatch.setattr("wearechecking.cli.webbrowser.open", opened.append)
    command = ["app", "--archive", str(folders[0]), "--laps", str(folders[1])]
    main(command)
    page, = tmp_path.glob("reports/interface/*/index.html")
    assert opened == [page.resolve().as_uri()] and f"Next race: Synthetic 1 Grand Prix {FUTURE}." in capsys.readouterr().out
    assert {file.name for file in page.parent.iterdir()} == {"index.html", "app.js", "model.js", "data.js"}
    text = (page.parent / "data.js").read_text(encoding="utf-8")
    assert "CC BY 4.0" in text and "CC BY-NC-SA 4.0" in text and str(tmp_path) not in text
    main([*command, "--no-open"])
    assert len(opened) == 1 and len(list(tmp_path.glob("reports/interface/*"))) == 2
