"""Deklarative Databricks-Genie-Konfiguration für die FPL-Analytics-Pipeline."""

from __future__ import annotations

import hashlib
from typing import Any

CATALOG = "fpl_analytics"
SCHEMA = "03_gold"

SPACE_TITLE = "FPL Analytics & Transfer Analyst (v2)"
SPACE_DESCRIPTION = (
    "Data analyst for Fantasy Premier League (FPL) scouting, current 15-player squad audits, "
    "legal 1-for-1 transfer upgrades, and manager gameweek history. "
    "Always reflects the latest ingested gameweek snapshot from the FPL API — "
    "does not contain live press conference quotes, training photos, or shot maps."
)

SAMPLE_QUESTIONS: list[str] = [
    "Audit my current squad: show all 15 players, bank, free transfers, and injury/suspension flags.",
    "What are my top 5 legal 1-for-1 transfer upgrades right now?",
    "Best nailed midfielders under £8.0m for the next 3 gameweeks?",
    "Compare Haaland and Mbeumo over the next 3 gameweeks.",
    "Which goalkeepers lead in Horizon Index 3GW and Goals Prevented?",
]


def _det_id(seed: str) -> str:
    """Erzeugt eine deterministische 32-stellige Hex-ID für saubere Git-Diffs."""
    return hashlib.md5(seed.encode("utf-8")).hexdigest()


def _lines(text: str) -> list[str]:
    """Formatiert mehrzeilige Strings für Genie serialized_space."""
    stripped = text.strip()
    return stripped.splitlines(keepends=True) if "\n" in stripped else [stripped]


def _col(
    name: str,
    description: str,
    synonyms: list[str] | None = None,
    *,
    entity_matching: bool = False,
    format_assistance: bool = False,
) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "column_name": name,
        "description": _lines(description),
    }
    if synonyms:
        cfg["synonyms"] = synonyms
    if entity_matching:
        cfg["enable_entity_matching"] = True
    if format_assistance:
        cfg["enable_format_assistance"] = True
    return cfg


