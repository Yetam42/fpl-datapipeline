"""Databricks REST Client auf Basis von `requests` + Stdlib.

Ersetzt `databricks-sdk` und `openai` im gemeinsamen Desktop-/Mobile-Core:
- Volume Files API Upload (/api/2.0/fs/files/...)
- Jobs API `runs/submit` + `runs/get` (Multi-Task-DAG mit `depends_on`)
- SQL Statement Execution API inkl. Polling bis SUCCEEDED
- Genie API (start-conversation, messages, get message, query-result)
- OpenAI-kompatibler `chat_completions()`-Helper inkl. retryable `LLMRequestError`

Bewusst ohne Drittanbieter-Pakete ausser `requests`, damit derselbe Code
spaeter unverändert via Chaquopy in einer Android-App laufen kann.
"""

from __future__ import annotations

import io
import json
import os
import random
import time
from typing import Any, Callable

import requests

DEFAULT_REQUEST_TIMEOUT = 60.0
TERMINAL_STATEMENT_STATES = {"SUCCEEDED", "FAILED", "CANCELED", "CLOSED"}
TERMINAL_MESSAGE_STATES = {"COMPLETED", "FAILED", "CANCELLED"}


class DatabricksApiError(RuntimeError):
    """Nicht-2xx-Antwort oder fehlgeschlagener Databricks-Run."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LLMRequestError(RuntimeError):
    """Fehler beim OpenAI-kompatiblen LLM-Call.

    `retryable=True` markiert transiente Fehler (Timeout/Connection, 429, 5xx),
    die einen erneuten Versuch rechtfertigen; `retryable=False` sind
    definitive Fehler (z. B. 400/401), die nicht wiederholt werden sollten.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


LogFn = Callable[[str], None]


