import io
import json
from concurrent.futures import ThreadPoolExecutor
from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv
import requests

load_dotenv()
w = WorkspaceClient()

BASE_URL = "https://fantasy.premierleague.com/api"
VOLUME_PATH = "/Volumes/fpl_analytics/01_bronze/raw_files"

bootstrap = requests.get(f"{BASE_URL}/bootstrap-static/", timeout=30).json()
fixtures = requests.get(f"{BASE_URL}/fixtures/", timeout=30).json()

player_ids = [p["id"] for p in bootstrap["elements"]]


def fetch_hist(pid: int) -> list[dict]:
    r = requests.get(f"{BASE_URL}/element-summary/{pid}/", timeout=20)
    if r.status_code != 200:
        return []
    rows = r.json().get("history", [])
    for row in rows:
        row["player_id"] = pid
    return rows


all_history = []
with ThreadPoolExecutor(max_workers=10) as ex:
    for rows in ex.map(fetch_hist, player_ids):
        all_history.extend(rows)

datasets = {
    "players_raw": bootstrap["elements"],
    "teams_raw": bootstrap["teams"],
    "gameweeks_raw": bootstrap["events"],
    "positions_raw": bootstrap["element_types"],
    "fixtures_raw": fixtures,
    "player_history_raw": all_history,
}

for name, records in datasets.items():
    payload = io.BytesIO(json.dumps(records).encode("utf-8"))
    w.files.upload(f"{VOLUME_PATH}/{name}.json", payload, overwrite=True)
    print(f"Uploaded {name}.json ({len(records)} Einträge)")