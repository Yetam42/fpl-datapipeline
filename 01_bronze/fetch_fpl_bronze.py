"""FPL-API-Ingestion + Upload in den Databricks Volume + DAG-Trigger.

Laueft sowohl lokal (CLI: `python fetch_fpl_bronze.py [--squad-only]`) als auch
embedded (z. B. spaeter via Chaquopy in der Android-App) ueber `run_fetch()`.
Alle Databricks-Calls gehen ueber `shared.databricks_rest` (nur `requests`).
"""

from __future__ import annotations

import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import requests

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv ist optional (z. B. mobile Pfad)
    def load_dotenv(*args: Any, **kwargs: Any) -> bool:
        return False

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from shared.databricks_rest import DatabricksRestClient

BASE_URL = "https://fantasy.premierleague.com/api"
VOLUME_PATH = "/Volumes/fpl_analytics/01_bronze/raw_files"

LogFn = Callable[[str], None]


def _refresh_fpl_token(on_log: LogFn) -> str:
    """Laedt fpl_auth (Playwright) nur auf Nachfrage, wenn kein Token uebergeben wurde."""
    try:
        import fpl_auth  # noqa: PLC0415 — bewusst lazy, Playwright ist schwer
    except Exception as exc:
        on_log(f"Info: fpl_auth (Playwright) nicht verfuegbar ({exc}); fahre ohne Auth fort.")
        return ""
    refresh = (
        getattr(fpl_auth, "refresh_bearer_token", None)
        or getattr(fpl_auth, "get_bearer_token", None)
        or getattr(fpl_auth, "refresh_token", None)
    )
    if refresh is None:
        on_log("Info: fpl_auth hat keine Token-Funktion; fahre ohne Auth fort.")
        return ""
    try:
        token = refresh()
        if isinstance(token, (tuple, list)) and token:
            token = token[0]
        if isinstance(token, dict):
            token = token.get("bearer") or token.get("token") or ""
        token = str(token or "").strip()
        if token:
            on_log("FPL bearer token refreshed via fpl_auth.")
        return token
    except Exception as exc:
        on_log(f"Warning: fpl_auth token refresh fehlgeschlagen: {exc}")
        return ""


