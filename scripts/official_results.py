"""Freeze Formula 1 race classifications separately from model inputs."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import time
import requests

HOST = "https://www.formula1.com"


def acquire():
    root = Path("data/official")
    root.mkdir(exist_ok=True, parents=True)
    session = requests.Session()
    session.mount(HOST, HTTPAdapter(max_retries=Retry(total=3, backoff_factor=2,
        status_forcelist=(429, 502, 503, 504), respect_retry_after_header=True)))
    for race in json.loads(Path("dashboard/calendar.json").read_text(encoding="utf8"))["races"]:
        path = race.get("resultPath")
        if not path:
            continue
        url = HOST + path
        file = root / (path.split("/")[-3] + ".json")
        if file.exists():
            continue
        time.sleep(2.1)
        response = session.get(url, timeout=(30, 45))
        response.raise_for_status()
        body = response.content.decode("utf8")
        if "<tbody" not in body or response.url != url:
            raise ValueError("Unexpected classification page: " + url)
        with file.open("x", encoding="utf8") as f:
            json.dump(dict(url=url, observed=datetime.now(timezone.utc).isoformat(),
                           sha256=sha256(response.content).hexdigest(), html=body), f)
        print(path, flush=True)


if __name__ == "__main__":
    acquire()
