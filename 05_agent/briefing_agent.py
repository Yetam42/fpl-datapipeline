"""FPL Agentic Briefing Pipeline v2 (Databricks Serving Endpoint + Genie + checks.py)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import timedelta
import json
import logging
import os
from pathlib import Path
import random
import re
import sys
import threading
import time
from typing import Any, Callable

from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

SCRIPT_DIR = Path(__file__).resolve().parent
ENV_FILE = SCRIPT_DIR.parent / ".env"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from checks import run_deterministic_checks, verify_briefing_numbers

LOG_FORMAT = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", datefmt="%H:%M:%S")
MAX_ROWS = 50
SOURCE_NOTES = (
    "Data reflects the latest ingested FPL API snapshot — live in-match events, "
    "press conference quotes, training photos, and shot maps are not included."
)


class ListLogHandler(logging.Handler):
    """Thread-safe log handler collecting formatted lines for UI display."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[str] = []
        self._lock = threading.Lock()
        self.setFormatter(LOG_FORMAT)

    def emit(self, record: logging.LogRecord) -> None:
        line = self.format(record)
        with self._lock:
            self.records.append(line)


@dataclass
class BriefingResult:
    report: str
    intent: str
    sub_questions: list[str]
    analytical_checks: list[str]
    evidence: list[dict[str, Any]]
    checks: dict[str, Any]
    grounding_warnings: list[str]
    follow_ups: list[str]
    conversation_id: str | None
    conversation_urls: list[str]
    notes: str
    logs: list[str] = field(default_factory=list)


logger = logging.getLogger("fpl_briefing_agent")
if not logger.handlers:
    _stream_handler = logging.StreamHandler(sys.stdout)
    _stream_handler.setFormatter(LOG_FORMAT)
    logger.addHandler(_stream_handler)
logger.setLevel(logging.INFO)
logger.propagate = False

load_dotenv(dotenv_path=ENV_FILE, override=True)

HOST = os.environ["DATABRICKS_HOST"].rstrip("/")
TOKEN = os.environ["DATABRICKS_TOKEN"]
SPACE_ID = os.environ["GENIE_SPACE_ID"]

OPENAI_BASE_URL = (os.getenv("OPENAI_BASE_URL") or f"{HOST}/serving-endpoints").rstrip("/")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") or TOKEN
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "databricks-gpt-oss-20b")
OPENAI_SYNTHESIS_MODEL = os.getenv("OPENAI_SYNTHESIS_MODEL") or OPENAI_MODEL

w = WorkspaceClient(host=HOST, token=TOKEN)
llm = OpenAI(
    base_url=OPENAI_BASE_URL,
    api_key=OPENAI_API_KEY,
    timeout=60.0,
    max_retries=0,
)


def _extract_text(content: Any) -> str:
    """Extrahiert reinen Text aus OpenAI-Strings oder mehrteiligen gpt-oss-Bloecken."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            btype = block.get("type") if isinstance(block, dict) else getattr(block, "type", None)
            if btype == "reasoning":
                continue
            text = block.get("text") if isinstance(block, dict) else getattr(block, "text", None)
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
        return "\n".join(parts).strip()
    return str(content).strip()


def _parse_json_object(raw: str) -> dict[str, Any]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def call_llm(
    messages: list[dict[str, str]],
    *,
    model: str = OPENAI_MODEL,
    temperature: float = 0.0,
    stage: str = "llm",
) -> str:
    """Ruft den Databricks Serving Endpoint mit sauberem Retry bei transienten Fehlern auf."""
    retryable = {429, 500, 502, 503, 504}
    last_err: Exception | None = None

    for attempt in range(1, 3):
        t0 = time.perf_counter()
        logger.info("[%s] Calling '%s' (attempt %d/2)...", stage, model, attempt)
        try:
            resp = llm.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
            )
            text = _extract_text(resp.choices[0].message.content)
            usage = getattr(resp, "usage", None)
            token_info = (
                f"tokens={usage.prompt_tokens}/{usage.completion_tokens}"
                if usage and getattr(usage, "prompt_tokens", None) is not None
                else "tokens=n/a"
            )
            logger.info(
                "[%s] Success in %.2fs (%s, chars=%d)",
                stage, time.perf_counter() - t0, token_info, len(text),
            )
            return text
        except (APITimeoutError, APIConnectionError) as exc:
            last_err = exc
            logger.warning("[%s] Timeout/connection error on '%s': %s", stage, model, exc)
            if attempt == 2:
                break
            time.sleep(1.5 + random.uniform(0.1, 0.5))
        except APIStatusError as exc:
            last_err = exc
            if exc.status_code not in retryable or attempt == 2:
                logger.error("[%s] HTTP %s from '%s': %s", stage, exc.status_code, model, exc)
                raise
            wait_s = 1.5 * attempt + random.uniform(0.1, 0.5)
            logger.warning("[%s] HTTP %s from '%s'; retry in %.1fs...", stage, exc.status_code, model, wait_s)
            time.sleep(wait_s)

    raise RuntimeError(f"Serving endpoint '{model}' failed at stage '{stage}': {last_err}")


PLANNER_SYSTEM_PROMPT = """
You are an FPL analytics planner sitting in front of a governed Databricks Genie analyst.
Do NOT answer the user question, do NOT write SQL, and do NOT invent player names or statistics.

