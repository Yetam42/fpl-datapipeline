import json
import logging
import os
from pathlib import Path
import random
import sys
import time
from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

logger = logging.getLogger("fpl_briefing_agent")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", datefmt="%H:%M:%S")
    )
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
    timeout=25.0,    # Fail fast (25s) instead of waiting 10 minutes on a hung model
    max_retries=0,   # Retries + model switching handled explicitly below
)


def resolve_models(client: OpenAI) -> list[str]:
    """Returns a prioritized list of concrete text-generation Gemini models."""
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

    # Prefer concrete 2.5-flash first, then other stable flash, flash-lite, and pro models
    if "gemini-2.5-flash" in available and "gemini-2.5-flash" not in ordered:
        ordered.append("gemini-2.5-flash")

    stable_flash = [
        m for m in available
        if "flash" in m.lower() and "lite" not in m.lower() and "preview" not in m.lower() and "exp" not in m.lower()
    ]
    flash_lite = [m for m in available if "flash-lite" in m.lower() and "preview" not in m.lower()]
    backups = [m for m in available if "pro" in m.lower() and "preview" not in m.lower()]

    for group in (stable_flash, flash_lite, backups, available):
        for m in group:
            if m not in ordered:
                ordered.append(m)

    chain = ordered[:4]
    logger.info("Using model fallback chain: %s", chain)
    return chain


LLM_MODELS = resolve_models(llm)


def call_gemini_with_fallback(
    messages: list[dict],
    temperature: float = 0.2,
    stage: str = "llm",
) -> str:
    """Retries transient 503/429/timeout errors and falls back across models."""
    retryable_codes = {429, 500, 502, 503, 504}
    last_error: Exception | None = None

    for model_idx, model_name in enumerate(LLM_MODELS, start=1):
        for attempt in range(1, 3):  # 2 attempts per model, then switch quickly
            t0 = time.perf_counter()
            logger.info(
                "[%s] Calling '%s' (model %d/%d, attempt %d/2)...",
                stage, model_name, model_idx, len(LLM_MODELS), attempt,
            )
            try:
                resp = llm.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    temperature=temperature,
                )
                content = resp.choices[0].message.content or ""
                logger.info(
                    "[%s] Success from '%s' in %.2fs (chars=%d)",
                    stage, model_name, time.perf_counter() - t0, len(content),
                )
                return content
            except (APITimeoutError, APIConnectionError) as exc:
                last_error = exc
                logger.warning(
                    "[%s] Timeout/connection error on '%s' after %.2fs; switching model...",
                    stage, model_name, time.perf_counter() - t0,
                )
                break  # Don't retry a timed-out model; move to next model immediately
            except APIStatusError as exc:
                last_error = exc
                if exc.status_code not in retryable_codes:
                    raise
                wait_s = (1.5 * attempt) + random.uniform(0.1, 0.6)
                logger.warning(
                    "[%s] HTTP %s from '%s' (attempt %d/2). Retrying in %.1fs...",
                    stage, exc.status_code, model_name, attempt, wait_s,
                )
                time.sleep(wait_s)

    raise RuntimeError(f"All Gemini fallback models overloaded or timed out: {last_error}")

if __name__ == "__main__":
    default_prompt = (
        "Audit my current squad for injuries, suspension risks, and weak fixtures, "
        "recommend my best legal transfer(s), and suggest optimal captaincy and bench order."
    )
    user_input = input("Enter FPL prompt (or press Enter for Squad Audit & Transfers):\n> ").strip()
    briefing = generate_briefing(user_input or default_prompt)
    print("\n" + "=" * 60 + "\n")
    print(briefing)
