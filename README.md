# FPL Analytics & AI Briefing Pipeline

> **Status:** `v1` is functional and actively **Work in Progress (WIP)**.

End-to-end **Fantasy Premier League (FPL)** data engineering, scouting, and AI decision-support pipeline built on **Databricks Unity Catalog**, **Databricks Genie**, **Gemini**, and **Streamlit**.

It ingests public and authenticated FPL API endpoints into a three-layer **Medallion Architecture (`Bronze → Silver → Gold`)**, computes position-specific **Horizon Scores** and legal 1-for-1 transfer upgrades, exposes semantic **Unity Catalog Metric Views**, and serves a 4-tab Streamlit dashboard with a grounded Genie + Gemini briefing agent.

---

## Dashboard Preview

| My Squad Audit | Transfer Planner |
| :---: | :---: |
| ![My Squad Audit](docs/squad_audit.png) | ![Transfer Planner](docs/transfer_planner.png) |
| **Global Player Scouting** | **AI Briefing Agent** |
| ![Global Player Scouting](docs/global_scouting.png) | ![AI Briefing Agent](docs/ai_briefing_agent.png) |

---

## Architecture Overview

1. **Ingestion (`01_bronze/fetch_fpl_bronze.py` & `fpl_auth.py`)**
   - Pulls public FPL endpoints (`/bootstrap-static/`, `/fixtures/`, `/element-summary/{id}/`, `/entry/{id}/...`) alongside authenticated endpoints (`/my-team/{id}/`, `/entry/{id}/transfers-latest/`).
   - Uses a persistent Playwright browser profile (`fpl_auth.py`) to refresh short-lived `X-API-Authorization` Bearer tokens headlessly.
   - Uploads raw JSON snapshots to a Unity Catalog Volume (`/Volumes/fpl_analytics/01_bronze/raw_files`) and triggers a 3-stage Databricks Jobs DAG (`01_bronze → 02_silver → 03_gold`) with real-time CLI progress polling.
2. **Bronze Layer (`fpl_analytics.01_bronze`)**
   - Stores raw API payloads as Delta tables with ingestion timestamps (`_ingested_at`) and fallback schemas for empty pre-deadline tables.
3. **Silver Layer (`fpl_analytics.02_silver`)**
   - Cleans data types, standardizes costs (`£m`), computes injury/availability probabilities (`p_play`), flags yellow-card suspension risks (`is_suspension_risk`), and validates 15-man squad constraints.
4. **Gold Layer (`fpl_analytics.03_gold`)**
   - Reshapes Silver tables into a denormalized **Star Schema** tailored for BI queries, Metric Views, and Databricks Genie:
     - **Denormalized Dimensions:** Flattens `position_short`, `position_name`, and `team_name` directly into `dim_player` instead of snowflaking, keeping downstream SQL fast and simple.
     - **Exact Fact Grain:** `fact_player_performance` uses the grain `(player_id, fixture_id)` to preserve Double Gameweeks accurately, enriched with fixture difficulty (`fdr`) based on `was_home`.
     - **Core Tables:** `dim_player`, `dim_team`, `dim_gameweek`, `dim_fixture`, `fact_player_performance`, `fact_my_squad`, `dim_my_team_status`, `fact_manager_gameweek`, and `gold_transfer_recommendations`.
5. **Semantic Layer & AI Agent (`03_semantic_layer.ipynb` & `05_agent/`)**
   - Defines Unity Catalog Metric Views (`fpl_metrics` and `my_squad_metrics`) queried by **Databricks Genie**.
   - `briefing_agent.py` routes questions, executes parallel Genie SQL queries, and synthesizes grounded lineup, captaincy, and transfer recommendations via Gemini with automatic model fallback.

---

## Project Structure