Genie has curated semantic sources for:
- The manager's own current 15-player squad (slot, starter/captain/vice flags, availability, suspension risk, selling/current price, bank, free transfers, available chips, Horizon Index 3GW, xPts Next Match, xPts Next 3GW, selection probability, form, next 3 opponents/FDR).
- Pre-validated legal 1-for-1 transfer upgrades for the manager's squad.
- League-wide Premier League player scouting, comparisons, and position metrics (including Goals Prevented, Saves per 90, Defensive Contributions per 90, xGI per 90, Horizon Index 3GW, xPts Next Match, xPts Next 3GW, Horizon Value Index).
- Manager gameweek history (gw points, net points, average score, bench points, transfer hits, overall rank).

Genie does NOT have: live press conference quotes, training photos, transfer rumors, shot maps/heatmaps, in-match commentary, or rival managers' private squads.

Return ONLY a valid JSON object with these keys:
{
  "intent": "lineup_audit" | "transfer_advice" | "scouting" | "comparison" | "wildcard" | "history" | "general" | "out_of_scope",
  "out_of_scope_reason": string or null,
  "sub_questions": [1 to 4 concise natural-language questions for Genie; empty list if out_of_scope],
  "analytical_checks": [0 to 3 short analytical checks or risks worth highlighting]
}

