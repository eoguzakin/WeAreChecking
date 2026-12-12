"""Cache public 2026 season inputs by request, with immutable checksums."""
import json
from pathlib import Path
from datetime import datetime, timezone
from hashlib import sha256
from wearechecking.http import PublicClient
from wearechecking.paths import prepare_dirs

BASE = "https://api.openf1.org/v1/"
JOL = "https://api.jolpi.ca/ergast/f1/2026/"


class Archive:
    def __init__(self, root, online=False):
        self.folder = root / "data" / "replay-2026"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.client = PublicClient(root) if online else None
        self.sources = {}

    def get(self, name, url=None, **params):
        file = self.folder / (name + ".json")
        if not file.exists() and self.client and url:
            payload, resolved = self.client.get(url, params)
            if not payload:
                raise ValueError(f"Empty response for {name}")
            record = {"url": resolved, "observed": datetime.now(timezone.utc).isoformat(),
                      "sha256": digest(payload), "data": payload}
            with file.open("x", encoding="utf8") as stream:
                json.dump(record, stream)
            print(name, len(payload), flush=True)
        record = json.loads(file.read_text(encoding="utf8"))
        data = record.pop("data")
        if record["sha256"] != digest(data):
            raise ValueError("Modified response: " + name)
        self.sources[name] = record
        return data


def digest(payload):
    return sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def collect():
    cache = Archive(prepare_dirs(), online=True)
    sessions = cache.get("sessions", BASE + "sessions", year=2026)
    for endpoint in ("qualifying", "results", "sprint"):
        offset = 0
        while True:
            page = cache.get(f"{endpoint}-{offset}", JOL + endpoint + "/",
                             format="json", limit=100, offset=offset)["MRData"]
            offset += 100
            if offset >= int(page["total"]):
                break
    for session in sessions:
        if session["session_name"] != "Race" or session.get("is_cancelled"):
            continue
        meeting = session["meeting_key"]
        for endpoint in ("drivers", "stints", "laps", "pit", "race_control"):
            try:
                cache.get(f"{meeting}-{endpoint}", BASE + endpoint, meeting_key=meeting)
            except Exception as error:
                print("Missing", meeting, endpoint, error, flush=True)


if __name__ == "__main__":
    collect()