```text
fpl-datapipeline/
├── 01_bronze/
│   ├── 01_bronze.ipynb          # Volume JSON -> Bronze Delta tables
│   ├── fetch_fpl_bronze.py      # API ingestion + Databricks DAG trigger
│   └── fpl_auth.py              # Playwright headless Bearer token capture
├── 02_silver/
│   └── 02_silver.ipynb          # Cleaning, typing, suspension & squad validation
├── 03_gold/
│   ├── 03_gold_fpl.ipynb        # Star Schema, Horizon Index 3GW, Poisson xPts & Transfer Engine
│   └── 03_semantic_layer.ipynb  # Unity Catalog Metric Views (fpl_metrics, my_squad_metrics)
├── 05_agent/
│   ├── app.py                   # 4-tab Streamlit dashboard (Audit, Transfers, Scouting, AI)
│   ├── briefing_agent.py        # Databricks Serving + Genie v2 agentic loop (multi-turn, SKILL.md)
│   ├── checks.py                # Deterministic XI, hold-vs-sell, transfer & grounding checks
│   ├── genie_space.py           # Genie space definition as code (instructions, columns, SQL examples)
│   ├── setup_genie.py           # Validates SQL against warehouse & deploys Genie updates (--update)
│   ├── skills/                  # Task-specific SKILL.md templates
│   │   ├── lineup-audit/SKILL.md
│   │   ├── transfer-scout/SKILL.md
│   │   └── wildcard-planner/SKILL.md
│   └── test_gold_and_genie.py   # End-to-end Gold & Genie verification checks
└── README.md
```

---

## Scoring Engine (`Horizon Index 3GW`, Poisson `xPts` & Transfer Engine)

`dim_player` separates relative squad-strength ratings from match-level expected points — neither penalizes owned players for `p_play` or `is_suspension_risk`:

- **`horizon_index_3gw` (0–100):** Relative 3-GW composite rating (NOT expected points). Combines position-specific weights (form, 180-min shrunk per-90 stats, `defensive_contribution_per_90`, `saves_per_90`, `goals_prevented`, `BPS/90`, penalty order), a multiplicative 3-GW fixture factor, and `nailedness_mult` (75% recent 4-GW minutes, 25% season minutes). Normalized by price as `horizon_value_index`.
- **`xpts_next_match` & `xpts_next_3gw`:** Underfitted, parameter-free expected points model using FPL scoring weights and Poisson clean-sheet / goals-conceded expectations (`exp(-λ_GC)`), using `next_1_opponent` for the next single fixture and the 3-GW average opponent profile (×3) for the 3-GW horizon.
- **Asymmetric Transfer Risk (`gold_transfer_recommendations`):** Outgoing owned players keep their unpenalized scores (`is_suspension_risk` is informational only). Incoming targets apply `in_p_play` and a `0.80×` multiplier if `in_suspension_risk = true` to compute `in_transfer_index` and `in_xpts_next_3gw_adj`. Upgrades require `horizon_index_gain > 5.0`, legal budget (`out_selling_price_m + bank_m >= in_price_m`), and max 3 players per club.

---

## Setup & Usage

### 1. Environment Variables
Create a `.env` file in the repository root:

```env
# FPL Manager ID (from your FPL Points/Team URL)
FPL_MANAGER_ID=<your-fpl-manager-id>

# Databricks Genie & Serving Endpoint (defaults to DATABRICKS_HOST / DATABRICKS_TOKEN if omitted)
GENIE_SPACE_ID=<genie-space-id>
OPENAI_BASE_URL=${DATABRICKS_HOST}/serving-endpoints
OPENAI_API_KEY=${DATABRICKS_TOKEN}
OPENAI_MODEL=databricks-gpt-oss-20b
# Optional larger model just for synthesis:
# OPENAI_SYNTHESIS_MODEL=databricks-gpt-oss-120b
```

### 2. Dependencies & Browser Auth

```bash
pip install databricks-sdk requests python-dotenv playwright streamlit openai pandas
playwright install chromium
```