class DatabricksRestClient:
    """Duenner REST-Wrapper um Workspace-Endpunkte mit Personal Access Token."""

    def __init__(
        self,
        host: str | None = None,
        token: str | None = None,
        *,
        timeout: float = DEFAULT_REQUEST_TIMEOUT,
        session: requests.Session | None = None,
    ) -> None:
        self.host = (host or os.environ.get("DATABRICKS_HOST") or "").rstrip("/")
        self.token = (token or os.environ.get("DATABRICKS_TOKEN") or "").strip()
        if not self.host:
            raise ValueError("Databricks host missing (set DATABRICKS_HOST or pass host=...).")
        if not self.token:
            raise ValueError("Databricks token missing (set DATABRICKS_TOKEN or pass token=...).")
        self._timeout = timeout
        self._session = session or requests.Session()

    # ------------------------------------------------------------------ core

    def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        data: Any = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> requests.Response:
        url = path_or_url if path_or_url.startswith("http") else f"{self.host}{path_or_url}"
        request_headers = {"Authorization": f"Bearer {self.token}"}
        if headers:
            request_headers.update(headers)
        resp = self._session.request(
            method,
            url,
            params=params,
            json=json_body,
            data=data,
            headers=request_headers,
            timeout=timeout or self._timeout,
        )
        if resp.status_code >= 400:
            try:
                detail = json.dumps(resp.json(), ensure_ascii=False)
            except ValueError:
                detail = resp.text[:500]
            raise DatabricksApiError(
                f"{method} {url} -> HTTP {resp.status_code}: {detail}",
                status_code=resp.status_code,
            )
        return resp

    # ---------------------------------------------------- Volume Files API

    def upload_volume_file(
        self,
        volume_path: str,
        data: bytes | bytearray | io.BytesIO,
        *,
        overwrite: bool = True,
    ) -> None:
        """PUT auf die Volume Files API (`/Volumes/...`-Pfad, z. B. aus fetch_fpl_bronze)."""
        if not volume_path.startswith("/"):
            raise ValueError("volume_path must start with '/' (e.g. '/Volumes/cat/schema/vol/file.json').")
        params = {"overwrite": "true"} if overwrite else None
        payload = data if isinstance(data, (bytes, bytearray)) else data.getvalue()
        self._request(
            "PUT",
            f"/api/2.0/fs/files{volume_path}",
            params=params,
            data=payload,
            headers={"Content-Type": "application/octet-stream"},
        )

    # ---------------------------------------------------------- Jobs API

    def submit_job_run(self, run_name: str, tasks: list[dict[str, Any]]) -> int:
        """`runs/submit` mit Multi-Task-DAG (`depends_on` zwischen Task-Keys)."""
        resp = self._request(
            "POST",
            "/api/2.1/jobs/runs/submit",
            json_body={"run_name": run_name, "tasks": tasks},
        ).json()
        return int(resp["run_id"])

    def get_run(self, run_id: int) -> dict[str, Any]:
        return self._request("GET", "/api/2.1/jobs/runs/get", params={"run_id": run_id}).json()

    def get_run_output(self, run_id: int) -> dict[str, Any]:
        return self._request(
            "GET", "/api/2.1/jobs/runs/get-output", params={"run_id": run_id}
        ).json()

    def wait_for_run(
        self,
        run_id: int,
        *,
        poll_interval: float = 3.0,
        timeout: float = 3600.0,
        on_log: LogFn = print,
    ) -> dict[str, Any]:
        """Pollt `runs/get` bis TERMINATED und loggt Task-Fortschritt wie im CLI-Skript."""
        task_states: dict[str, str] = {}
        task_start_times: dict[str, float] = {}
        pipeline_start = time.time()

        while True:
            run = self.get_run(run_id)
            for task in run.get("tasks") or []:
                key = task.get("task_key")
                state = task.get("state") or {}
                lc = state.get("life_cycle_state") or "PENDING"
                res = state.get("result_state")

                if task_states.get(key) != lc:
                    task_states[key] = lc
                    if lc == "RUNNING":
                        task_start_times[key] = time.time()
                        on_log(f"[{key}] Starting...")
                    elif lc == "TERMINATED":
                        elapsed = round(time.time() - task_start_times.get(key, pipeline_start), 1)
                        on_log(f"[{key}] Done -> {res} ({elapsed}s)")
                        if res and res != "SUCCESS" and task.get("run_id"):
                            out = self.get_run_output(task["run_id"])
                            if out.get("error"):
                                on_log(f"[{key}] Error: {out['error']}")
                    elif lc in ("SKIPPED", "INTERNAL_ERROR"):
                        on_log(f"[{key}] {lc} ({res})")

            overall = run.get("state") or {}
            overall_lc = overall.get("life_cycle_state") or ""
            if overall_lc in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
                overall_res = overall.get("result_state") or overall_lc
                total_elapsed = round(time.time() - pipeline_start, 1)
                on_log(f"\nPipeline finished: {overall_res} in {total_elapsed}s")
                if overall_res != "SUCCESS":
                    raise DatabricksApiError(
                        f"Databricks pipeline failed: {overall.get('state_message')}"
                    )
                return run

            if timeout and time.time() - pipeline_start > timeout:
                raise TimeoutError(f"Databricks run {run_id} did not finish within {timeout}s.")
            time.sleep(poll_interval)

    # --------------------------------------------- SQL Statement Execution

    def execute_statement(
        self,
        warehouse_id: str,
        statement: str,
        *,
        wait_timeout: str = "10s",
        poll_interval: float = 1.0,
        timeout: float = 120.0,
        disposition: str = "EXTERNAL_LINKS",
    ) -> dict[str, Any]:
        """Fuehrt SQL via Statement Execution API aus und pollt bis SUCCEEDED."""
        body = {
            "warehouse_id": warehouse_id,
            "statement": statement,
            "wait_timeout": wait_timeout,
            "format": "JSON_ARRAY",
            "disposition": disposition,
        }
        resp = self._request("POST", "/api/2.0/sql/statements", json_body=body).json()
        state = ((resp.get("status") or {}).get("state") or "").upper()
        statement_id = resp.get("id") or resp.get("statement_id")
        if state not in TERMINAL_STATEMENT_STATES and statement_id:
            resp = self.wait_for_statement(
                statement_id, poll_interval=poll_interval, timeout=timeout
            )
        state = ((resp.get("status") or {}).get("state") or "").upper()
        if state != "SUCCEEDED":
            err = ((resp.get("status") or {}).get("error") or {}).get("message") or state
            raise DatabricksApiError(f"SQL statement failed: {err}")
        return resp

    def wait_for_statement(
        self,
        statement_id: str,
        *,
        poll_interval: float = 1.0,
        timeout: float = 120.0,
    ) -> dict[str, Any]:
        deadline = time.time() + timeout
        while True:
            stmt = self._request("GET", f"/api/2.0/sql/statements/{statement_id}").json()
            state = ((stmt.get("status") or {}).get("state") or "").upper()
            if state in TERMINAL_STATEMENT_STATES:
                return stmt
            if time.time() > deadline:
                raise TimeoutError(
                    f"Statement {statement_id} did not finish within {timeout}s (state={state})."
                )
            time.sleep(poll_interval)

    # ------------------------------------------------------------ Genie API

    def genie_start_conversation(self, space_id: str, content: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/2.0/genie/spaces/{space_id}/start-conversation",
            json_body={"content": content},
        ).json()

    def genie_create_message(
        self, space_id: str, conversation_id: str, content: str
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/2.0/genie/spaces/{space_id}/conversations/{conversation_id}/messages",
            json_body={"content": content},
        ).json()

    def genie_get_message(
        self, space_id: str, conversation_id: str, message_id: str
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/api/2.0/genie/spaces/{space_id}/conversations/{conversation_id}/messages/{message_id}",
        ).json()

    def genie_wait_for_message(
        self,
        space_id: str,
        conversation_id: str,
        message_id: str,
        *,
        poll_interval: float = 2.0,
        timeout: float = 180.0,
    ) -> dict[str, Any]:
        deadline = time.time() + timeout
        while True:
            msg = self.genie_get_message(space_id, conversation_id, message_id)
            status = (msg.get("status") or "").upper()
            if status in TERMINAL_MESSAGE_STATES:
                if status == "FAILED":
                    err = (msg.get("error") or {}).get("message") or "message failed"
                    raise DatabricksApiError(f"Genie message failed: {err}")
                return msg
            if time.time() > deadline:
                raise TimeoutError(
                    f"Genie message {message_id} did not complete within {timeout}s (status={status})."
                )
            time.sleep(poll_interval)

    def genie_get_attachments(
        self, space_id: str, conversation_id: str, message_id: str
    ) -> list[dict[str, Any]]:
        resp = self._request(
            "GET",
            f"/api/2.0/genie/spaces/{space_id}/conversations/{conversation_id}/messages/{message_id}/attachments",
        ).json()
        if isinstance(resp, list):
            return resp
        return resp.get("attachments") or []

    def genie_get_attachment_query_result(
        self,
        space_id: str,
        conversation_id: str,
        message_id: str,
        attachment_id: str,
        *,
        poll_interval: float = 1.0,
        timeout: float = 60.0,
    ) -> dict[str, Any]:
        """Liefert immer `{"statement_response": {...}}` (pollt ggf. bis SUCCEEDED)."""
        resp = self._request(
            "GET",
            f"/api/2.0/genie/spaces/{space_id}/conversations/{conversation_id}"
            f"/messages/{message_id}/attachments/{attachment_id}/query-result",
        ).json()
        if "statement_response" in resp:
            stmt = resp["statement_response"]
            state = ((stmt.get("status") or {}).get("state") or "").upper()
            if state not in TERMINAL_STATEMENT_STATES:
                statement_id = stmt.get("id") or stmt.get("statement_id")
                if statement_id:
                    stmt = self.wait_for_statement(
                        statement_id, poll_interval=poll_interval, timeout=timeout
                    )
            return {"statement_response": stmt}
        if resp.get("statement_id"):
            stmt = self.wait_for_statement(
                resp["statement_id"], poll_interval=poll_interval, timeout=timeout
            )
            return {"statement_response": stmt}
        return {"statement_response": resp}


