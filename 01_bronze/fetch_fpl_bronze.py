import io
import json
import os
from concurrent.futures import ThreadPoolExecutor

import requests
from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv

load_dotenv()
w = WorkspaceClient()

BASE_URL = "https://fantasy.premierleague.com/api"
VOLUME_PATH = "/Volumes/fpl_analytics/01_bronze/raw_files"
MANAGER_ID = int(os.environ["FPL_MANAGER_ID"])
FPL_COOKIE = os.environ["FPL_COOKIE"]
FPL_BEARER = os.environ["FPL_BEARER_TOKEN"]

# --- Get generall information from FPL ---#

print("Reading generall information at boostrap-static")
bootstrap = requests.get(f"{BASE_URL}/bootstrap-static/", timeout=30).json()
print("Reading fixture information")
fixtures = requests.get(f"{BASE_URL}/fixtures/", timeout=30).json()

player_ids = [p["id"] for p in bootstrap["elements"]]


def fetch_hist(pid: int) -> list[dict]:
    print(f"Reading history for player {pid}")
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

print("done reading generall information")


# --- Get Manager Information ---
print("Reading normal manager information")
mgr_info_resp = requests.get(f"{BASE_URL}/entry/{MANAGER_ID}/", timeout=20).json()
mgr_history_resp = requests.get(f"{BASE_URL}/entry/{MANAGER_ID}/history/", timeout=20).json()
mgr_transfers_resp = requests.get(f"{BASE_URL}/entry/{MANAGER_ID}/transfers/", timeout=20).json()

#https://fantasy.premierleague.com/api/entry/11422561/transfers/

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
    print("Using gathered data for gameweeks played")
    with ThreadPoolExecutor(max_workers=10) as ex:
        for picks, summary in ex.map(fetch_gw_picks, played_gws):
            manager_picks_rows.extend(picks)
            if summary:
                manager_gw_summary_rows.append(summary)
else:
    print("Creating picked team template, since there is no data")
    # Optional: 15 player_ids eintragen, um Kader- & Transfer-Tabellen vor der ersten Deadline zu testen
    INITIAL_SQUAD_IDS: list[int] = []
    if INITIAL_SQUAD_IDS:
        started_gw = mgr_info_resp.get("started_event") or 1
        manager_gw_summary_rows.append({
            "manager_id": MANAGER_ID,
            "event": started_gw,
            "points": 0,
            "total_points": 0,
            "rank": None,
            "overall_rank": None,
            "bank": mgr_info_resp.get("last_deadline_bank") or 0,
            "value": mgr_info_resp.get("last_deadline_value") or 1000,
            "event_transfers": 0,
            "event_transfers_cost": 0,
            "points_on_bench": 0,
            "active_chip": None,
        })
        for idx, pid in enumerate(INITIAL_SQUAD_IDS, start=1):
            manager_picks_rows.append({
                "manager_id": MANAGER_ID,
                "gameweek_id": started_gw,
                "element": pid,
                "position": idx,
                "multiplier": 2 if idx == 11 else (1 if idx <= 11 else 0),
                "is_captain": idx == 11,
                "is_vice_captain": idx == 10,
                "active_chip": None,
            })


with ThreadPoolExecutor(max_workers=10) as ex:
    for picks, summary in ex.map(fetch_gw_picks, played_gws):
        manager_picks_rows.extend(picks)
        if summary:
            manager_gw_summary_rows.append(summary)

print("done reading manager information")


# --- Add manager data from endpoints that need authentication ---#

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
    # 1. my-team/{manager_id}/
    print("Reading manager information locked behind authentication")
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
        print(f"Warnung: my-team/{MANAGER_ID}/ HTTP {r_team.status_code} (Session/Cookie prüfen)")

    # 2. entry/{manager_id}/transfers-latest/
    print("reading managers latest transfers")
    r_tlatest = requests.get(
        f"{BASE_URL}/entry/{MANAGER_ID}/transfers-latest/", headers=auth_headers, timeout=20
    )
    if r_tlatest.status_code == 200:
        transfers_latest_rows = [
            {**row, "manager_id": MANAGER_ID}
            for row in r_tlatest.json()
        ]
    else:
        print(f"Warnung: transfers-latest HTTP {r_tlatest.status_code}")

# --- Add datasets to databricks ---#

datasets = {
    "players_raw": bootstrap["elements"],
    "teams_raw": bootstrap["teams"],
    "gameweeks_raw": bootstrap["events"],
    "positions_raw": bootstrap["element_types"],
    "fixtures_raw": fixtures,
    "player_history_raw": all_history,

    # Manager data
    "manager_history_raw": manager_history_rows,
    "manager_chips_raw": manager_chips_rows,
    "manager_transfers_raw": manager_transfers_rows,
    "manager_picks_raw": manager_picks_rows,
    "manager_gw_summary_raw": manager_gw_summary_rows,

    #Authenticated endpoint data
    "my_team_picks_raw": my_team_picks_rows,
    "my_team_chips_raw": my_team_chips_rows,
    "my_team_status_raw": my_team_status_rows,
    "manager_transfers_latest_raw": transfers_latest_rows,
}

print(f"Starting to upload files to {VOLUME_PATH}")
for name, records in datasets.items():
    payload = io.BytesIO(json.dumps(records).encode("utf-8"))
    w.files.upload(f"{VOLUME_PATH}/{name}.json", payload, overwrite=True)
    print(f"Uploaded {name}.json ({len(records)} Einträge)")