Planning rules:
- Use `previous_user_requests` ONLY to resolve follow-ups (e.g. "What about defenders?", "And under £6.5m?"). Keep every question standalone and preserve explicit prices, positions, player names, and periods.
- For starting lineup, captaincy, bench order, squad audit, or transfer advice, ask Genie for (1) the full current 15-player squad including bank, free transfers, chips, availability, suspension risk, Horizon Index 3GW, xPts Next Match, xPts Next 3GW, selection probability, form, and next 3 fixtures, and (2) the top legal 1-for-1 transfer upgrades.
- For a targeted injury/suspension-only question, ask Genie ONLY for injured, doubtful, or suspension-risk players in the current squad (1 question).
- For a fresh 15-player Wildcard/Free Hit build, ask 1 scouting question per position (GKP, DEF, MID, FWD) for available nailed players.
- For a simple follow-up or single comparison, keep it to 1 focused question so Genie can reuse the active thread.
- Do NOT write column names with backticks or SQL syntax — write clear analyst questions in the user's scope.
- CRITICAL: When querying the manager's current squad, NEVER add any filter on selection probability, minutes, status, or availability — explicitly ask for ALL 15 squad players including backup GK, injured, suspended, and benched players.
- When the user mentions specific players or challenges a lineup/bench decision (e.g. "leaving Mateta and Jackson on the bench"), keep those exact player names in `analytical_checks` so synthesis directly evaluates moving them in vs leaving them on the bench.
- When querying the manager's current squad (`my_squad_metrics`), request ALL 15 players (NEVER filter on selection probability, status, or index) including `Chance of Playing`, `Season Yellow Cards`, `Season Red Cards`, `Next 1 Opponent`, `Next 3 Opponents`, `Selected By Percent`, `Horizon Index 3GW`, `xPts Next Match`, and `xPts Next 3GW`.
""".strip()


def plan_queries(
    user_prompt: str,
    previous_user_requests: list[str] | None = None,
) -> dict[str, Any]:
    """Zerlegt die Anfrage strukturiert in 0–4 Genie-Fragen (nur User-Historie, kein Schema-Dump)."""
    payload = {
        "previous_user_requests": list(previous_user_requests or [])[-6:],
        "current_request": user_prompt,
    }
    try:
        raw = call_llm(
            messages=[
                {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            model=OPENAI_MODEL,
            temperature=0.0,
            stage="plan",
        )
        plan = _parse_json_object(raw)
        intent = str(plan.get("intent") or "general").strip().lower()
        sub_qs = [str(q).strip() for q in (plan.get("sub_questions") or []) if str(q).strip()][:4]
        checks = [str(c).strip() for c in (plan.get("analytical_checks") or []) if str(c).strip()][:3]
        out_reason = plan.get("out_of_scope_reason")

        if intent != "out_of_scope" and not sub_qs:
            sub_qs = [user_prompt]

        logger.info("[plan] intent=%s | %d sub-question(s)", intent, len(sub_qs))
        for i, q in enumerate(sub_qs, start=1):
            logger.info("  Q%d: %s", i, q)
        return {
            "intent": intent,
            "out_of_scope_reason": str(out_reason).strip() if out_reason else None,
            "sub_questions": sub_qs,
            "analytical_checks": checks,
        }
    except Exception as exc:
        logger.warning("[plan] JSON planning failed (%s); falling back to direct Genie question.", exc)
        return {
            "intent": "general",
            "out_of_scope_reason": None,
            "sub_questions": [user_prompt],
            "analytical_checks": [],
        }


def ask_genie(
    question: str,
    idx: int = 1,
    total: int = 1,
    continue_conversation_id: str | None = None,
) -> dict[str, Any]:
    """Sendet eine Frage an Databricks Genie und sammelt Evidenz (SQL, Spalten, max. 50 Rows, URL)."""
    t0 = time.perf_counter()
    mode = f"follow-up on {continue_conversation_id}" if continue_conversation_id else "new conversation"
    logger.info("[genie %d/%d] Sending (%s)...", idx, total, mode)

    try:
        if continue_conversation_id:
            msg = w.genie.create_message_and_wait(
                space_id=SPACE_ID,
                conversation_id=continue_conversation_id,
                content=question,
                timeout=timedelta(minutes=3),
            )
        else:
            msg = w.genie.start_conversation_and_wait(
                space_id=SPACE_ID,
                content=question,
                timeout=timedelta(minutes=3),
            )

        conv_id = msg.conversation_id
        msg_id = getattr(msg, "id", None) or getattr(msg, "message_id", None)
        conv_url = f"{HOST}/genie/rooms/{SPACE_ID}/chats/{conv_id}" if conv_id else ""
        logger.info("[genie %d/%d] Responded in %.2fs (conversation_id=%s)", idx, total, time.perf_counter() - t0, conv_id)

        output: dict[str, Any] = {
            "question": question,
            "conversation_id": conv_id,
            "conversation_url": conv_url,
            "summary": "",
            "sql": "",
            "columns": [],
            "rows": [],
            "total_rows": 0,
            "truncated": False,
        }

        summaries: list[str] = []
        for att in msg.attachments or []:
            if att.text and att.text.content:
                summaries.append(att.text.content.strip())
            if att.query and att.query.query and att.attachment_id and msg_id:
                output["sql"] = att.query.query.strip()
                logger.info("[genie %d/%d] SQL: %s", idx, total, " ".join(output["sql"].split()))
                res = w.genie.get_message_attachment_query_result(
                    space_id=SPACE_ID,
                    conversation_id=conv_id,
                    message_id=msg_id,
                    attachment_id=att.attachment_id,
                )
                stmt = res.statement_response
                if stmt and stmt.manifest and stmt.manifest.schema and stmt.result and stmt.result.data_array:
                    cols = [c.name for c in (stmt.manifest.schema.columns or [])]
                    all_rows = stmt.result.data_array or []
                    output["columns"] = cols
                    output["total_rows"] = len(all_rows)
                    output["truncated"] = len(all_rows) > MAX_ROWS
                    output["rows"] = [dict(zip(cols, r)) for r in all_rows[:MAX_ROWS]]
                    logger.info(
                        "[genie %d/%d] Fetched %d/%d row(s) (truncated=%s)",
                        idx, total, len(output["rows"]), output["total_rows"], output["truncated"],
                    )
                else:
                    logger.warning("[genie %d/%d] Query returned 0 rows.", idx, total)

        output["summary"] = "\n\n".join(summaries).strip()
        return output
    except Exception as exc:
        logger.error("[genie %d/%d] Genie call failed: %s", idx, total, exc)
        return {
            "question": question,
            "conversation_id": continue_conversation_id,
            "conversation_url": "",
            "summary": "",
            "sql": "",
            "columns": [],
            "rows": [],
            "total_rows": 0,
            "truncated": False,
            "error": str(exc),
        }


def _extract_follow_ups(markdown_text: str) -> list[str]:
    match = re.search(
        r"###\s*(?:Suggested Follow-?ups?|Follow-?up Questions?)\s*\n(.*)",
        markdown_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return []
    items: list[str] = []
    for line in match.group(1).splitlines():
        m = re.match(r"^\s*(?:[-*•]|\d+[.)])\s+(.+?)\s*$", line)
        if m:
            q = m.group(1).strip().strip('"').strip("'")
            if q:
                items.append(q)
    return items[:3]


def _synthesize_report(
    user_prompt: str,
    plan: dict[str, Any],
    evidence: list[dict[str, Any]],
    computed_checks: dict[str, Any],
) -> tuple[str, list[str]]:
    compact_evidence = [
        {
            "question": item["question"],
            "summary": item.get("summary", ""),
            "row_count": len(item.get("rows") or []),
            "truncated": item.get("truncated", False),
            "rows": item.get("rows") or [],
            **({"error": item["error"]} if item.get("error") else {}),
        }
        for item in evidence
    ]

    skill_instructions = load_skill_body(plan["intent"])
    skill_block = f"Task Skill Guidelines:\n{skill_instructions}\n\n" if skill_instructions else ""

    synthesis_prompt = (
        "You are a concise, grounded Fantasy Premier League analyst. "
        "Answer STRICTLY using the verified Genie Evidence and Pre-Computed Python Checks below. "
        "Never invent players, prices, injuries, return dates, fixtures, or statistics.\n\n"
        f"{skill_block}"
        "Strict accuracy rules:\n"
        "1. Distinguish metrics strictly: `horizon_index_3gw` (0-100) is a relative 3-GW composite rating (NOT expected points). "
        "`xpts_next_match` is Poisson expected points for the NEXT SINGLE fixture; `xpts_next_3gw` is the 3-GW total.\n"
        "2. If `computed_checks.optimal_xi` includes a `formation`, present EXACTLY that formation, "
        "Starting XI, Bench order (Sub GK + Sub 1..3), Captain, and Vice-Captain — do NOT rearrange them. "
        "If `changes_vs_current` is present, directly answer any player-specific bench/starter question.\n"
        "3. If `computed_checks.transfer_summary` is present, cite `free_transfers_available` and `transfer_budget_note` verbatim — "
        "NEVER interpret `free_transfers_available` as already used. Highlight `in_suspension_risk` / `in_yellow_cards` for incoming targets, "
        "while treating owned-player suspension risk as informational only.\n"
        "4. If `computed_checks.hold_vs_sell` is non-empty, cite its `verdict` and key reasoning before suggesting replacing that flagged player.\n"
        "5. Report any `computed_checks.data_warnings` clearly. Never hide missing or empty results (0 rows); "
        "if `news`, `net_transfers_event`, or price predictions are absent, state that briefly without inventing values.\n"
        "6. For a Wildcard/fresh 15-player build, enforce 2 GKP, 5 DEF, 5 MID, 3 FWD, <= £100.0m, max 3 per club.\n"
        "7. Reply ENTIRELY in the same language as the User Request — including headings, labels, caveats, and `### Suggested Follow-ups`.\n"
        "8. End with a section titled `### Suggested Follow-ups` containing 2 to 3 short, concrete follow-up questions as bullet points.\n\n"
        f"User Request: {user_prompt}\n"
        f"Detected Intent: {plan['intent']}\n"
        f"Planned Analytical Checks: {json.dumps(plan['analytical_checks'], ensure_ascii=False)}\n\n"
        f"Pre-Computed Python Checks (authoritative):\n{json.dumps(computed_checks, separators=(',', ':'), ensure_ascii=False)}\n\n"
        f"Verified Genie Evidence:\n{json.dumps(compact_evidence, separators=(',', ':'), ensure_ascii=False)}"
    )

    try:
        report = call_llm(
            messages=[{"role": "user", "content": synthesis_prompt}],
            model=OPENAI_SYNTHESIS_MODEL,
            temperature=0.1,
            stage="synthesis",
        )
        if not report:
            raise RuntimeError("Empty synthesis response.")
        return report, _extract_follow_ups(report)
    except Exception as exc:
        logger.error("Synthesis failed; falling back to verified Genie summaries: %s", exc)
        fallback_parts = [
            f"> Synthesis model temporarily unavailable ({exc}). Showing verified Databricks Genie results directly:"
        ]
        for idx, item in enumerate(evidence, start=1):
            block = f"**[G{idx}] {item['question']}**"
            if item.get("summary"):
                block += f"\n\n{item['summary']}"
            elif item.get("rows"):
                block += f"\n\n```json\n{json.dumps(item['rows'][:10], indent=2, ensure_ascii=False)}\n```"
            elif item.get("error"):
                block += f"\n\nError: `{item['error']}`"
            fallback_parts.append(block)
        return "\n\n".join(fallback_parts), []

def run_briefing(
    user_prompt: str,
    *,
    previous_user_requests: list[str] | None = None,
    conversation_id: str | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> BriefingResult:
    """Fuehrt die komplette Agentic-Pipeline aus und liefert ein strukturiertes BriefingResult."""
    capture = ListLogHandler()
    logger.addHandler(capture)
    t0 = time.perf_counter()

    def _progress(msg: str) -> None:
        logger.info("[progress] %s", msg)
        if on_progress:
            on_progress(msg)

    try:
        logger.info("=== Starting FPL Briefing Pipeline v2 (model=%s) ===", OPENAI_MODEL)
        _progress("Planning analytical queries...")
        plan = plan_queries(user_prompt, previous_user_requests=previous_user_requests)

        if plan["intent"] == "out_of_scope":
            reason = plan.get("out_of_scope_reason") or (
                "Diese Daten liegen nicht im FPL-Data-Warehouse vor (nur FPL-API-Snapshot: "
                "Kader, Preise, Verletzungsstatus, Horizon Index 3GW, legale Transfers, Scouting und Gameweek-Historie)."
            )
            follow_ups = [
                "Zeige mir Verletzungs- und Sperrenrisiken in meinem aktuellen Kader.",
                "Welche legalen 1-for-1-Transfers bringen den hoechsten Horizon Index 3GW Gain?",
            ]
            msg = (
                f"**Nicht in den Daten enthalten:** {reason}\n\n"
                "### Suggested Follow-ups\n"
                + "\n".join(f"- {q}" for q in follow_ups)
            )
            return BriefingResult(
                report=msg,
                intent="out_of_scope",
                sub_questions=[],
                analytical_checks=[],
                evidence=[],
                checks={"intent": "out_of_scope", "badges": ["ℹ Out-of-scope erkannt"], "data_warnings": []},
                grounding_warnings=[],
                follow_ups=follow_ups,
                conversation_id=conversation_id,
                conversation_urls=[],
                notes=SOURCE_NOTES,
                logs=list(capture.records),
            )

        sub_qs = plan["sub_questions"]
        _progress(f"Querying Databricks Genie ({len(sub_qs)} {'query' if len(sub_qs) == 1 else 'parallel queries'})...")

        if len(sub_qs) == 1:
            evidence = [ask_genie(sub_qs[0], idx=1, total=1, continue_conversation_id=conversation_id)]
        else:
            # Mehrere Teilfragen parallel jeweils in eigener Genie-Conversation (kein Thread-Konflikt)
            with ThreadPoolExecutor(max_workers=min(len(sub_qs), 4)) as ex:
                futures = [
                    ex.submit(ask_genie, q, i, len(sub_qs), None)
                    for i, q in enumerate(sub_qs, start=1)
                ]
                evidence = [f.result() for f in futures]

        _progress("Running deterministic FPL rule checks...")
        computed_checks = run_deterministic_checks(plan["intent"], evidence)

        _progress("Synthesizing grounded briefing...")
        report, follow_ups = _synthesize_report(user_prompt, plan, evidence, computed_checks)

        grounding_warnings = verify_briefing_numbers(report, evidence, computed_checks, user_prompt=user_prompt)
        if not grounding_warnings:
            computed_checks.setdefault("badges", []).append("✓ Grounding-Check OK")
        else:
            computed_checks.setdefault("badges", []).append(f"⚠ {len(grounding_warnings)} Grounding-Hinweis(e)")
            for w_msg in grounding_warnings:
                logger.warning("[grounding] %s", w_msg)

        primary_conv_id = next((it.get("conversation_id") for it in evidence if it.get("conversation_id")), conversation_id)
        conv_urls = [it["conversation_url"] for it in evidence if it.get("conversation_url")]

        logger.info("=== Pipeline v2 completed in %.2fs ===", time.perf_counter() - t0)
        return BriefingResult(
            report=report,
            intent=plan["intent"],
            sub_questions=sub_qs,
            analytical_checks=plan["analytical_checks"],
            evidence=evidence,
            checks=computed_checks,
            grounding_warnings=grounding_warnings,
            follow_ups=follow_ups,
            conversation_id=primary_conv_id,
            conversation_urls=conv_urls,
            notes=SOURCE_NOTES,
            logs=list(capture.records),
        )
    finally:
        logger.removeHandler(capture)


def generate_briefing_with_logs(user_prompt: str) -> tuple[str, list[str]]:
    """Rueckwaertskompatibler Wrapper fuer das bestehende 05_agent/app.py."""
    res = run_briefing(user_prompt)
    return res.report, res.logs


def generate_briefing(user_prompt: str) -> str:
    """CLI-kompatibler Wrapper."""
    return run_briefing(user_prompt).report

SKILLS_DIR = SCRIPT_DIR / "skills"
INTENT_TO_SKILL = {
    "lineup_audit": "lineup-audit",
    "transfer_advice": "transfer-scout",
    "scouting": "transfer-scout",
    "comparison": "transfer-scout",
    "wildcard": "wildcard-planner",
}


def load_skill_body(intent: str) -> str:
    """Laedt nur das passende SKILL.md ohne YAML-Frontmatter fuer den erkannten Intent."""
    skill_name = INTENT_TO_SKILL.get(intent)
    if not skill_name:
        return ""
    skill_file = SKILLS_DIR / skill_name / "SKILL.md"
    if not skill_file.exists():
        return ""
    content = skill_file.read_text(encoding="utf-8").strip()
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) == 3:
            content = parts[2].strip()
    logger.info("[skill] Loaded '%s' (%d chars)", skill_name, len(content))
    return content


if __name__ == "__main__":
    history: list[str] = []
    conv_id: str | None = None
    print("FPL Briefing Agent v2 (leere Eingabe zum Beenden)\n")
    while True:
        prompt = input("FPL > ").strip()
        if not prompt:
            break
        result = run_briefing(prompt, previous_user_requests=history, conversation_id=conv_id)
        history.append(prompt)
        conv_id = result.conversation_id
        print("\n" + "=" * 60)
        print(f"Intent: {result.intent} | Badges: {' · '.join(result.checks.get('badges') or [])}")
        print("=" * 60 + "\n")
        print(result.report)
        if result.grounding_warnings:
            print("\nGrounding-Hinweise:")
            for gw in result.grounding_warnings:
                print(f"  - {gw}")
        if result.conversation_urls:
            print("\nGenie Links:")
            for url in result.conversation_urls:
                print(f"  - {url}")
        print()