def statement_rows(stmt_response: dict[str, Any]) -> dict[str, Any]:
    """Parst eine Statement-Response in `columns`/`rows` (INLINE oder External Links)."""
    manifest = stmt_response.get("manifest") or {}
    schema = manifest.get("schema") or {}
    columns = [c.get("name") for c in schema.get("columns") or []]
    result = stmt_response.get("result") or {}
    rows: list[Any] = []
    data_array = result.get("data_array")
    if data_array is not None:
        rows = list(data_array)
    else:
        for link in result.get("external_links") or []:
            chunk = requests.get(link["external_link"], timeout=DEFAULT_REQUEST_TIMEOUT)
            chunk.raise_for_status()
            rows.extend(chunk.json())
    return {
        "columns": columns,
        "rows": rows,
        "row_count": result.get("total_row_count", len(rows)),
        "truncated": bool(result.get("truncated")),
        "state": ((stmt_response.get("status") or {}).get("state") or "").upper(),
    }


def chat_completions(
    base_url: str,
    api_key: str,
    messages: list[dict[str, str]],
    *,
    model: str,
    temperature: float | None = None,
    timeout: float = 60.0,
    max_attempts: int = 2,
    retryable_statuses: tuple[int, ...] = (429, 500, 502, 503, 504),
    on_attempt: Callable[[int, int], None] | None = None,
    on_retry: Callable[[int, int | None, str, float], None] | None = None,
) -> dict[str, Any]:
    """OpenAI-kompatibler `/chat/completions`-Call mit Retry bei transienten Fehlern.

    - Timeout/Connection-Fehler und HTTP 429/5xx werden bis `max_attempts`
      wiederholt (LLMRequestError mit `retryable=True`, wenn erschöpft).
    - Definitive HTTP-Fehler gehen sofort als LLMRequestError mit
      `retryable=False` raus.
    """
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body: dict[str, Any] = {"model": model, "messages": messages}
    if temperature is not None:
        body["temperature"] = temperature

    last_err: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        if on_attempt:
            on_attempt(attempt, max_attempts)
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_err = exc
            if attempt == max_attempts:
                raise LLMRequestError(
                    f"LLM request to '{model}' failed: {exc}", retryable=True
                ) from exc
            wait_s = 1.5 + random.uniform(0.1, 0.5)
            if on_retry:
                on_retry(attempt, None, str(exc), wait_s)
            time.sleep(wait_s)
            continue

        if resp.status_code < 400:
            return resp.json()

        try:
            detail = resp.json()
        except ValueError:
            detail = resp.text[:500]
        message = f"HTTP {resp.status_code} from '{model}': {detail}"
        if resp.status_code in retryable_statuses and attempt < max_attempts:
            wait_s = 1.5 * attempt + random.uniform(0.1, 0.5)
            if on_retry:
                on_retry(attempt, resp.status_code, message, wait_s)
            time.sleep(wait_s)
            continue
        raise LLMRequestError(
            message,
            status_code=resp.status_code,
            retryable=resp.status_code in retryable_statuses,
        )

    raise LLMRequestError(
        f"LLM request to '{model}' failed after {max_attempts} attempts: {last_err}",
        retryable=True,
    )
