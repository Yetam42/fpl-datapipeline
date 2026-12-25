"""Duenne Bruecke zwischen Android (Kotlin/Chaquopy) und dem FPL-Pipeline-Core.

Konventionen:
- Alle Funktionen erhalten die Konfiguration als JSON-String und setzen die Keys
  vor dem Aufruf in os.environ (inkl. FPL_SKILLS_DIR).
- Alle Funktionen geben einen JSON-String zurueck: {"ok": bool, "error": str|None, "result": ...}.
- Log-Callbacks sind java.util.function.Consumer-Objekte (oder aufrufbare Python-Objekte).
- Dieser Code liest/schreibt/loggt niemals .env oder .fpl_browser_profile/.
"""

from __future__ import annotations

import dataclasses
import importlib
import json
import os
import sys
import traceback
from typing import Any, Callable

CONFIG_KEYS = (
    "DATABRICKS_HOST",
    "DATABRICKS_TOKEN",
    "DATABRICKS_WAREHOUSE_ID",
    "DATABRICKS_PIPELINE_PATH",
    "GENIE_SPACE_ID",
    "FPL_MANAGER_ID",
    "FPL_SKILLS_DIR",
)

LogFn = Callable[[str], None]


def _accepts_log(callback: Any) -> LogFn | None:
    if callback is None:
        return None
    # java.util.function.Consumer aus Kotlin kommt als Objekt mit .accept an
    accept = getattr(callback, "accept", None)
    if callable(accept):
        return lambda line: accept(str(line))
    if callable(callback):
        return lambda line: callback(str(line))
    return None


def _apply_config(config_json: str | dict[str, Any] | None) -> dict[str, str]:
    if config_json is None or config_json == "":
        config: dict[str, Any] = {}
    elif isinstance(config_json, str):
        config = json.loads(config_json)
    else:
        config = dict(config_json)

    applied: dict[str, str] = {}
    for key in CONFIG_KEYS:
        value = config.get(key)
        if value is None or str(value).strip() == "":
            os.environ.pop(key, None)
        else:
            os.environ[key] = str(value).strip()
            applied[key] = os.environ[key]
    return applied


def _check_config(applied: dict[str, str], required: tuple[str, ...]) -> None:
    missing = [key for key in required if not applied.get(key)]
    if missing:
        raise ValueError(
            "Fehlende Konfiguration: " + ", ".join(missing)
            + " (bitte im PoC-Screen ausfuellen und speichern)"
        )


def _respond(fn: Callable[[], Any], on_log: LogFn | None) -> str:
    def log(line: str) -> None:
        if on_log is not None:
            try:
                on_log(line)
            except Exception:
                pass

    try:
        result = fn()
        return json.dumps(
            {"ok": True, "error": None, "result": result},
            ensure_ascii=False,
            default=str,
        )
    except Exception as exc:
        tb = traceback.format_exc(limit=5)
        log(f"FEHLER: {type(exc).__name__}: {exc}")
        log(tb)
        return json.dumps(
            {"ok": False, "error": f"{type(exc).__name__}: {exc}", "result": None},
            ensure_ascii=False,
            default=str,
        )


def _import_reloadable(module_name: str):
    """Importiert ein Modul neu, falls es bereits geladen war.

    briefing_agent liest HOST/TOKEN/SPACE_ID auf Modulebene - nach einer
    Config-Aenderung muss es daher neu geladen werden.
    """
    if module_name in sys.modules:
        return importlib.reload(sys.modules[module_name])
    return importlib.import_module(module_name)


def _asdict(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    return obj


# ---------------------------------------------------------------- Bridges

def run_squad_refresh(fpl_token, fpl_cookie, config_json, on_log):
    """Fuehrt den Bronze-Refresh im Modus squad_only aus (Live-Logs via on_log)."""
    log = _accepts_log(on_log)

    def job() -> dict[str, Any]:
        applied = _apply_config(config_json)
        _check_config(applied, ("DATABRICKS_HOST", "DATABRICKS_TOKEN", "FPL_MANAGER_ID", "DATABRICKS_PIPELINE_PATH"))
        log("Starte squad_only Refresh (Bronze-Ingestion + Databricks-DAG) ...")
        fetch = _import_reloadable("fetch_fpl_bronze")
        summary = fetch.run_fetch(
            mode="squad_only",
            fpl_token=(fpl_token or "").strip() or None,
            fpl_cookie=(fpl_cookie or "").strip() or None,
            on_log=log,
        )
        log("squad_only Refresh abgeschlossen.")
        return summary

    return _respond(job, log)


def run_full_refresh(fpl_token, fpl_cookie, config_json, on_log):
    """Fuehrt den Bronze-Refresh im Modus full aus (alle Spieler, deutlich laenger)."""
    log = _accepts_log(on_log)

    def job() -> dict[str, Any]:
        applied = _apply_config(config_json)
        _check_config(applied, ("DATABRICKS_HOST", "DATABRICKS_TOKEN", "FPL_MANAGER_ID", "DATABRICKS_PIPELINE_PATH"))
        log("Starte full Refresh (alle Spieler - Bronze-Ingestion + Databricks-DAG) ...")
        fetch = _import_reloadable("fetch_fpl_bronze")
        summary = fetch.run_fetch(
            mode="full",
            fpl_token=(fpl_token or "").strip() or None,
            fpl_cookie=(fpl_cookie or "").strip() or None,
            on_log=log,
        )
        log("full Refresh abgeschlossen.")
        return summary

    return _respond(job, log)


def query_sql(sql_statement, config_json):
    """Fuehrt eine SQL-Statement-Execution gegen das Databricks-Warehouse aus."""
    log = _accepts_log(None)

    def job() -> dict[str, Any]:
        applied = _apply_config(config_json)
        _check_config(applied, ("DATABRICKS_HOST", "DATABRICKS_TOKEN", "DATABRICKS_WAREHOUSE_ID"))
        from shared.databricks_rest import DatabricksRestClient, statement_rows

        client = DatabricksRestClient()
        response = client.execute_statement(applied["DATABRICKS_WAREHOUSE_ID"], sql_statement)
        return statement_rows(response)

    return _respond(job, log)


def run_briefing_json(prompt, history_json, conversation_id, config_json, on_log):
    """Fuehrt den Briefing-Agent aus und liefert BriefingResult als JSON-Dict."""
    log = _accepts_log(on_log)

    def job() -> dict[str, Any]:
        applied = _apply_config(config_json)
        _check_config(applied, ("DATABRICKS_HOST", "DATABRICKS_TOKEN", "GENIE_SPACE_ID"))
        try:
            history = json.loads(history_json) if history_json else []
        except (TypeError, ValueError):
            history = []
        if not isinstance(history, list):
            history = []

        log("Starte Briefing-Agent ...")
        agent = _import_reloadable("briefing_agent")
        result = agent.run_briefing(
            prompt,
            previous_user_requests=[str(h) for h in history] or None,
            conversation_id=(conversation_id or "").strip() or None,
            on_progress=lambda msg: log(f"[progress] {msg}"),
        )
        log("Briefing-Agent abgeschlossen.")
        return _asdict(result)

    return _respond(job, log)