On the first run of `fetch_fpl_bronze.py`, a Chromium window opens `fantasy.premierleague.com/my-team` once to store your SSO session in `.fpl_browser_profile/`. Subsequent runs capture fresh Bearer tokens headlessly.

### 3. Running the Pipeline & App

- **Full Weekly Refresh (after Gameweek matches finish):**
  ```bash
  python 01_bronze/fetch_fpl_bronze.py
  ```
- **Fast Mid-Week Squad Refresh (updates prices, injuries, and your 15-man squad in seconds):**
  ```bash
  python 01_bronze/fetch_fpl_bronze.py --squad-only
  ```
- **Semantic Layer:** Run `03_gold/03_semantic_layer.ipynb` in Databricks whenever metric definitions in `fpl_metrics` or `my_squad_metrics` change.
- **Launch the Streamlit Dashboard & AI Agent:**
  ```bash
  streamlit run 05_agent/app.py
  ```
  - **Tab 1 — My Squad Audit:** Live 15-man squad, bank, free transfers, active chips, and injury/suspension flags.
  - **Tab 2 — Transfer Planner:** Legal 1-for-1 upgrades filtered by selling budget, 3-players-per-club limits, and nailedness (`nailedness_mult >= 0.70`).
  - **Tab 3 — Global Player Scouting:** Position-filtered scouting table ranked by Horizon Score and Horizon Value Score.
  - **Tab 4 — AI Briefing Agent:** Queries Unity Catalog Metric Views via Databricks Genie + Gemini using quick presets or custom prompts to synthesize grounded squad audits, risk flags, and transfer recommendations.
---

## Feature Status & Roadmap

- [x] Likelihood of selection & minutes reliability (`p_play`, `nailedness_mult`)
- [x] Position-specific metrics (`goals_prevented`, `saves_per_90`, `defensive_contribution_per_90`, `penalties_order`)
- [x] Yellow/red card tracking and suspension risk flags (`yellow_cards`, `red_cards`, `is_suspension_risk`)
- [x] Authenticated connection to current 15-man squad, selling prices, bank, and free transfers (`my_squad_metrics`)
- [x] Legal 1-for-1 transfer recommendation engine (`gold_transfer_recommendations`) & Genie + Gemini AI Briefing Agent
- [ ] Build a lightweight **Android companion app** to trigger data refreshes (`--squad-only` / full refresh) directly from mobile
- [ ] Extend Android App with WebView to make actual transfers
- [ ] Multi-transfer (`2-for-2`) package optimizer for banked free transfers
- [ ] Chip timing advisor (`Bench Boost`, `Triple Captain`, `Free Hit`, `Wildcard`) around Double/Blank Gameweeks
- [ ] Scheduled automated weekly refresh via cron / GitHub Actions / Databricks Workflows

---

## Example AI Briefings

<details>
<summary><strong>1. Optimized 15-Player Squad Proposal</strong></summary>

Here is an optimized 15-player FPL squad that balances top-scoring heavy hitters with the highest Points per Million (PPM) value options, adhering strictly to official FPL rules and budget limits.

#### Starting XI (Formation: 3-4-3)

| Pos | Player | Team | Price | Total Points | PPM |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **GKP** | **Tzolakis** | HUL | £4.7m | 84 | 17.87 |
| **DEF** | **De Cuyper** | BHA | £5.7m | 91 | 15.96 |
| **DEF** | **Vuskovic** | BHA | £5.5m | 89 | 16.18 |
| **DEF** | **Muharemović** | LEE | £5.3m | 79 | 14.91 |
| **MID** | **Groß** | BHA | £6.3m | 92 | 14.60 |
| **MID** | **Tavernier** | BOU | £6.9m | 81 | 11.74 |
| **MID** | **Barnes** | NEW | £6.5m | 80 | 12.31 |
| **MID** | **Ødegaard** | ARS | £6.6m | 75 | 11.36 |
| **FWD** | **Haaland (C)** | MCI | £15.8m | 101 | 6.39 |
| **FWD** | **N.Jackson** | AVL | £7.1m | 81 | 11.41 |
| **FWD** | **Evanilson** | BOU | £6.7m | 80 | 11.94 |

