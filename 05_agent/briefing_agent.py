import json
import os
from pathlib import Path
from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv
from openai import OpenAI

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
)


def resolve_model(client: OpenAI) -> str:
    """Selects an active text-generation Gemini Flash model."""
    skip_keywords = ("tts", "image", "embedding", "audio", "robotics", "computer-use", "veo", "lyria")
    available = [
        m.id.removeprefix("models/")
        for m in client.models.list()
        if not any(k in m.id.lower() for k in skip_keywords)
    ]
    preferred = os.getenv("LLM_MODEL", "").removeprefix("models/")
    if preferred and preferred in available:
        return preferred

    flash_models = [m for m in available if "flash" in m.lower() and "lite" not in m.lower()]
    if flash_models:
        stable = [m for m in flash_models if "preview" not in m.lower() and "exp" not in m.lower()]
        return stable[0] if stable else flash_models[0]

    if available:
        return available[0]
    raise RuntimeError("No text-generation models available on Gemini endpoint.")


LLM_MODEL = resolve_model(llm)
print(f"Using model: {LLM_MODEL}")


def decompose_question(user_prompt: str) -> list[str]:
    """Translates a broad FPL request into 2-5 focused analytical questions for Genie."""
    system_msg = (
        "You are an FPL analytics planner. Break the user's request into 2 to 5 concise, "
        "data-specific questions for a Databricks Genie space containing four Gold sources:\n"
        "1. `my_squad_metrics` (Metric View for the user's own squad; always filter `Is Current Squad` = true "
        "unless asked about a past Gameweek. Dimensions: Squad Slot, Is Starter, Is Captain, Is Vice Captain, "
        "Player Name, Position, Team Short, Status, Suspension Risk, Next 3 Opponents, Available Chips. "
        "Measures: Selling Price, Purchase Price, Current Price, Bank, Team Value, Free Transfers, "
        "Horizon Score, Selection Probability, Current Form, Next 3 Avg FDR).\n"
        "2. `gold_transfer_recommendations` (Table of pre-verified legal 1-for-1 squad upgrades ranked by "
        "`horizon_score_gain` DESC; columns: out_name, out_team, position, out_selling_price_m, out_status, "
        "out_suspension_risk, out_horizon_score, out_next_3, in_name, in_team, in_price_m, in_form, "
        "in_next_3, in_next_3_fdr, in_horizon_score, horizon_score_gain, remaining_bank_m).\n"
        "3. `fact_manager_gameweek` (Table of manager GW history: gameweek_id, gw_points, net_gw_points, "
        "average_entry_score, points_vs_average, points_on_bench, event_transfers_cost, overall_rank).\n"
        "4. `fpl_metrics` (Metric View for league-wide player scouting. Dimensions: Player Name, "
        "Position [GKP/DEF/MID/FWD], Team Short, Current Price, Status, Suspension Risk, Penalties Order, "
        "Next 3 Opponents, Gameweek, FDR. Measures: Horizon Score, Horizon Value Score, Selection Probability, "
        "Current Form, Rolling 4GW PPM, Rolling 4GW xGI per 90, Next 3 Avg FDR, Goals Prevented, Saves per 90, "
        "Defensive Contributions per 90, Total Points, Total Minutes, Points per Match, Points per 90, Points per Million).\n\n"
        "Routing guidelines:\n"
        "- If the user asks to audit their team, check lineup/captaincy, or get transfer advice for their squad: "
        "query `my_squad_metrics` for all 15 current players + bank/free transfers/chips, AND query "
        "`gold_transfer_recommendations` for the top legal upgrades.\n"
        "- If the user asks to build a fresh 15-player Wildcard/Free Hit squad from scratch: generate one query "
        "per position (GKP, DEF, MID, FWD) on `fpl_metrics` filtering `Selection Probability` >= 0.75, "
        "ranked by `Horizon Score` and `Horizon Value Score`.\n"
        "Return ONLY a JSON array of question strings."
    )
    resp = llm.chat.completions.create(
        model=LLM_MODEL,
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
    )
    raw = resp.choices[0].message.content.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    return json.loads(raw)


