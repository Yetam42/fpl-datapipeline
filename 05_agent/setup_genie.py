"""CLI zum Inspizieren, Validieren und Deployen des FPL Databricks Genie Space."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem, StatementState
from dotenv import load_dotenv, set_key

SCRIPT_DIR = Path(__file__).resolve().parent
ENV_FILE = SCRIPT_DIR.parent / ".env"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from genie_space import (  # noqa: E402
    BENCHMARKS,
    EXAMPLES,
    SPACE_DESCRIPTION,
    SPACE_TITLE,
    build_serialized_space,
)


def load_env_and_client() -> tuple[WorkspaceClient, str, str]:
    load_dotenv(dotenv_path=ENV_FILE, override=True)
    host = os.environ["DATABRICKS_HOST"].rstrip("/")
    token = os.environ["DATABRICKS_TOKEN"]
    warehouse_id = os.environ["DATABRICKS_WAREHOUSE_ID"]
    space_id = os.getenv("GENIE_SPACE_ID", "").strip()
    return WorkspaceClient(host=host, token=token), warehouse_id, space_id


def inspect_space(client: WorkspaceClient, space_id: str) -> str:
    """Sichert den aktuellen Genie Space als Backup-JSON und erkennt das data_sources-Schema."""
    if not space_id:
        raise SystemExit("GENIE_SPACE_ID fehlt in .env — nichts zu inspizieren.")

    space = client.genie.get_space(space_id=space_id, include_serialized_space=True)
    raw = space.serialized_space or "{}"
    parsed = json.loads(raw)

    backup_path = SCRIPT_DIR / "genie_space_backup.json"
    backup_path.write_text(json.dumps(parsed, indent=2, ensure_ascii=False), encoding="utf-8")

    ds_keys = list((parsed.get("data_sources") or {}).keys())
    mv_bucket = "metric_views" if "metric_views" in ds_keys else "tables"
    print(f"Space: {space.title} ({space_id})")
    print(f"Schema-Version: {parsed.get('version')}")
    print(f"data_sources-Keys: {ds_keys} -> erkanntes Metric-View-Bucket: '{mv_bucket}'")
    print(f"Backup gespeichert unter: {backup_path}")
    return mv_bucket


def validate_sql_queries(client: WorkspaceClient, warehouse_id: str) -> None:
    """Führt alle Examples und Benchmarks (mit Parameter-Defaults) auf dem Warehouse aus."""
    checks: list[tuple[str, str, str, list[dict[str, Any]]]] = []
    for idx, ex in enumerate(EXAMPLES, start=1):
        checks.append((f"Example {idx}", ex["question"], ex["sql"], ex.get("parameters") or []))
    for idx, bench in enumerate(BENCHMARKS, start=1):
        checks.append((f"Benchmark {idx}", bench["question"], bench["sql"], []))

    total = len(checks)
    failures: list[tuple[str, str]] = []

    print(f"Validiere {total} SQL-Queries gegen Warehouse '{warehouse_id}'...\n", flush=True)
    for i, (label, question, sql, params) in enumerate(checks, start=1):
        param_items = [
            StatementParameterListItem(
                name=p["name"],
                value=str(p["default_value"]["values"][0]),
                type=p["type_hint"],
            )
            for p in params
        ]
        try:
            resp = client.statement_execution.execute_statement(
                warehouse_id=warehouse_id,
                statement=sql,
                parameters=param_items or None,
                wait_timeout="50s",
                row_limit=5,
            )
            deadline = time.time() + 120
            while resp.status and resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
                if time.time() > deadline:
                    raise TimeoutError("SQL-Execution lief in 120s-Timeout.")
                time.sleep(2)
                resp = client.statement_execution.get_statement(resp.statement_id)

            if resp.status and resp.status.state == StatementState.SUCCEEDED:
                row_count = len((resp.result.data_array or [])) if resp.result else 0
                print(f"  [OK {i:>2}/{total}] {label:<12} | rows={row_count} | {question[:60]}", flush=True)
            else:
                err = resp.status.error.message if (resp.status and resp.status.error) else str(resp.status)
                print(f"  [FAIL {i:>2}/{total}] {label:<12} | {err}", flush=True)
                failures.append((label, err))
        except Exception as exc:
            print(f"  [FAIL {i:>2}/{total}] {label:<12} | {exc}", flush=True)
            failures.append((label, str(exc)))

    if failures:
        print(f"\nAbbruch: {len(failures)}/{total} SQL-Queries fehlgeschlagen:")
        for label, err in failures:
            print(f"  - {label}: {err}")
        raise SystemExit(1)

    print(f"\nValidated SQL {total}/{total} erfolgreich.\n", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="FPL Genie Space as Code")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", action="store_true", help="Aktuellen Space sichern & JSON-Struktur prüfen")
    mode.add_argument("--dry-run", action="store_true", help="Ziel-JSON lokal nach genie_space_preview.json schreiben")
    mode.add_argument("--validate", action="store_true", help="Alle Example- & Benchmark-SQLs testen")
    mode.add_argument("--create", action="store_true", help="Neuen Genie Space erstellen & ID in .env schreiben")
    mode.add_argument("--update", action="store_true", help="Bestehenden Genie Space gezielt überschreiben")
    parser.add_argument(
        "--mv-bucket",
        choices=["auto", "tables", "metric_views"],
        default="auto",
        help="Wo Metric Views in data_sources landen (auto liest aus bestehendem Space oder nutzt 'tables').",
    )
    parser.add_argument("--skip-validation", action="store_true", help="SQL-Vorabcheck überspringen (nicht empfohlen)")
    args = parser.parse_args()

    client, warehouse_id, space_id = load_env_and_client()

    if args.inspect:
        inspect_space(client, space_id)
        return

    if args.validate:
        validate_sql_queries(client, warehouse_id)
        return

    mv_bucket = args.mv_bucket
    if mv_bucket == "auto":
        if space_id and args.update:
            mv_bucket = inspect_space(client, space_id)
        else:
            mv_bucket = "tables"

    payload = build_serialized_space(metric_view_bucket=mv_bucket)
    serialized = json.dumps(payload, ensure_ascii=False)

    if args.dry_run:
        preview_path = SCRIPT_DIR / "genie_space_preview.json"
        preview_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"Preview gespeichert ({mv_bucket}): {preview_path} "
            f"({len(EXAMPLES)} Examples, {len(BENCHMARKS)} Benchmarks)"
        )
        return

    if not args.skip_validation:
        validate_sql_queries(client, warehouse_id)

    if args.create:
        space = client.genie.create_space(
            warehouse_id=warehouse_id,
            title=SPACE_TITLE,
            description=SPACE_DESCRIPTION,
            serialized_space=serialized,
        )
        set_key(str(ENV_FILE), "GENIE_SPACE_ID", space.space_id)
        print(
            f"Neuer Genie Space erstellt: {space.space_id}\n"
            f"Saved {len(EXAMPLES)} SQL examples and {len(BENCHMARKS)} benchmark questions.\n"
            f"GENIE_SPACE_ID in {ENV_FILE} aktualisiert."
        )
        return

    if args.update:
        if not space_id:
            raise SystemExit("GENIE_SPACE_ID fehlt in .env — nutze stattdessen --create.")
        client.genie.update_space(
            space_id=space_id,
            warehouse_id=warehouse_id,
            title=SPACE_TITLE,
            description=SPACE_DESCRIPTION,
            serialized_space=serialized,
        )
        print(
            f"Genie Space {space_id} aktualisiert ({mv_bucket}): "
            f"{len(EXAMPLES)} SQL examples, {len(BENCHMARKS)} benchmark questions."
        )


if __name__ == "__main__":
    main()
