import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import NotebookTask, SubmitTask, RunResultState, TaskDependency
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

authenticated: bool = False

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
        authenticated = True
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

if authenticated:
    pipeline_path = PIPELINE_PATH
    project_dir = (
        pipeline_path.strip()
        .removesuffix("/run_pipeline")
        .rstrip("/")
    )

    if project_dir:
        print(f"Submitting 3-stage Medallion job from {project_dir}...", flush=True)
        submission = w.jobs.submit(
            run_name="fpl_medallion_update",
            tasks=[
                SubmitTask(
                    task_key="01_bronze",
                    notebook_task=NotebookTask(
                        notebook_path=f"{project_dir}/01_bronze/01_bronze"
                    ),
                ),
                SubmitTask(
                    task_key="02_silver",
                    depends_on=[TaskDependency(task_key="01_bronze")],
                    notebook_task=NotebookTask(
                        notebook_path=f"{project_dir}/02_silver/02_silver"
                    ),
                ),
                SubmitTask(
                    task_key="03_gold",
                    depends_on=[TaskDependency(task_key="02_silver")],
                    notebook_task=NotebookTask(
                        notebook_path=f"{project_dir}/03_gold/03_gold_fpl"
                    ),
                ),
            ],
        )
        run_id = submission.run_id
        run_meta = w.jobs.get_run(run_id)
        print(f"Track live progress: {run_meta.run_page_url}\n", flush=True)

        task_states: dict[str, str] = {}
        task_start_times: dict[str, float] = {}
        pipeline_start = time.time()

        while True:
            run = w.jobs.get_run(run_id)
            for task in run.tasks or []:
                key = task.task_key
                lc = task.state.life_cycle_state.value if (task.state and task.state.life_cycle_state) else "PENDING"
                res = task.state.result_state.value if (task.state and task.state.result_state) else None

                if task_states.get(key) != lc:
                    task_states[key] = lc
                    if lc == "RUNNING":
                        task_start_times[key] = time.time()
                        print(f"[{key}] Starting...", flush=True)
                    elif lc == "TERMINATED":
                        elapsed = round(time.time() - task_start_times.get(key, pipeline_start), 1)
                        print(f"[{key}] Done -> {res} ({elapsed}s)", flush=True)
                        if res and res != "SUCCESS" and task.run_id:
                            out = w.jobs.get_run_output(run_id=task.run_id)
                            if out.error:
                                print(f"[{key}] Error: {out.error}", flush=True)
                    elif lc in ("SKIPPED", "INTERNAL_ERROR"):
                        print(f"[{key}] {lc} ({res})", flush=True)

            overall_lc = run.state.life_cycle_state.value if (run.state and run.state.life_cycle_state) else ""
            if overall_lc in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
                overall_res = run.state.result_state.value if (run.state and run.state.result_state) else overall_lc
                total_elapsed = round(time.time() - pipeline_start, 1)
                print(f"\nPipeline finished: {overall_res} in {total_elapsed}s", flush=True)
                if overall_res != "SUCCESS":
                    raise RuntimeError(f"Databricks pipeline failed: {run.state.state_message}")
                break

            time.sleep(3)
else:
     print("Warning: Could not authenticate properly, please update cookies")