def ask_genie(question: str) -> dict:
    """Sends a single question to Databricks Genie and returns text, SQL, and result rows."""
    msg = w.genie.start_conversation_and_wait(space_id=SPACE_ID, content=question)
    output = {"question": question, "summary": "", "sql": "", "rows": []}

    for att in msg.attachments or []:
        if att.text and att.text.content:
            output["summary"] = att.text.content
        if att.query and att.query.query:
            output["sql"] = att.query.query
            res = w.genie.get_message_attachment_query_result(
                space_id=SPACE_ID,
                conversation_id=msg.conversation_id,
                message_id=msg.id,
                attachment_id=att.attachment_id,
            )
            stmt = res.statement_response
            if stmt and stmt.manifest and stmt.result and stmt.result.data_array:
                cols = [c.name for c in stmt.manifest.schema.columns]
                output["rows"] = [dict(zip(cols, r)) for r in stmt.result.data_array[:25]]
    return output


def generate_briefing(user_prompt: str) -> str:
    """End-to-end briefing pipeline: Decompose -> Query Genie -> Synthesize report."""
    sub_questions = decompose_question(user_prompt)
    evidence = []
    for i, q in enumerate(sub_questions, 1):
        print(f"[{i}/{len(sub_questions)}] Querying Genie: {q}", flush=True)
        res = ask_genie(q)
        print(f"    -> Returned {len(res['rows'])} rows", flush=True)
        evidence.append(res)

    print("Synthesizing briefing with Gemini...", flush=True)
    synthesis_prompt = (
        "You are a Fantasy Premier League analyst. Write a concise, actionable response "
        "based STRICTLY on the verified Genie query results below. Do not invent any players or stats.\n\n"
        "Guidelines by task type:\n"
        "1. **Squad Audit & Transfer Advice** (when `my_squad_metrics` or `gold_transfer_recommendations` is present):\n"
        "   - Summarize Bank (`Bank`), Free Transfers (`Free Transfers`), and Available Chips (`Available Chips`).\n"
        "   - Flag any starter (`Is Starter = true`) with `Status != 'a'`, `Suspension Risk = true`, "
        "`Selection Probability < 0.75`, or `Horizon Score < 3.0`.\n"
        "   - Recommend the top 1–2 legal 1-for-1 upgrades from `gold_transfer_recommendations` (citing exact "
        "selling price, buying price, remaining bank, next 3 fixtures, and `horizon_score_gain`), and explicitly "
        "state whether the move is free or costs a -4 hit based on `Free Transfers`.\n"
        "   - Recommend Captain, Vice-Captain, and optimal Bench order based on `Horizon Score` and `Next 3 Opponents`.\n"
        "2. **Full 15-Player Squad Build / Wildcard** (when building a new team from `fpl_metrics`):\n"
        "   - Exact composition: 2 GKP, 5 DEF, 5 MID, 3 FWD (15 players total).\n"
        "   - Total cost <= £100.0m (show exact sum of all 15 prices and remaining bank).\n"
        "   - Maximum 3 players from any single club (`Team Short`).\n"
        "   - Separate the Starting XI (best formation) from the 4 Bench players.\n\n"
        f"User Request: {user_prompt}\n\n"
        f"Verified Genie Evidence:\n{json.dumps(evidence, indent=2)}"
    )
    resp = llm.chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "user", "content": synthesis_prompt}],
        temperature=0.2,
    )
    return resp.choices[0].message.content or "No briefing returned."


if __name__ == "__main__":
    default_prompt = (
        "Audit my current squad for injuries, suspension risks, and weak fixtures, "
        "recommend my best legal transfer(s), and suggest optimal captaincy and bench order."
    )
    user_input = input("Enter FPL prompt (or press Enter for Squad Audit & Transfers):\n> ").strip()
    briefing = generate_briefing(user_input or default_prompt)
    print("\n" + "=" * 60 + "\n")
    print(briefing)
