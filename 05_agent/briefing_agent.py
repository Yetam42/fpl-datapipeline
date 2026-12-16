from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import random
import sys
import threading
import time
from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError, APITimeoutError, BadRequestError, OpenAI

LOG_FORMAT = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", datefmt="%H:%M:%S")


class ListLogHandler(logging.Handler):
    """Thread-safe log handler that collects formatted lines for UI display."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[str] = []
        self._lock = threading.Lock()
        self.setFormatter(LOG_FORMAT)

    def emit(self, record: logging.LogRecord) -> None:
        line = self.format(record)
        with self._lock:
            self.records.append(line)


logger = logging.getLogger("fpl_briefing_agent")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(LOG_FORMAT)
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False

env_path = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(dotenv_path=env_path, override=True)

HOST = os.environ["DATABRICKS_HOST"].rstrip("/")
TOKEN = os.environ["DATABRICKS_TOKEN"]
SPACE_ID = os.environ["GENIE_SPACE_ID"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

w = WorkspaceClient(host=HOST, token=TOKEN)
llm = OpenAI(
    api_key=GEMINI_API_KEY,
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    timeout=45.0,
    max_retries=0,
)

_DEAD_MODELS: set[str] = set()
_NO_REASONING_MODELS: set[str] = set()


def resolve_models(client: OpenAI) -> list[str]:
    """Builds a balanced fallback chain interleaving newest Flash and Flash-Lite models."""
    skip_keywords = (
        "tts", "image", "embedding", "audio", "robotics",
        "computer-use", "veo", "lyria", "omni", "latest",
    )
    available = [
        m.id.removeprefix("models/")
        for m in client.models.list()
        if not any(k in m.id.lower() for k in skip_keywords)
    ]
    if not available:
        raise RuntimeError("No text-generation models available on Gemini endpoint.")

    ordered: list[str] = []
    preferred = os.getenv("LLM_MODEL", "").removeprefix("models/")
    if preferred and preferred in available:
        ordered.append(preferred)

    stable_flash = sorted(
        [
            m for m in available
            if "flash" in m.lower() and "lite" not in m.lower() and "preview" not in m.lower() and "exp" not in m.lower()
        ],
        reverse=True,
    )
    flash_lite = sorted(
        [m for m in available if "flash-lite" in m.lower() and "preview" not in m.lower()],
        reverse=True,
    )
    pro_models = sorted(
        [m for m in available if "pro" in m.lower() and "preview" not in m.lower()],
        reverse=True,
    )

    for idx in range(max(len(stable_flash), len(flash_lite))):
        if idx < len(stable_flash) and stable_flash[idx] not in ordered:
            ordered.append(stable_flash[idx])
        if idx < len(flash_lite) and flash_lite[idx] not in ordered:
            ordered.append(flash_lite[idx])

    for group in (pro_models, sorted(available, reverse=True)):
        for m in group:
            if m not in ordered:
                ordered.append(m)

    chain = ordered[:6]
    logger.info("Using model fallback chain: %s", chain)
    return chain


LLM_MODELS = resolve_models(llm)


def call_gemini_with_fallback(
    messages: list[dict],
    temperature: float = 0.2,
    stage: str = "llm",
) -> str:
    """Calls Gemini with optional minimal reasoning hint, backoff, and model fallback."""
    retryable_codes = {429, 500, 502, 503, 504}
    last_error: Exception | None = None
    active_models = [m for m in LLM_MODELS if m not in _DEAD_MODELS] or LLM_MODELS

    for model_idx, model_name in enumerate(active_models, start=1):
        use_reasoning_hint = model_name not in _NO_REASONING_MODELS
        attempt = 1
        while attempt <= 2:
            t0 = time.perf_counter()
            logger.info(
                "[%s] Calling '%s' (model %d/%d, attempt %d/2, reasoning_hint=%s)...",
                stage, model_name, model_idx, len(active_models), attempt, use_reasoning_hint,
            )
            try:
                kwargs: dict = {
                    "model": model_name,
                    "messages": messages,
                    "temperature": temperature,
                }
                if use_reasoning_hint:
                    kwargs["reasoning_effort"] = "minimal"

                resp = llm.chat.completions.create(**kwargs)
                content = resp.choices[0].message.content or ""
                logger.info(
                    "[%s] Success from '%s' in %.2fs (chars=%d)",
                    stage, model_name, time.perf_counter() - t0, len(content),
                )
                return content
            except BadRequestError as exc:
                last_error = exc
                logger.warning(
                    "[%s] HTTP 400 from '%s' (reasoning_hint=%s): %s",
                    stage, model_name, use_reasoning_hint, exc,
                )
                if use_reasoning_hint:
                    _NO_REASONING_MODELS.add(model_name)
                    use_reasoning_hint = False
                    logger.info("[%s] Retrying '%s' without reasoning_effort...", stage, model_name)
                    continue
                logger.warning("[%s] Skipping '%s' due to HTTP 400; switching model...", stage, model_name)
                break
            except (APITimeoutError, APIConnectionError) as exc:
                last_error = exc
                logger.warning(
                    "[%s] Timeout/connection error on '%s' after %.2fs; switching model...",
                    stage, model_name, time.perf_counter() - t0,
                )
                break
            except APIStatusError as exc:
                last_error = exc
                if exc.status_code == 404:
                    _DEAD_MODELS.add(model_name)
                    logger.warning("[%s] '%s' returned HTTP 404; skipping permanently.", stage, model_name)
                    break
                if exc.status_code == 429:
                    logger.warning("[%s] '%s' rate-limited (HTTP 429); switching model immediately...", stage, model_name)
                    break
                if exc.status_code not in retryable_codes:
                    logger.error(
                        "[%s] Non-retryable HTTP %s from '%s': %s",
                        stage, exc.status_code, model_name, exc,
                    )
                    raise
                wait_s = (1.5 * attempt) + random.uniform(0.1, 0.5)
                logger.warning(
                    "[%s] HTTP %s from '%s' (attempt %d/2). Retrying in %.1fs...",
                    stage, exc.status_code, model_name, attempt, wait_s,
                )
                time.sleep(wait_s)
                attempt += 1

    raise RuntimeError(f"All Gemini fallback models overloaded or unavailable: {last_error}")


def decompose_question(user_prompt: str) -> list[str]:
    """Routes standard squad/lineup/transfer prompts deterministically; uses LLM only for custom queries."""
    prompt_lower = user_prompt.lower()
    squad_keywords = (
        "starting", "lineup", "line up", "line-up", "captain", "bench",
        "my squad", "my team", "audit", "transfer", "chip", "who should i play", "who should i start",
    )
    is_wildcard_build = any(k in prompt_lower for k in ("wildcard", "free hit", "from scratch", "new squad"))

    if any(k in prompt_lower for k in squad_keywords) and not is_wildcard_build:
        questions = [
            (
                "From my_squad_metrics where Is Current Squad is true, show Player Name, Position, Team Short, "
                "Squad Slot, Is Starter, Is Captain, Is Vice Captain, Status, Suspension Risk, "
                "Horizon Score, Selection Probability, Current Form, Next 3 Opponents, Next 3 Avg FDR, "
                "Bank, Free Transfers, and Available Chips ordered by Squad Slot ascending."
            ),
            (
                "From gold_transfer_recommendations, show the top 10 rows ordered by horizon_score_gain descending "
                "including out_name, out_team, position, out_selling_price_m, out_horizon_score, "
                "in_name, in_team, in_price_m, in_form, in_next_3, in_horizon_score, "
                "horizon_score_gain, and remaining_bank_m."
            ),
        ]
        logger.info("[decompose] Fast-path matched standard squad/transfer prompt (%d queries, 0 LLM calls).", len(questions))
        return questions

    system_msg = (
        "You are an FPL analytics planner. Break the user's request into 2 to 4 concise, "
        "data-specific questions for a Databricks Genie space containing four Gold sources:\n"
        "1. `my_squad_metrics` (filter `Is Current Squad` = true; Dimensions: Squad Slot, Is Starter, "
        "Is Captain, Is Vice Captain, Player Name, Position, Team Short, Status, Suspension Risk, "
        "Next 3 Opponents, Available Chips; Measures: Selling Price, Current Price, Bank, Team Value, "
        "Free Transfers, Horizon Score, Selection Probability, Current Form, Next 3 Avg FDR).\n"
        "2. `gold_transfer_recommendations` (columns: out_name, out_team, position, out_selling_price_m, "
        "out_status, out_suspension_risk, out_horizon_score, out_next_3, in_name, in_team, in_price_m, "
        "in_form, in_next_3, in_next_3_fdr, in_horizon_score, horizon_score_gain, remaining_bank_m).\n"
        "3. `fact_manager_gameweek` (gameweek_id, gw_points, net_gw_points, average_entry_score, "
        "points_vs_average, points_on_bench, event_transfers_cost, overall_rank).\n"
        "4. `fpl_metrics` (Dimensions: Player Name, Position [GKP/DEF/MID/FWD], Team Short, Current Price, "
        "Status, Suspension Risk, Penalties Order, Next 3 Opponents; Measures: Horizon Score, "
        "Horizon Value Score, Selection Probability, Current Form, Rolling 4GW PPM, Rolling 4GW xGI per 90, "
        "Next 3 Avg FDR, Goals Prevented, Saves per 90, Defensive Contributions per 90, Total Points, Total Minutes).\n"
        "Return ONLY a JSON array of question strings."
    )
    raw = call_gemini_with_fallback(
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
        stage="decompose",
    ).strip()

    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()

    questions = json.loads(raw)
    logger.info("[decompose] Generated %d sub-question(s):", len(questions))
    for idx, q in enumerate(questions, start=1):
        logger.info("  Q%d: %s", idx, q)
    return questions


def ask_genie(question: str, idx: int = 1, total: int = 1) -> dict:
    """Sends a single question to Databricks Genie and returns compact query results."""
    t0 = time.perf_counter()
    logger.info("[genie %d/%d] Sending question to Genie...", idx, total)
    msg = w.genie.start_conversation_and_wait(space_id=SPACE_ID, content=question)
    logger.info(
        "[genie %d/%d] Genie responded in %.2fs (conversation_id=%s)",
        idx, total, time.perf_counter() - t0, msg.conversation_id,
    )

    output = {"question": question, "summary": "", "rows": []}

    for att in msg.attachments or []:
        if att.text and att.text.content:
            output["summary"] = att.text.content
        if att.query and att.query.query:
            logger.info("[genie %d/%d] SQL: %s", idx, total, " ".join(att.query.query.split()))
            res = w.genie.get_message_attachment_query_result(
                space_id=SPACE_ID,
                conversation_id=msg.conversation_id,
                message_id=msg.id,
                attachment_id=att.attachment_id,
            )
            stmt = res.statement_response
            if stmt and stmt.manifest and stmt.result and stmt.result.data_array:
                cols = [c.name for c in stmt.manifest.schema.columns]
                output["rows"] = [dict(zip(cols, r)) for r in stmt.result.data_array[:15]]
                logger.info("[genie %d/%d] Fetched %d row(s)", idx, total, len(output["rows"]))
            else:
                logger.warning("[genie %d/%d] Query returned 0 rows.", idx, total)

    return output


def generate_briefing_with_logs(user_prompt: str) -> tuple[str, list[str]]:
    """Runs the briefing pipeline and returns (markdown_report, captured_log_lines)."""
    capture = ListLogHandler()
    logger.addHandler(capture)
    pipeline_t0 = time.perf_counter()
    try:
        logger.info("=== Starting FPL Briefing Pipeline ===")
        sub_questions = decompose_question(user_prompt)

        with ThreadPoolExecutor(max_workers=min(len(sub_questions), 4)) as ex:
            futures = [
                ex.submit(ask_genie, q, i, len(sub_questions))
                for i, q in enumerate(sub_questions, 1)
            ]
            evidence = [f.result() for f in futures]

        synthesis_prompt = (
            "You are a Fantasy Premier League analyst. Write a concise, actionable response "
            "based STRICTLY on the verified Genie query results below. Do not invent any players or stats.\n\n"
            "Guidelines by task type:\n"
            "1. **Starting Lineup, Squad Audit & Transfer Advice** (when `my_squad_metrics` or `gold_transfer_recommendations` is present):\n"
            "   - Recommend the optimal Starting XI (valid FPL formation: 1 GKP, 3-5 DEF, 2-5 MID, 1-3 FWD) and ordered Bench (GKP + 3 outfield) ranked by `Horizon Score` and `Selection Probability`.\n"
            "   - Recommend Captain and Vice-Captain.\n"
            "   - Summarize Bank (`Bank`), Free Transfers (`Free Transfers`), and Available Chips (`Available Chips`), and flag any starter with `Status != 'a'`, `Suspension Risk = true`, `Selection Probability < 0.75`, or `Horizon Score < 3.0`.\n"
            "   - Recommend the top 1–2 legal 1-for-1 upgrades from `gold_transfer_recommendations`, stating whether the move is free or costs a -4 hit based on `Free Transfers`.\n"
            "2. **Full 15-Player Squad Build / Wildcard** (when building a new team from `fpl_metrics`):\n"
            "   - Exact composition: 2 GKP, 5 DEF, 5 MID, 3 FWD (15 players total), total cost <= £100.0m, max 3 per club (`Team Short`).\n\n"
            f"User Request: {user_prompt}\n\n"
            f"Verified Genie Evidence:\n{json.dumps(evidence, separators=(',', ':'))}"
        )
        try:
            report = call_gemini_with_fallback(
                messages=[{"role": "user", "content": synthesis_prompt}],
                temperature=0.2,
                stage="synthesis",
            )
            logger.info("=== Pipeline completed in %.2fs ===", time.perf_counter() - pipeline_t0)
            return report or "No briefing returned.", list(capture.records)
        except RuntimeError as exc:
            logger.error("Synthesis failed; returning raw Genie evidence fallback: %s", exc)
            fallback_sections = [
                f"> ⚠️ Gemini synthesis temporarily overloaded ({exc}). Showing verified Databricks Genie query results:\n"
            ]
            for item in evidence:
                fallback_sections.append(f"**{item['question']}**\n```json\n{json.dumps(item['rows'], indent=2)}\n```")
            return "\n\n".join(fallback_sections), list(capture.records)
    finally:
        logger.removeHandler(capture)


def generate_briefing(user_prompt: str) -> str:
    """CLI-compatible wrapper returning only the markdown report."""
    report, _ = generate_briefing_with_logs(user_prompt)
    return report


if __name__ == "__main__":
    default_prompt = (
        "Audit my current squad for injuries, suspension risks, and weak fixtures, "
        "recommend my best legal transfer(s), and suggest optimal captaincy and bench order."
    )
    user_input = input("Enter FPL prompt (or press Enter for Squad Audit & Transfers):\n> ").strip()
    briefing = generate_briefing(user_input or default_prompt)
    print("\n" + "=" * 60 + "\n")
    print(briefing)