# ---------------------------------------------------------------------------
# 1. Datenquellen (Metric Views + kuratierte Gold-Tabellen)
# ---------------------------------------------------------------------------
# 'kind' trennt Metric Views von regulären Tabellen; setup_genie.py legt fest,
# ob Metric Views in data_sources.tables oder data_sources.metric_views landen.
DATA_SOURCES: list[dict[str, Any]] = [
    {
        "kind": "metric_view",
        "identifier": f"{CATALOG}.{SCHEMA}.my_squad_metrics",
        "description": (
            "Metric View for the manager's own 15-player FPL squad. "
            "Always filter `Is Current Squad` = true unless asked about a historical gameweek. "
            "Contains selling prices (50% rule), bank, free transfers, chips, and fixture-horizon metrics. "
            "Use MEASURE(...) and GROUP BY ALL for all measures."
        ),
        "column_configs": [
            _col(
                "Is Current Squad",
                "Boolean flag marking the active 15-player squad snapshot. Filter true for current lineup/transfer questions.",
                ["active squad", "current team", "aktueller Kader"],
            ),
            _col(
                "Squad Slot",
                "Slot position 1–15 inside the manager's squad (1–11 default starters, 12–15 bench order).",
                ["slot", "lineup slot", "order"],
            ),
            _col(
                "Is Starter",
                "True if the player is currently set in the Starting XI, false if on the bench.",
                ["starting", "XI", "Startelf"],
            ),
            _col("Is Captain", "True if currently assigned as Captain (double points).", ["captain", "C", "Kapitän"]),
            _col("Is Vice Captain", "True if currently assigned as Vice-Captain.", ["vice captain", "VC", "Vizekapitän"]),
            _col(
                "Player Name",
                "Official FPL display name of the player (web_name). Not the club name.",
                ["player", "name", "Spieler"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col(
                "Position",
                "FPL position short code: GKP, DEF, MID, or FWD.",
                ["pos", "role", "Position", "Mittelfeld", "Abwehr", "Sturm", "Torwart"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col(
                "Team Short",
                "Three-letter Premier League club code (e.g. LIV, MCI, ARS, BHA).",
                ["club", "team", "Verein"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col(
                "Status",
                "Availability code: 'a' = available, 'd' = doubtful, 'i' = injured, 's' = suspended, 'u' = unavailable, 'n' = ineligible/loan.",
                ["availability", "injury status", "Verletzung"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col(
                "Suspension Risk",
                "Boolean flag indicating yellow-card accumulation suspension risk or imminent ban.",
                ["card risk", "yellow card risk", "Sperre", "Gelbsperre"],
            ),
            _col(
                "Next 3 Opponents",
                "Formatted text summary of the next 3 scheduled Premier League fixtures.",
                ["fixtures", "schedule", "Spielplan"],
                format_assistance=True,
            ),
            _col(
                "Available Chips",
                "Chips still remaining for the season (e.g. Wildcard, Free Hit, Bench Boost, Triple Captain).",
                ["chips", "remaining chips", "Joker"],
                format_assistance=True,
            ),
            _col(
                "Selling Price",
                "Actual FPL selling value in £m including the 50% profit sell-on rule. NOT `Current Price` and NOT `Purchase Price`.",
                ["sell price", "sale value", "Verkaufspreis"],
            ),
            _col(
                "Purchase Price",
                "Price in £m originally paid when transferring the player in. NOT `Selling Price` or `Current Price`.",
                ["buy price", "bought for", "Kaufpreis"],
            ),
            _col(
                "Current Price",
                "Live FPL market price in £m. Use `Selling Price` instead when calculating transfer budgets.",
                ["price", "cost", "Preis"],
            ),
            _col(
                "Bank",
                "Available unspent cash in the bank in £m.",
                ["ITB", "in the bank", "remaining budget", "Restbudget"],
            ),
            _col(
                "Team Value",
                "Total current squad value in £m (excluding bank unless explicitly stated).",
                ["squad value", "Kaderwert"],
            ),
            _col(
                "Free Transfers",
                "Number of free transfers available before incurring a -4 point hit per extra transfer.",
                ["FT", "free moves", "freie Transfers"],
            ),
            _col(
                "Selection Probability",
                "Estimated probability (0.0 to 1.0) of starting/playing. Values >= 0.75 indicate nailed starters.",
                ["p_play", "nailedness", "nailed", "Einsatzwahrscheinlichkeit"],
            ),
            _col(
                "Current Form",
                "FPL rolling form rating (average points per match over the last 30 days).",
                ["form", "recent form", "Form"],
            ),
            _col(
                "Next 3 Avg FDR",
                "Average Fixture Difficulty Rating (1 = easiest, 5 = hardest) over the next 3 matches. Lower is better.",
                ["FDR", "fixture run", "difficulty", "Spielplanschwierigkeit"],
            ),
            _col("Chance of Playing", "Official FPL availability percentage (0, 25, 50, 75, or 100; null = no flag).", ["chance of playing", "Einsatzchance"]),
            _col("Season Yellow Cards", "Accumulated yellow cards this season.", ["yellow cards", "Gelbe Karten"]),
            _col("Season Red Cards", "Accumulated red cards this season.", ["red cards", "Rote Karten"]),
            _col("Next 1 Opponent", "Next single upcoming opponent and venue, e.g. 'NEW (A)'.", ["next opponent", "next fixture", "nächster Gegner"]),
            _col("Horizon Index 3GW", "Relative 0-100 composite 3-GW rating (form, per-90 stats, 3-GW fixture mult, nailedness). NOT expected points. Excludes p_play and suspension risk.", ["horizon index", "3-GW rating"]),
            _col("Horizon Value Index", "Horizon Index 3GW divided by current price in £m. Relative value index, NOT points per million.", ["value index"]),
            _col("xPts Next Match", "Underfitted Poisson expected FPL points for the NEXT SINGLE fixture (excludes p_play and suspension risk).", ["xPts next match", "expected points", "erwartete Punkte"]),
            _col("xPts Next 3GW", "Underfitted Poisson expected FPL points TOTAL over the next 3 fixtures (excludes p_play and suspension risk).", ["xPts 3GW", "expected points 3GW"]),
            _col("Nailedness Multiplier", "0-1 playing-time stability score (75% recent 4-GW minutes, 25% season minutes).", ["nailedness", "minutes security"]),
            _col("Selected By Percent", "Percentage of all FPL managers owning this player (TSB %).", ["ownership", "TSB", "teams selected by"]),
        ],
    },
    {
        "kind": "metric_view",
        "identifier": f"{CATALOG}.{SCHEMA}.fpl_metrics",
        "description": (
            "League-wide FPL scouting Metric View covering all Premier League players. "
            "Use for scouting, comparisons, Wildcard/Free Hit squads, and position-specific metrics "
            "(Goals Prevented, Saves per 90, Defensive Contributions per 90). "
            "Always use MEASURE(...) and GROUP BY ALL for measures."
        ),
        "column_configs": [
            _col(
                "Player Name",
                "Official FPL display name (web_name). Not the club name.",
                ["player", "name", "Spieler"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col(
                "Position",
                "FPL position short code: GKP, DEF, MID, or FWD.",
                ["pos", "role", "Mittelfeld", "Abwehr", "Sturm", "Torwart"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col(
                "Team Short",
                "Three-letter Premier League club code (e.g. LIV, MCI, ARS, BHA).",
                ["club", "team", "Verein"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col("Current Price", "Current FPL market price in £m.", ["price", "cost", "Preis"]),
            _col(
                "Status",
                "Availability code: 'a' = available, 'd' = doubtful, 'i' = injured, 's' = suspended, 'u' = unavailable, 'n' = ineligible.",
                ["availability", "injury status", "Verletzung"],
                entity_matching=True,
                format_assistance=True,
            ),
            _col(
                "Suspension Risk",
                "True if close to or facing a yellow-card suspension.",
                ["card risk", "yellow card risk", "Gelbsperre"],
            ),
            _col("Penalties Order", "Team penalty-taker rank (1 = primary taker). Null if not on penalties.", ["pens", "penalty taker", "Elfmeter"]),
            _col("Next 3 Opponents", "Summary of the next 3 scheduled fixtures.", ["fixtures", "schedule"], format_assistance=True),
            _col("Selection Probability", "Estimated probability (0.0 to 1.0) of playing; >= 0.75 means nailed.", ["p_play", "nailed", "nailedness", "Einsatzwahrscheinlichkeit"]),
            _col("Current Form", "Official FPL rolling 30-day form.", ["form"]),
            _col("Rolling 4GW PPM", "Rolling 4-gameweek points per million.", ["recent PPM", "4GW value"]),
            _col("Rolling 4GW xGI per 90", "Expected goal involvement (xG + xA) per 90 minutes over the last 4 gameweeks (shrunk for small samples).", ["xGI", "expected involvements", "underlying threat"]),
            _col("Next 3 Avg FDR", "Average Fixture Difficulty Rating (1–5) across the next 3 fixtures. Lower is easier.", ["FDR", "fixture run", "difficulty"]),
            _col("Goals Prevented", "Goalkeeper shot-stopping metric (xGOT/expected goals conceded minus actual goals conceded). Relevant only for GKP.", ["PSxG delta", "shot stopping"]),
            _col("Saves per 90", "Goalkeeper saves made per 90 minutes. Relevant only for GKP.", ["saves", "Paraden"]),
            _col("Defensive Contributions per 90", "Ball recoveries, tackles, blocks, and interceptions contributing to FPL defensive points per 90.", ["def con", "defensive actions"]),
            _col("Total Points", "Cumulative FPL points scored so far this season.", ["points", "pts", "Gesamtpunkte"]),
            _col("Total Minutes", "Cumulative Premier League minutes played this season.", ["minutes", "mins", "Spielminuten"]),
            _col("Points per Match", "Average FPL points per match played.", ["points per game", "PPG"]),
            _col("Points per 90", "FPL points normalized per 90 minutes played.", ["pts/90", "P90"]),
            _col("Points per Million", "Season Total Points divided by Current Price in £m.", ["PPM", "value", "Preis-Leistung"]),
            _col("Chance of Playing", "Official FPL availability percentage (0, 25, 50, 75, or 100; null = no flag).", ["chance of playing", "Einsatzchance"]),
            _col("Season Yellow Cards", "Accumulated yellow cards this season.", ["yellow cards", "Gelbe Karten"]),
            _col("Season Red Cards", "Accumulated red cards this season.", ["red cards", "Rote Karten"]),
            _col("Next 1 Opponent", "Next single upcoming opponent and venue, e.g. 'NEW (A)'.", ["next opponent", "next fixture", "nächster Gegner"]),
            _col("Horizon Index 3GW", "Relative 0-100 composite 3-GW rating (form, per-90 stats, 3-GW fixture mult, nailedness). NOT expected points. Excludes p_play and suspension risk.", ["horizon index", "3-GW rating"]),
            _col("Horizon Value Index", "Horizon Index 3GW divided by current price in £m. Relative value index, NOT points per million.", ["value index"]),
            _col("xPts Next Match", "Underfitted Poisson expected FPL points for the NEXT SINGLE fixture (excludes p_play and suspension risk).", ["xPts next match", "expected points", "erwartete Punkte"]),
            _col("xPts Next 3GW", "Underfitted Poisson expected FPL points TOTAL over the next 3 fixtures (excludes p_play and suspension risk).", ["xPts 3GW", "expected points 3GW"]),
            _col("Nailedness Multiplier", "0-1 playing-time stability score (75% recent 4-GW minutes, 25% season minutes).", ["nailedness", "minutes security"]),
            _col("Selected By Percent", "Percentage of all FPL managers owning this player (TSB %).", ["ownership", "TSB", "teams selected by"]),

        ],
    },
    {
        "kind": "table",
        "identifier": f"{CATALOG}.{SCHEMA}.gold_transfer_recommendations",
        "description": (
            "Pre-validated legal 1-for-1 transfer upgrades for the manager's current squad. "
            "Already enforces selling-price budget limits, 3-players-per-club cap, and nailedness threshold. "
            "Ranked by `horizon_index_gain` DESC."
        ),
        "column_configs": [
            _col("out_name", "Player currently in the squad being sold.", ["sell", "outgoing"], entity_matching=True, format_assistance=True),
            _col("out_team", "Three-letter club code of outgoing player.", entity_matching=True, format_assistance=True),
            _col("position", "Shared FPL position (GKP/DEF/MID/FWD) of the 1-for-1 swap.", ["pos"], entity_matching=True, format_assistance=True),
            _col("out_selling_price_m", "Realized selling price in £m for the outgoing player."),
            _col("out_status", "Availability status of outgoing player ('a', 'd', 'i', 's').", entity_matching=True, format_assistance=True),
            _col("out_suspension_risk", "True if outgoing player carries suspension risk."),
            _col("in_name", "Recommended incoming transfer target.", ["buy", "incoming", "target"], entity_matching=True, format_assistance=True),
            _col("in_team", "Three-letter club code of incoming player.", entity_matching=True, format_assistance=True),
            _col("in_price_m", "Current market price in £m of the incoming player."),
            _col("in_form", "Current FPL form of the incoming player."),
            _col("in_next_3", "Next 3 fixtures for the incoming player.", format_assistance=True),
            _col("in_next_3_fdr", "Average FDR over next 3 matches for incoming player."),
            _col("remaining_bank_m", "Leftover bank in £m after executing this swap.", ["bank after", "ITB after"]),
            _col("out_selected_by_percent", "Current ownership % of the outgoing squad player.", ["out ownership"]),
            _col("out_horizon_index_3gw", "Unpenalized 0-100 3-GW composite index of the outgoing player (no suspension penalty).", ["out horizon index"]),
            _col("out_xpts_next_match", "Expected points for the next single fixture for the outgoing player (unpenalized).", ["out xPts next match"]),
            _col("out_xpts_next_3gw", "Expected points total for the next 3 fixtures for the outgoing player (unpenalized).", ["out xPts 3GW"]),
            _col("out_next_1", "Next single opponent of the outgoing player.", ["out next opponent"]),
            _col("in_selected_by_percent", "Current ownership % of the incoming target.", ["in ownership"]),
            _col("in_p_play", "Selection probability of the incoming target.", ["in p_play"]),
            _col("in_suspension_risk", "Whether the incoming target is near a yellow-card suspension. Reduces in_transfer_index and in_xpts_next_3gw_adj by 20%.", ["in suspension risk"]),
            _col("in_yellow_cards", "Season yellow cards of the incoming target.", ["in yellow cards"]),
            _col("in_red_cards", "Season red cards of the incoming target.", ["in red cards"]),
            _col("in_next_1", "Next single opponent of the incoming target.", ["in next opponent"]),
            _col("in_horizon_index_3gw", "Raw unpenalized 0-100 3-GW index of the incoming target.", ["in horizon index"]),
            _col("in_transfer_index", "Risk-adjusted 3-GW index for incoming target (in_horizon_index_3gw * in_p_play * 0.80 if in_suspension_risk).", ["transfer index"]),
            _col("horizon_index_gain", "in_transfer_index minus out_horizon_index_3gw (positive > 5.0 = meaningful upgrade).", ["index gain"]),
            _col("in_xpts_next_match", "Expected points for the next single fixture for the incoming target (unpenalized).", ["in xPts next match"]),
            _col("in_xpts_next_3gw", "Unpenalized 3-GW expected points total for the incoming target.", ["in xPts 3GW"]),
            _col("in_xpts_next_3gw_adj", "Risk-adjusted 3-GW expected points for incoming target (in_xpts_next_3gw * in_p_play * 0.80 if in_suspension_risk).", ["in adjusted xPts"]),
            _col("xpts_gain_3gw", "in_xpts_next_3gw_adj minus out_xpts_next_3gw.", ["xPts gain"]),
        ],
    },
    {
        "kind": "table",
        "identifier": f"{CATALOG}.{SCHEMA}.fact_manager_gameweek",
        "description": (
            "Gameweek-by-gameweek historical performance table for the manager's FPL entry. "
            "One row per completed gameweek (`gameweek_id`)."
        ),
        "column_configs": [
            _col("gameweek_id", "Premier League Gameweek number (1–38).", ["GW", "Spieltag"]),
            _col("gw_points", "Gross FPL points scored before subtracting transfer hits.", ["gross points"]),
            _col("net_gw_points", "Net FPL points after subtracting `event_transfers_cost`.", ["net points", "Nettopunkte"]),
            _col("average_entry_score", "Global average FPL score in that gameweek.", ["GW average"]),
            _col("points_vs_average", "Manager points minus the global average score.", ["vs average", "delta"]),
            _col("points_on_bench", "Points left unused on the bench.", ["bench points", "Bankpunkte"]),
            _col("event_transfers_cost", "Point penalty paid for extra transfers (e.g. 4 for one hit, 8 for two).", ["hit", "hits", "transfer cost", "Minuspunkte"]),
            _col("overall_rank", "Manager's global overall rank after that gameweek. Lower is better.", ["OR", "rank", "Platzierung"]),
        ],
    },
]

# ---------------------------------------------------------------------------
# 2. Globale Instructions (4 knappe Blöcke gemäß Exercise 3, Folie 24)
# ---------------------------------------------------------------------------
TEXT_INSTRUCTIONS = """
## Data
- Use `fpl_analytics`.`03_gold`.`my_squad_metrics` for the manager's own squad and always filter `Is Current Squad` = true unless asked about a past gameweek.
- Use `fpl_analytics`.`03_gold`.`fpl_metrics` for league-wide scouting, comparisons, and Wildcard/Free Hit questions.
- Use `fpl_analytics`.`03_gold`.`gold_transfer_recommendations` for legal 1-for-1 transfer upgrades; do not invent transfer legality yourself.
- Use `fpl_analytics`.`03_gold`.`fact_manager_gameweek` for gameweek history, bench points, hits, and overall rank.
- On Metric Views, always evaluate measures with MEASURE(...) and GROUP BY ALL. Filter measures with HAVING, never WHERE.
- "Latest" always refers to the latest ingested gameweek in the tables, never today's calendar date.
- For full current-squad queries on `my_squad_metrics`, NEVER add a HAVING or WHERE filter on `Selection Probability`, `Status`, or `Horizon Index 3GW` — always return all 15 squad slots (including backup GK and flagged players).

## Calculations
- Never sum or average `Horizon Index 3GW`, `Selection Probability`, `Current Form`, or `Next 3 Avg FDR` across unrelated player rows unless explicitly comparing group averages.
- For transfer budget checks, use `Selling Price` (not `Current Price`) for outgoing players and `Current Price` for incoming players.
- Valid FPL squad rules: 15 players (2 GKP, 5 DEF, 5 MID, 3 FWD), max 3 per `Team Short`, Starting XI has 1 GKP, 3–5 DEF, 2–5 MID, 1–3 FWD.


## Clarifications
- Only if a question asks for data NOT present in these tables (e.g. press conference quotes, training photos, expected minutes rumors, shot maps, live in-match commentary, or rival managers' private squads), explicitly state that it is not available instead of guessing or substituting unrelated stats.
- For scouting or leaderboard questions without a nailedness threshold, default to `Status` = 'a' and HAVING MEASURE(`Selection Probability`) >= 0.75 (inclusive — do not use > or add an unrequested minutes filter), use LIMIT 10 when no count is given, and state that assumption briefly.

## Instructions you must follow when providing summaries
- Keep answers concise, factual, and strictly tied to the returned SQL rows — never invent players, prices, or injuries.
- Note clearly if a gameweek may still be incomplete or if `gold_transfer_recommendations` returns fewer rows than requested.
- State whether a recommended transfer is free or incurs a -4 point hit based on `Free Transfers`.

- `Horizon Index 3GW` (0-100) is a relative 3-gameweek composite rating, NOT expected points for a match.
- `xPts Next Match` is the Poisson expected FPL points for the NEXT SINGLE fixture; `xPts Next 3GW` is the total across the next 3 fixtures.
- `Suspension Risk` does NOT reduce `Horizon Index 3GW`, `xPts Next Match`, or `xPts Next 3GW` on owned players — it is informational for the current squad and ONLY penalizes incoming targets (`in_transfer_index`, `in_xpts_next_3gw_adj`) in `gold_transfer_recommendations`.
- For full current-squad queries on `my_squad_metrics`, NEVER add a HAVING or WHERE filter on `Selection Probability`, `Status`, or `Horizon Index 3GW` — always return all 15 squad slots (including backup GK and flagged players).
""".strip()

# ---------------------------------------------------------------------------
# 3. Verifizierte SQL-Examples (mit Parametern & Usage Guidance)
# ---------------------------------------------------------------------------
EXAMPLES: list[dict[str, Any]] = [
    {
        "question": "Audit my current squad with bank, free transfers, and available chips.",
        "sql": f"""
SELECT
  `Squad Slot`,
  `Player Name`,
  `Position`,
  `Team Short`,
  `Is Starter`,
  `Is Captain`,
  `Is Vice Captain`,
  `Status`,
  `Suspension Risk`,
  `Next 3 Opponents`,
  `Available Chips`,
  MEASURE(`Selling Price`) AS selling_price_m,
  MEASURE(`Current Price`) AS current_price_m,
  MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw,
  MEASURE(`Selection Probability`) AS selection_prob,
  MEASURE(`Current Form`) AS current_form,
  MEASURE(`Next 3 Avg FDR`) AS next_3_fdr,
  MEASURE(`Bank`) AS bank_m,
  MEASURE(`Free Transfers`) AS free_transfers
FROM `{CATALOG}`.`{SCHEMA}`.`my_squad_metrics`
WHERE `Is Current Squad` = true
GROUP BY ALL
ORDER BY `Squad Slot` ASC
""".strip(),
        "usage_guidance": (
            "Use for starting lineup, captaincy, bench order, bank, free transfers, chips, "
            "or full current squad audit requests."
        ),
        "parameters": [],
    },
    {
        "question": "What are my top legal 1-for-1 transfer upgrades?",
        "sql": f"""
SELECT
  out_name,
  out_team,
  position,
  out_selling_price_m,
  out_status,
  out_suspension_risk,
  out_horizon_index_3gw,
  in_name,
  in_team,
  in_price_m,
  in_form,
  in_next_3,
  in_next_3_fdr,
  in_horizon_index_3gw,
  in_transfer_index,
  in_suspension_risk,
  in_yellow_cards,
  xpts_gain_3gw,
  horizon_index_gain,
  remaining_bank_m
FROM `{CATALOG}`.`{SCHEMA}`.`gold_transfer_recommendations`
ORDER BY horizon_index_gain DESC
LIMIT 10
""".strip(),
        "usage_guidance": (
            "Use when asked for overall best transfer ideas across all positions without specifying a position filter."
        ),
        "parameters": [],
    },
    {
        "question": "What are the best legal 1-for-1 transfer upgrades for a specific position?",
        "sql": f"""
SELECT
  out_name,
  out_team,
  position,
  out_selling_price_m,
  out_status,
  out_suspension_risk,
  out_horizon_index_3gw,
  out_next_3,
  in_name,
  in_team,
  in_price_m,
  in_form,
  in_next_3,
  in_next_3_fdr,
  in_horizon_index_3gw,
  in_transfer_index,
  in_suspension_risk,
  in_yellow_cards,
  xpts_gain_3gw,
  horizon_index_gain,
  remaining_bank_m
FROM `{CATALOG}`.`{SCHEMA}`.`gold_transfer_recommendations`
WHERE position = :position
ORDER BY horizon_index_gain DESC
LIMIT 10
""".strip(),
        "usage_guidance": (
            "Use when asked for legal transfer upgrades restricted to GKP, DEF, MID, or FWD."
        ),
        "parameters": [
            {
                "name": "position",
                "type_hint": "STRING",
                "default_value": {"values": ["MID"]},
            }
        ],
    },
    {
        "question": "Scout the best nailed players in a position under a maximum price.",
        "sql": f"""
SELECT
  `Player Name`,
  `Position`,
  `Team Short`,
  `Current Price`,
  `Status`,
  `Suspension Risk`,
  `Penalties Order`,
  `Next 3 Opponents`,
  MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw,
  MEASURE(`Horizon Value Index`) AS horizon_value_index,
  MEASURE(`Selection Probability`) AS selection_prob,
  MEASURE(`Current Form`) AS current_form,
  MEASURE(`Rolling 4GW xGI per 90`) AS xgi_per_90_4gw,
  MEASURE(`Next 3 Avg FDR`) AS next_3_fdr,
  MEASURE(`Total Points`) AS total_points,
  MEASURE(`Total Minutes`) AS total_minutes,
  MEASURE(`Points per Million`) AS ppm
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Position` = :position
  AND `Current Price` <= CAST(:max_price AS DOUBLE)
  AND `Status` = 'a'
GROUP BY ALL
HAVING MEASURE(`Selection Probability`) >= 0.75
ORDER BY horizon_index_3gw DESC
LIMIT 15
""".strip(),
        "usage_guidance": (
            "Use for scouting targets, budget enablers, or Wildcard shortlists filtered by position and price cap."
        ),
        "parameters": [
            {
                "name": "position",
                "type_hint": "STRING",
                "default_value": {"values": ["MID"]},
            },
            {
                "name": "max_price",
                "type_hint": "DOUBLE",
                "default_value": {"values": ["8.0"]},
            },
        ],
    },
    {
        "question": "Compare two players head-to-head over the next 3 gameweeks.",
        "sql": f"""
SELECT
  `Player Name`,
  `Position`,
  `Team Short`,
  `Current Price`,
  `Status`,
  `Suspension Risk`,
  `Penalties Order`,
  `Next 3 Opponents`,
  MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw,
  MEASURE(`Selection Probability`) AS selection_prob,
  MEASURE(`Current Form`) AS current_form,
  MEASURE(`Rolling 4GW PPM`) AS rolling_4gw_ppm,
  MEASURE(`Rolling 4GW xGI per 90`) AS xgi_per_90_4gw,
  MEASURE(`Next 3 Avg FDR`) AS next_3_fdr,
  MEASURE(`Total Points`) AS total_points,
  MEASURE(`Points per 90`) AS pts_per_90
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Player Name` IN (:player_a, :player_b)
GROUP BY ALL
ORDER BY horizon_index_3gw DESC
""".strip(),
        "usage_guidance": (
            "Use when comparing two specific players on horizon score, form, xGI/90, nailedness, and fixture difficulty."
        ),
        "parameters": [
            {
                "name": "player_a",
                "type_hint": "STRING",
                "default_value": {"values": ["Haaland"]},
            },
            {
                "name": "player_b",
                "type_hint": "STRING",
                "default_value": {"values": ["Barnes"]},
            },
        ],
    },
    {
        "question": "Who are the top nailed goalkeepers by horizon score and shot stopping?",
        "sql": f"""
SELECT
  `Player Name`,
  `Team Short`,
  `Current Price`,
  `Status`,
  `Next 3 Opponents`,
  MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw,
  MEASURE(`Selection Probability`) AS selection_prob,
  MEASURE(`Goals Prevented`) AS goals_prevented,
  MEASURE(`Saves per 90`) AS saves_per_90,
  MEASURE(`Next 3 Avg FDR`) AS next_3_fdr,
  MEASURE(`Total Points`) AS total_points,
  MEASURE(`Points per Million`) AS ppm
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Position` = 'GKP'
  AND `Status` = 'a'
GROUP BY ALL
HAVING MEASURE(`Selection Probability`) >= 0.75
ORDER BY horizon_index_3gw DESC
LIMIT 10
""".strip(),
        "usage_guidance": (
            "Use for goalkeeper scouting queries involving Goals Prevented, Saves per 90, or clean-sheet fixture runs."
        ),
        "parameters": [],
    },
    {
            "question": "Are any players in my current squad injured, doubtful, or facing a suspension?",
            "sql": f"""
    SELECT
      `Squad Slot`,
      `Player Name`,
      `Position`,
      `Team Short`,
      `Is Starter`,
      `Status`,
      `Suspension Risk`
    FROM `{CATALOG}`.`{SCHEMA}`.`my_squad_metrics`
    WHERE `Is Current Squad` = true
      AND (`Status` != 'a' OR `Suspension Risk` = true)
    GROUP BY ALL
    ORDER BY `Is Starter` DESC, `Player Name` ASC
    """.strip(),
            "usage_guidance": (
                "Use ONLY when asked specifically about injuries, doubts, availability status, or suspension risks "
                "in the current squad. Do NOT include low Horizon Index 3GW or Selection Probability players."
            ),
            "parameters": [],
        },
        {
            "question": "Which players in my current squad are rotation risks or have a weak Horizon Index 3GW?",
            "sql": f"""
    SELECT
      `Squad Slot`,
      `Player Name`,
      `Position`,
      `Team Short`,
      `Is Starter`,
      `Status`,
      `Suspension Risk`,
      MEASURE(`Selection Probability`) AS selection_prob,
      MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw
    FROM `{CATALOG}`.`{SCHEMA}`.`my_squad_metrics`
    WHERE `Is Current Squad` = true
    GROUP BY ALL
    HAVING MEASURE(`Selection Probability`) < 0.75
        OR MEASURE(`Horizon Index 3GW`) < 30.0
    ORDER BY `Is Starter` DESC, horizon_index_3gw ASC
    """.strip(),
            "usage_guidance": (
                "Use when asked about rotation risks, low minutes probability (< 0.75), or weak upcoming Horizon Index 3GW (< 30) "
                "in the current squad. Do NOT use for targeted injury or suspension-only questions."
            ),
            "parameters": [],
    },
    {
        "question": "How has my team performed across recent gameweeks?",
        "sql": f"""
SELECT
  gameweek_id,
  gw_points,
  net_gw_points,
  average_entry_score,
  points_vs_average,
  points_on_bench,
  event_transfers_cost,
  overall_rank
FROM `{CATALOG}`.`{SCHEMA}`.`fact_manager_gameweek`
ORDER BY gameweek_id DESC
LIMIT 10
""".strip(),
        "usage_guidance": (
            "Use for manager history, points vs average, bench points left behind, transfer hits taken, and rank progression."
        ),
        "parameters": [],
    },
]

# ---------------------------------------------------------------------------
# 4. Benchmarks (12 Regressionstests — bewusst anders formuliert als Examples)
# ---------------------------------------------------------------------------
BENCHMARKS: list[dict[str, str]] = [
    {
        "question": "Show my active 15-man team with bank, free transfers, and remaining chips.",
        "sql": f"""
SELECT
  `Squad Slot`, `Player Name`, `Position`, `Team Short`,
  `Is Starter`, `Is Captain`, `Is Vice Captain`, `Status`, `Suspension Risk`,
  `Available Chips`, MEASURE(`Bank`) AS bank_m, MEASURE(`Free Transfers`) AS free_transfers
FROM `{CATALOG}`.`{SCHEMA}`.`my_squad_metrics`
WHERE `Is Current Squad` = true
GROUP BY ALL
ORDER BY `Squad Slot` ASC
""".strip(),
    },
    {
        "question": "Zeige meinen aktuellen Kader inkl. Bank, Free Transfers und verfügbaren Chips.",
        "sql": f"""
SELECT
  `Squad Slot`, `Player Name`, `Position`, `Team Short`,
  `Is Starter`, `Is Captain`, `Is Vice Captain`, `Status`, `Suspension Risk`,
  `Available Chips`, MEASURE(`Bank`) AS bank_m, MEASURE(`Free Transfers`) AS free_transfers
FROM `{CATALOG}`.`{SCHEMA}`.`my_squad_metrics`
WHERE `Is Current Squad` = true
GROUP BY ALL
ORDER BY `Squad Slot` ASC
""".strip(),
    },
    {
        "question": "Which 5 swaps give my squad the biggest Horizon Index 3GW boost right now?",
        "sql": f"""
SELECT out_name, in_name, position, horizon_index_gain, remaining_bank_m
FROM `{CATALOG}`.`{SCHEMA}`.`gold_transfer_recommendations`
ORDER BY horizon_index_gain DESC
LIMIT 5
""".strip(),
    },
    {
        "question": "Welche legalen Transfers lohnen sich für mein Mittelfeld am meisten?",
        "sql": f"""
SELECT out_name, in_name, position, horizon_index_gain, remaining_bank_m
FROM `{CATALOG}`.`{SCHEMA}`.`gold_transfer_recommendations`
WHERE position = 'MID'
ORDER BY horizon_index_gain DESC
LIMIT 10
""".strip(),
    },
    {
        "question": "Best nailed midfielders at £8.0m or cheaper by Horizon Index 3GW.",
        "sql": f"""
SELECT `Player Name`, `Team Short`, `Current Price`, MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Position` = 'MID' AND `Current Price` <= 8.0 AND `Status` = 'a'
GROUP BY ALL
HAVING MEASURE(`Selection Probability`) >= 0.75
ORDER BY horizon_index_3gw DESC
LIMIT 10
""".strip(),
    },
    {
        "question": "Top Mittelfeldspieler bis 8 Mio mit hoher Einsatzwahrscheinlichkeit.",
        "sql": f"""
SELECT `Player Name`, `Team Short`, `Current Price`, MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Position` = 'MID' AND `Current Price` <= 8.0 AND `Status` = 'a'
GROUP BY ALL
HAVING MEASURE(`Selection Probability`) >= 0.75
ORDER BY horizon_index_3gw DESC
LIMIT 10
""".strip(),
    },
    {
        "question": "Top nailed defenders up to £5.5m for the next 3 gameweeks.",
        "sql": f"""
SELECT `Player Name`, `Team Short`, `Current Price`, MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Position` = 'DEF' AND `Current Price` <= 5.5 AND `Status` = 'a'
GROUP BY ALL
HAVING MEASURE(`Selection Probability`) >= 0.75
ORDER BY horizon_index_3gw DESC
LIMIT 10
""".strip(),
    },
    {
        "question": "Which available defenders lead in Defensive Contributions per 90?",
        "sql": f"""
SELECT `Player Name`, `Team Short`, MEASURE(`Defensive Contributions per 90`) AS def_con_90
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Position` = 'DEF' AND `Status` = 'a'
GROUP BY ALL
HAVING MEASURE(`Selection Probability`) >= 0.75
ORDER BY def_con_90 DESC
LIMIT 10
""".strip(),
    },
    {
        "question": "Beste Torhüter nach Goals Prevented und Horizon Index 3GW.",
        "sql": f"""
SELECT
  `Player Name`, `Team Short`,
  MEASURE(`Goals Prevented`) AS goals_prevented,
  MEASURE(`Horizon Index 3GW`) AS horizon_index_3gw
FROM `{CATALOG}`.`{SCHEMA}`.`fpl_metrics`
WHERE `Position` = 'GKP' AND `Status` = 'a'
GROUP BY ALL
HAVING MEASURE(`Selection Probability`) >= 0.75
ORDER BY horizon_index_3gw DESC
LIMIT 10
""".strip(),
    },
    {
            "question": "Are any of my players injured, doubtful, or facing a suspension?",
            "sql": f"""
    SELECT `Player Name`, `Status`, `Suspension Risk`
    FROM `{CATALOG}`.`{SCHEMA}`.`my_squad_metrics`
    WHERE `Is Current Squad` = true
      AND (`Status` != 'a' OR `Suspension Risk` = true)
    GROUP BY ALL
    ORDER BY `Player Name` ASC
    """.strip(),
        },
    {
        "question": "How many points did I leave on the bench and spend on hits in the last 5 gameweeks?",
        "sql": f"""
SELECT gameweek_id, points_on_bench, event_transfers_cost
FROM `{CATALOG}`.`{SCHEMA}`.`fact_manager_gameweek`
ORDER BY gameweek_id DESC
LIMIT 5
""".strip(),
    },
    {
        "question": "Wie hat sich mein Overall Rank und net_gw_points über alle Gameweeks entwickelt?",
        "sql": f"""
SELECT gameweek_id, net_gw_points, overall_rank
FROM `{CATALOG}`.`{SCHEMA}`.`fact_manager_gameweek`
ORDER BY gameweek_id ASC
""".strip(),
    },
]


def build_serialized_space(metric_view_bucket: str = "tables") -> dict[str, Any]:
    """Erstellt das sortierte serialized_space-Payload (Version 2) für die Genie API."""
    if metric_view_bucket not in {"tables", "metric_views"}:
        raise ValueError("metric_view_bucket muss 'tables' oder 'metric_views' sein.")

    tables: list[dict[str, Any]] = []
    metric_views: list[dict[str, Any]] = []

    for src in DATA_SOURCES:
        entry = {
            "identifier": src["identifier"],
            "description": _lines(src["description"]),
            "column_configs": sorted(src["column_configs"], key=lambda c: c["column_name"]),
        }
        if src["kind"] == "metric_view" and metric_view_bucket == "metric_views":
            metric_views.append(entry)
        else:
            tables.append(entry)

    data_sources: dict[str, Any] = {
        "tables": sorted(tables, key=lambda t: t["identifier"]),
    }
    if metric_views:
        data_sources["metric_views"] = sorted(metric_views, key=lambda m: m["identifier"])

    sample_questions = sorted(
        [{"id": _det_id(f"sample:{q}"), "question": _lines(q)} for q in SAMPLE_QUESTIONS],
        key=lambda x: x["id"],
    )

    text_instructions = sorted(
        [{"id": _det_id("global_instructions"), "content": _lines(TEXT_INSTRUCTIONS)}],
        key=lambda x: x["id"],
    )

    example_question_sqls = sorted(
        [
            {
                "id": _det_id(f"example:{ex['question']}"),
                "question": _lines(ex["question"]),
                "sql": _lines(ex["sql"]),
                "usage_guidance": _lines(ex["usage_guidance"]),
                **({"parameters": ex["parameters"]} if ex.get("parameters") else {}),
            }
            for ex in EXAMPLES
        ],
        key=lambda x: x["id"],
    )

    benchmark_questions = sorted(
        [
            {
                "id": _det_id(f"benchmark:{b['question']}"),
                "question": _lines(b["question"]),
                "answer": [{"format": "SQL", "content": _lines(b["sql"])}],
            }
            for b in BENCHMARKS
        ],
        key=lambda x: x["id"],
    )

    return {
        "version": 2,
        "config": {
            "sample_questions": sample_questions,
        },
        "data_sources": data_sources,
        "instructions": {
            "text_instructions": text_instructions,
            "example_question_sqls": example_question_sqls,
        },
        "benchmarks": {
            "questions": benchmark_questions,
        },
    }