def run_fetch(
    mode: str = "full",
    fpl_token: str | None = None,
    fpl_cookie: str | None = None,
    on_log: LogFn = print,
) -> dict[str, Any]:
    """Fuehrt die komplette Bronze-Ingestion aus (mode: "full" oder "squad_only")."""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

    if on_log is None or on_log is print:
        def _default_log(*args, **kwargs):
            kwargs.setdefault("flush", True)
            print(*args, **kwargs)
        on_log = _default_log
    else:
        _raw_log = on_log
        on_log = lambda *args, **_kwargs: _raw_log(" ".join(str(a) for a in args))

    squad_only = mode == "squad_only"
    manager_id = int(os.environ["FPL_MANAGER_ID"])
    pipeline_path = os.environ["DATABRICKS_PIPELINE_PATH"]

    bearer = (fpl_token or os.getenv("FPL_BEARER_TOKEN", "")).strip()
    cookie = (fpl_cookie or os.getenv("FPL_COOKIE", "")).strip()
    if not bearer and not cookie:
        bearer = _refresh_fpl_token(on_log)

    # --- 1. General FPL data ---
    on_log("Reading general information from bootstrap-static...")
    bootstrap = requests.get(f"{BASE_URL}/bootstrap-static/", timeout=30).json()
    on_log("Reading fixture information...")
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

    all_history: list[dict] = []
    if not squad_only:
        on_log(f"Fetching match history for {len(player_ids)} players...")
        with ThreadPoolExecutor(max_workers=10) as ex:
            for rows in ex.map(fetch_hist, player_ids):
                all_history.extend(rows)
    else:
        on_log("Skipping full player history fetch (--squad-only active)")

    on_log("Done reading general information.")

    # --- 2. Public manager endpoints ---
    on_log("Reading public manager information...")
    mgr_history_resp = requests.get(f"{BASE_URL}/entry/{manager_id}/history/", timeout=20).json()
    mgr_transfers_resp = requests.get(f"{BASE_URL}/entry/{manager_id}/transfers/", timeout=20).json()

    manager_history_rows = [
        {**row, "manager_id": manager_id}
        for row in mgr_history_resp.get("current", [])
    ]
    manager_chips_rows = [
        {**row, "manager_id": manager_id}
        for row in mgr_history_resp.get("chips", [])
    ]
    manager_transfers_rows = [
        {**row, "manager_id": manager_id}
        for row in mgr_transfers_resp
    ]

    played_gws = [row["event"] for row in manager_history_rows]

    def fetch_gw_picks(gw: int) -> tuple[list[dict], dict | None]:
        r = requests.get(f"{BASE_URL}/entry/{manager_id}/event/{gw}/picks/", timeout=20)
        if r.status_code != 200:
            return [], None
        data = r.json()
        active_chip = data.get("active_chip")
        summary = {
            **data.get("entry_history", {}),
            "manager_id": manager_id,
            "active_chip": active_chip,
        }
        picks = [
            {
                "manager_id": manager_id,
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

    manager_picks_rows: list[dict] = []
    manager_gw_summary_rows: list[dict] = []

    if played_gws:
        on_log(f"Fetching picks for {len(played_gws)} played gameweek(s)...")
        with ThreadPoolExecutor(max_workers=10) as ex:
            for picks, summary in ex.map(fetch_gw_picks, played_gws):
                manager_picks_rows.extend(picks)
                if summary:
                    manager_gw_summary_rows.append(summary)
    else:
        on_log("No completed gameweeks yet; skipping historical /picks/ fetch.")

    on_log("Done reading public manager information.")

    # --- 3. Authenticated manager endpoints ---
    auth_headers = {
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://fantasy.premierleague.com/",
    }
    if cookie:
        auth_headers["Cookie"] = cookie
    if bearer:
        auth_headers["X-API-Authorization"] = (
            bearer if bearer.startswith("Bearer ") else f"Bearer {bearer}"
        )

    next_events = [e["id"] for e in bootstrap["events"] if e.get("is_next")]
    upcoming_gw = next_events[0] if next_events else None

    my_team_picks_rows: list[dict] = []
    my_team_chips_rows: list[dict] = []
    my_team_status_rows: list[dict] = []
    transfers_latest_rows: list[dict] = []
    authenticated = False

    if bearer or cookie:
        on_log("Reading authenticated /my-team/ endpoint...")
        r_team = requests.get(f"{BASE_URL}/my-team/{manager_id}/", headers=auth_headers, timeout=20)
        if r_team.status_code == 200:
            authenticated = True
            team_data = r_team.json()
            for p in team_data.get("picks", []):
                my_team_picks_rows.append({
                    **p,
                    "manager_id": manager_id,
                    "gameweek_id": upcoming_gw,
                })
            for c in team_data.get("chips", []):
                my_team_chips_rows.append({
                    **c,
                    "manager_id": manager_id,
                })
            if team_data.get("transfers"):
                my_team_status_rows.append({
                    **team_data["transfers"],
                    "manager_id": manager_id,
                    "gameweek_id": upcoming_gw,
                })
        else:
            on_log(f"Warning: my-team/{manager_id}/ returned HTTP {r_team.status_code} (check cookie/token)")

        on_log("Reading authenticated /transfers-latest/ endpoint...")
        r_tlatest = requests.get(
            f"{BASE_URL}/entry/{manager_id}/transfers-latest/", headers=auth_headers, timeout=20
        )
        if r_tlatest.status_code == 200:
            transfers_latest_rows = [
                {**row, "manager_id": manager_id}
                for row in r_tlatest.json()
            ]
        else:
            on_log(f"Warning: transfers-latest returned HTTP {r_tlatest.status_code}")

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

    if not squad_only:
        datasets["player_history_raw"] = all_history

    client = DatabricksRestClient()

    on_log(f"Starting upload to {VOLUME_PATH}...")
    for name, records in datasets.items():
        payload = io.BytesIO(json.dumps(records).encode("utf-8"))
        client.upload_volume_file(f"{VOLUME_PATH}/{name}.json", payload, overwrite=True)
        on_log(f"Uploaded {name}.json ({len(records)} Eintraege)")

    if authenticated:
        project_dir = (
            pipeline_path.strip()
            .removesuffix("/run_pipeline")
            .rstrip("/")
        )

        if project_dir:
            on_log(f"Submitting 3-stage Medallion job from {project_dir}...")
            run_id = client.submit_job_run(
                run_name="fpl_medallion_update",
                tasks=[
                    {
                        "task_key": "01_bronze",
                        "notebook_task": {"notebook_path": f"{project_dir}/01_bronze/01_bronze"},
                    },
                    {
                        "task_key": "02_silver",
                        "depends_on": [{"task_key": "01_bronze"}],
                        "notebook_task": {"notebook_path": f"{project_dir}/02_silver/02_silver"},
                    },
                    {
                        "task_key": "03_gold",
                        "depends_on": [{"task_key": "02_silver"}],
                        "notebook_task": {"notebook_path": f"{project_dir}/03_gold/03_gold_fpl"},
                    },
                ],
            )
            run_meta = client.get_run(run_id)
            on_log(f"Track live progress: {run_meta.get('run_page_url')}\n")

            final_run = client.wait_for_run(run_id, on_log=on_log)
            overall_res = ((final_run.get("state") or {}).get("result_state")) or ""
            return {
                "authenticated": authenticated,
                "uploaded": len(datasets),
                "run_id": run_id,
                "run_result": overall_res,
                "run_page_url": run_meta.get("run_page_url"),
            }

    if not authenticated:
        on_log("Warning: Could not authenticate properly, please update cookies")

    return {
        "authenticated": authenticated,
        "uploaded": len(datasets),
        "run_id": None,
        "run_result": None,
        "run_page_url": None,
    }


if __name__ == "__main__":
    SQUAD_ONLY = "--squad-only" in sys.argv
    run_fetch(mode="squad_only" if SQUAD_ONLY else "full")
