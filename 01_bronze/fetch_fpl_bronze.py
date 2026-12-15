import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import requests
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import NotebookTask, SubmitTask
from dotenv import load_dotenv

load_dotenv()
w = WorkspaceClient()

BASE_URL = "https://fantasy.premierleague.com/api"
VOLUME_PATH = "/Volumes/fpl_analytics/01_bronze/raw_files"
MANAGER_ID = int(os.environ["FPL_MANAGER_ID"])
FPL_COOKIE = os.getenv("FPL_COOKIE", "").strip()
FPL_BEARER = os.getenv("FPL_BEARER_TOKEN", "").strip()
PIPELINE_PATH = os.environ["DATABRICKS_PIPELINE_PATH"]

SQUAD_ONLY = "--squad-only" in sys.argv

# --- 1. General FPL data ---
print("Reading general information from bootstrap-static...")
bootstrap = requests.get(f"{BASE_URL}/bootstrap-static/", timeout=30).json()
print("Reading fixture information...")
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
if not SQUAD_ONLY:
    print(f"Fetching match history for {len(player_ids)} players...")
    with ThreadPoolExecutor(max_workers=10) as ex:
        for rows in ex.map(fetch_hist, player_ids):
            all_history.extend(rows)
else:
    print("Skipping full player history fetch (--squad-only active)")

print("Done reading general information.")

# --- 2. Public manager endpoints ---
print("Reading public manager information...")
mgr_history_resp = requests.get(f"{BASE_URL}/entry/{MANAGER_ID}/history/", timeout=20).json()
mgr_transfers_resp = requests.get(f"{BASE_URL}/entry/{MANAGER_ID}/transfers/", timeout=20).json()

manager_history_rows = [
    {**row, "manager_id": MANAGER_ID}
    for row in mgr_history_resp.get("current", [])
]
manager_chips_rows = [
    {**row, "manager_id": MANAGER_ID}
    for row in mgr_history_resp.get("chips", [])
]
manager_transfers_rows = [
    {**row, "manager_id": MANAGER_ID}
    for row in mgr_transfers_resp
]

played_gws = [row["event"] for row in manager_history_rows]


def fetch_gw_picks(gw: int) -> tuple[list[dict], dict | None]:
    r = requests.get(f"{BASE_URL}/entry/{MANAGER_ID}/event/{gw}/picks/", timeout=20)
    if r.status_code != 200:
        return [], None
    data = r.json()
    active_chip = data.get("active_chip")
    summary = {
        **data.get("entry_history", {}),
        "manager_id": MANAGER_ID,
        "active_chip": active_chip,
    }
    picks = [
        {
            "manager_id": MANAGER_ID,
            "gameweek_id": gw,
            "element": p["element"],
            "position": p["position"],
            "multiplier": p["multiplier"],
            "is_captain": p["is_captain"],
            "is_vice_captain": p["is_vice_captain"],
            "active_chip": active_chip,
        }
        for p in data.get("picks", [])
    ]
    return picks, summary


manager_picks_rows = []
manager_gw_summary_rows = []

if played_gws:
    print(f"Fetching picks for {len(played_gws)} played gameweek(s)...")
    with ThreadPoolExecutor(max_workers=10) as ex:
        for picks, summary in ex.map(fetch_gw_picks, played_gws):
            manager_picks_rows.extend(picks)
            if summary:
                manager_gw_summary_rows.append(summary)
else:
    print("No completed gameweeks yet; skipping historical /picks/ fetch.")

print("Done reading public manager information.")

# --- 3. Authenticated manager endpoints ---
auth_headers = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://fantasy.premierleague.com/",
}
if FPL_COOKIE:
    auth_headers["Cookie"] = FPL_COOKIE
if FPL_BEARER:
    auth_headers["X-API-Authorization"] = (
        FPL_BEARER if FPL_BEARER.startswith("Bearer ") else f"Bearer {FPL_BEARER}"
    )

next_events = [e["id"] for e in bootstrap["events"] if e.get("is_next")]
upcoming_gw = next_events[0] if next_events else None

my_team_picks_rows = []
my_team_chips_rows = []
my_team_status_rows = []
transfers_latest_rows = []

if FPL_COOKIE or FPL_BEARER:
    print("Reading authenticated /my-team/ endpoint...")
    r_team = requests.get(f"{BASE_URL}/my-team/{MANAGER_ID}/", headers=auth_headers, timeout=20)
    if r_team.status_code == 200:
        team_data = r_team.json()
        for p in team_data.get("picks", []):
            my_team_picks_rows.append({
                **p,
                "manager_id": MANAGER_ID,
                "gameweek_id": upcoming_gw,
            })
        for c in team_data.get("chips", []):
            my_team_chips_rows.append({
                **c,
                "manager_id": MANAGER_ID,
            })
        if team_data.get("transfers"):
            my_team_status_rows.append({
                **team_data["transfers"],
                "manager_id": MANAGER_ID,
                "gameweek_id": upcoming_gw,
            })
    else:
        print(f"Warning: my-team/{MANAGER_ID}/ returned HTTP {r_team.status_code} (check cookie/token)")

    print("Reading authenticated /transfers-latest/ endpoint...")
    r_tlatest = requests.get(
        f"{BASE_URL}/entry/{MANAGER_ID}/transfers-latest/", headers=auth_headers, timeout=20
    )
    if r_tlatest.status_code == 200:
        transfers_latest_rows = [
            {**row, "manager_id": MANAGER_ID}
            for row in r_tlatest.json()
        ]
    else:
        print(f"Warning: transfers-latest returned HTTP {r_tlatest.status_code}")

# --- 4. Upload JSON files to Databricks Volume ---
datasets = {
    "players_raw": bootstrap["elements"],
    "teams_raw": bootstrap["teams"],
    "gameweeks_raw": bootstrap["events"],
    "positions_raw": bootstrap["element_types"],
    "fixtures_raw": fixtures,
    # Public manager data
    "manager_history_raw": manager_history_rows,
    "manager_chips_raw": manager_chips_rows,
    "manager_transfers_raw": manager_transfers_rows,
    "manager_picks_raw": manager_picks_rows,
    "manager_gw_summary_raw": manager_gw_summary_rows,
    # Authenticated manager data
    "my_team_picks_raw": my_team_picks_rows,
    "my_team_chips_raw": my_team_chips_rows,
    "my_team_status_raw": my_team_status_rows,
    "manager_transfers_latest_raw": transfers_latest_rows,
}

if not SQUAD_ONLY:
    datasets["player_history_raw"] = all_history

print(f"Starting upload to {VOLUME_PATH}...")
for name, records in datasets.items():
    payload = io.BytesIO(json.dumps(records).encode("utf-8"))
    w.files.upload(f"{VOLUME_PATH}/{name}.json", payload, overwrite=True)
    print(f"Uploaded {name}.json ({len(records)} Einträge)")

pipeline_path = PIPELINE_PATH
if pipeline_path:
    print(f"Triggering Databricks pipeline: {pipeline_path}...", flush=True)
    run = w.jobs.submit(
        run_name="fpl_medallion_update",
        tasks=[
            SubmitTask(
                task_key="run_medallion",
                notebook_task=NotebookTask(notebook_path=pipeline_path),
            )
        ],
    ).result()
    print(f"Pipeline finished with state: {run.state.result_state}")