#### Bench (4 Players)

| Order | Pos | Player | Team | Price | Total Points | PPM |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Sub GK** | GKP | **Kinsky** | TOT | £4.5m | 59 | 13.11 |
| **Sub 1** | DEF | **Bogle** | LEE | £4.9m | 75 | 15.31 |
| **Sub 2** | MID | **Rudoni** | COV | £5.1m | 71 | 13.92 |
| **Sub 3** | DEF | **Ajayi** | HUL | £4.2m | 70 | 16.67 |

#### Squad Verification & Budget Breakdown
- **Goalkeepers (2):** £4.7m + £4.5m = **£9.2m**
- **Defenders (5):** £5.7m + £5.5m + £5.3m + £4.9m + £4.2m = **£25.6m**
- **Midfielders (5):** £6.3m + £6.9m + £6.5m + £6.6m + £5.1m = **£31.4m**
- **Forwards (3):** £15.8m + £7.1m + £6.7m = **£29.6m**
- **Total Squad Cost:** **£95.8m** | **Remaining Bank:** **£4.2m**
- **Club Representation (Max 3 Per Club Checked):** BHA (3), HUL (2), LEE (2), BOU (2), ARS (1), AVL (1), COV (1), MCI (1), NEW (1), TOT (1)

</details>

<details>
<summary><strong>2. Midfielders Under £8.0m Transfer Briefing</strong></summary>

#### Top Transfer Targets
1. **Pascal Groß (BHA) – £6.3m**
   - **xGI:** 8.15 | **Pts/90:** 6.23 | **Minutes:** 1,330 | **FDR:** 3.00
   - **Verdict:** Ranks 3rd for total xGI among sub-£8.0m midfielders while maintaining 6.23 Pts/90 over heavy minutes.
2. **Manzambi (AVL) – £6.3m**
   - **Total Points:** 64 | **Pts/90:** 7.25 | **PPM:** 10.16 | **FDR:** 2.25
   - **Verdict:** Combines high scoring with Aston Villa's league-best upcoming fixture run (2.25 FDR) and sustainable +0.33 xG delta.
3. **Bryan Mbeumo (MUN) – £7.6m**
   - **xGI:** 8.90 | **Pts/90:** 4.62 | **Minutes:** 1,168 | **FDR:** 2.50
   - **Verdict:** Leads all sub-£8.0m midfielders in total xGI (8.90) ahead of an attractive 2.50 FDR schedule.
4. **Marcus Tavernier (BOU) – £6.9m**
   - **xGI:** 7.67 | **Pts/90:** 6.11 | **Minutes:** 1,194
   - **Verdict:** One of only two regular starters (alongside Groß) in the £6.0m–£7.0m bracket exceeding 7.50 xGI and 6.00 Pts/90 over 1,000+ minutes.

#### Established Starters Comparison (1,000+ Mins)

| Player | Club | Price | Total xGI | Pts/90 | Total Mins | Avg FDR |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Mbeumo** | MUN | £7.6m | **8.90** | 4.62 | 1,168 | 2.50 |
| **Gibbs-White** | NFO | £8.0m | 8.40 | 4.79 | 1,260 | 3.25 |
| **Groß** | BHA | £6.3m | 8.15 | **6.23** | 1,330 | 3.00 |
| **Tavernier** | BOU | £6.9m | 7.67 | 6.11 | 1,194 | — |
| **Ødegaard** | ARS | £6.6m | 7.36 | 5.57 | 1,211 | 3.50 |
| **Wirtz** | LIV | £8.0m | 7.01 | 6.00 | 1,231 | 3.00 |
| **Barnes** | NEW | £6.5m | 6.42 | 5.45 | 1,321 | 2.50 |

</details>
