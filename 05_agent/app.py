import os
from pathlib import Path
from databricks import sql
from dotenv import load_dotenv
import pandas as pd
import streamlit as st

env_path = Path(__file__).resolve().parents[1] / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path, override=True)
else:
    load_dotenv()

st.set_page_config(page_title="FPL Analytics & Squad Command", page_icon="⚽", layout="wide")


@st.cache_data(ttl=600)
def run_sql(query: str) -> pd.DataFrame:
    host = os.environ["DATABRICKS_HOST"].replace("https://", "").replace("http://", "").rstrip("/")
    http_path = f"/sql/1.0/warehouses/{os.environ['DATABRICKS_WAREHOUSE_ID']}"
    token = os.environ["DATABRICKS_TOKEN"]

    with sql.connect(server_hostname=host, http_path=http_path, access_token=token) as conn:
        with conn.cursor() as cursor:
            cursor.execute(query)
            return cursor.fetchall_arrow().to_pandas()


@st.cache_data(ttl=600)
def query_fpl_metrics(gw_min: int, gw_max: int, max_price: float, positions: tuple[str, ...]) -> pd.DataFrame:
    allowed_positions = {"GKP", "DEF", "MID", "FWD"}
    clean_positions = [p for p in positions if p in allowed_positions]
    if not clean_positions:
        return pd.DataFrame()

    pos_list_sql = ", ".join(f"'{p}'" for p in clean_positions)

    query = f"""
    SELECT
      `Player Name` AS player_name,
      `Position` AS position,
      `Team Short` AS team,
      `Current Price` AS price_m,
      `Status` AS status,
      `Suspension Risk` AS suspension_risk,
      `Next 3 Opponents` AS next_3_opponents,
      ROUND(MEASURE(`Selection Probability`), 2) AS p_play,
      ROUND(MEASURE(`Current Form`), 2) AS form,
      ROUND(MEASURE(`Horizon Score`), 2) AS horizon_score,
      ROUND(MEASURE(`Horizon Value Score`), 3) AS horizon_value_score,
      ROUND(MEASURE(`Next 3 Avg FDR`), 2) AS next_3_avg_fdr,
      ROUND(MEASURE(`Rolling 4GW xGI per 90`), 2) AS r4_xgi_per_90,
      ROUND(MEASURE(`Defensive Contributions per 90`), 2) AS def_contrib_per_90,
      ROUND(MEASURE(`Goals Prevented`), 2) AS goals_prevented,
      MEASURE(`Total Points`) AS total_points,
      MEASURE(`Appearances`) AS appearances,
      MEASURE(`Total Minutes`) AS total_minutes,
      MEASURE(`Goals`) AS goals,
      ROUND(MEASURE(`Total xG`), 2) AS total_xg,
      ROUND(MEASURE(`Total xA`), 2) AS total_xa,
      ROUND(MEASURE(`Total xGI`), 2) AS total_xgi,
      ROUND(MEASURE(`xG Overperformance`), 2) AS xg_overperf,
      ROUND(MEASURE(`Points per Match`), 2) AS pts_per_match,
      ROUND(MEASURE(`Points per 90`), 2) AS pts_per_90,
      ROUND(MEASURE(`Points per Million`), 2) AS pts_per_million
    FROM fpl_analytics.03_gold.fpl_metrics
    WHERE `Gameweek` BETWEEN {int(gw_min)} AND {int(gw_max)}
      AND `Current Price` <= {float(max_price)}
      AND `Position` IN ({pos_list_sql})
    GROUP BY ALL
    ORDER BY horizon_score DESC
    """
    return run_sql(query)


def to_numeric_cols(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for col in cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


# --- Sidebar Controls ---
st.sidebar.header("Controls")
if st.sidebar.button("🔄 Refresh Databricks Cache", width="stretch"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.divider()
st.sidebar.subheader("Global Scouting Filters")
selected_positions = st.sidebar.multiselect(
    "Positions",
    options=["GKP", "DEF", "MID", "FWD"],
    default=["GKP", "DEF", "MID", "FWD"],
)
max_price = st.sidebar.slider("Max Price (£m)", min_value=4.0, max_value=20, value=20, step=0.5)
gw_range = st.sidebar.slider("Gameweek Range", min_value=1, max_value=38, value=(1, 38))
min_minutes = st.sidebar.slider("Min. Minutes Played", min_value=0, max_value=1500, value=180, step=90)
min_p_play = st.sidebar.slider("Min. Selection Probability", min_value=0.0, max_value=1.0, value=0.75, step=0.05)

# --- Main Header & Tabs ---
st.title("⚽ Fantasy Premier League — Squad & Scouting Command")
st.caption("Powered by Databricks Medallion Architecture & Unity Catalog Metric Views")

tab_squad, tab_transfers, tab_scout, tab_ai = st.tabs([
    "📋 My Squad Audit",
    "🔁 Transfer Planner",
    "🔭 Global Player Scouting",
    "🤖 AI Briefing Agent",
])

# =========================================================
# TAB 1: MY SQUAD AUDIT (my_squad_metrics & fact_manager_gameweek)
# =========================================================
with tab_squad:
    squad_df = run_sql("""
        SELECT
          `Squad Slot` AS slot,
          `Is Starter` AS is_starter,
          `Is Captain` AS is_captain,
          `Is Vice Captain` AS is_vice_captain,
          `Player Name` AS player_name,
          `Position` AS position,
          `Team Short` AS team,
          `Status` AS status,
          `Suspension Risk` AS suspension_risk,
          `Next 3 Opponents` AS next_3_opponents,
          ROUND(MEASURE(`Purchase Price`), 1) AS purchase_price_m,
          ROUND(MEASURE(`Selling Price`), 1) AS selling_price_m,
          ROUND(MEASURE(`Current Price`), 1) AS current_price_m,
          ROUND(MEASURE(`Selection Probability`), 2) AS p_play,
          ROUND(MEASURE(`Current Form`), 2) AS form,
          ROUND(MEASURE(`Next 3 Avg FDR`), 2) AS next_3_avg_fdr,
          ROUND(MEASURE(`Horizon Score`), 2) AS horizon_score,
          ROUND(MEASURE(`Bank`), 1) AS bank_m,
          ROUND(MEASURE(`Team Value`), 1) AS team_value_m,
          MEASURE(`Free Transfers`) AS free_transfers,
          `Available Chips` AS available_chips
        FROM fpl_analytics.03_gold.my_squad_metrics
        WHERE `Is Current Squad` = true
        GROUP BY ALL
        ORDER BY `Squad Slot` ASC
    """)

    if squad_df.empty:
        st.warning(
            "No live squad data found in `my_squad_metrics`. Run `fetch_fpl.py` with valid "
            "`FPL_COOKIE` / `FPL_BEARER_TOKEN` and execute Bronze → Silver → Gold."
        )
    else:
        squad_df = to_numeric_cols(
            squad_df,
            [
                "slot", "purchase_price_m", "selling_price_m", "current_price_m",
                "p_play", "form", "next_3_avg_fdr", "horizon_score",
                "bank_m", "team_value_m", "free_transfers",
            ],
        )
        meta = squad_df.iloc[0]
        ft_display = int(meta["free_transfers"]) if pd.notna(meta["free_transfers"]) else "Unlimited"

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Bank", f"£{meta['bank_m']:.1f}m")
        c2.metric("Squad Value", f"£{meta['team_value_m']:.1f}m")
        c3.metric("Free Transfers", ft_display)
        c4.metric("Available Chips", meta["available_chips"])

        # Automated Starter Risk & Lineup Checks
        risky_starters = squad_df[
            (squad_df["is_starter"] == True)
            & (
                (squad_df["status"] != "a")
                | (squad_df["suspension_risk"] == True)
                | (squad_df["p_play"] < 0.75)
                | (squad_df["horizon_score"] < 3.0)
            )
        ]
        if not risky_starters.empty:
            alerts = [
                f"**{r['player_name']}** ({r['team']} — status: `{r['status']}`, "
                f"p_play: `{r['p_play']:.2f}`, card_risk: `{r['suspension_risk']}`, "
                f"horizon: `{r['horizon_score']:.2f}`)"
                for _, r in risky_starters.iterrows()
            ]
            st.warning("⚠️ **Starter Audit Flags:**\n- " + "\n- ".join(alerts))
        else:
            st.success("✅ All 11 starters are fit (`status = 'a'`), nailed (`p_play >= 0.75`), and clear of card suspension risk.")

        col_xi, col_bench = st.columns([2, 1])
        with col_xi:
            st.subheader("Starting XI (Ordered by Horizon Score)")
            xi_chart = (
                squad_df[squad_df["is_starter"] == True]
                .sort_values("horizon_score", ascending=False)
                .set_index("player_name")
            )
            st.bar_chart(xi_chart["horizon_score"])

        with col_bench:
            st.subheader("Optimal Bench Order")
            bench_df = (
                squad_df[squad_df["is_starter"] == False]
                .sort_values("horizon_score", ascending=False)[
                    ["slot", "player_name", "position", "team", "horizon_score", "next_3_opponents"]
                ]
            )
            st.dataframe(bench_df, width="stretch", hide_index=True)

        st.subheader("Full 15-Man Squad Breakdown")
        st.dataframe(
            squad_df[
                [
                    "slot", "is_starter", "is_captain", "is_vice_captain", "player_name",
                    "position", "team", "purchase_price_m", "selling_price_m", "current_price_m",
                    "status", "suspension_risk", "p_play", "form", "next_3_opponents",
                    "next_3_avg_fdr", "horizon_score",
                ]
            ],
            width="stretch",
            hide_index=True,
        )

        # Manager GW Performance History (populates once first GW completes)
        gw_hist_df = run_sql("""
            SELECT
              gameweek_id, gw_points, net_gw_points, average_entry_score,
              points_vs_average, points_on_bench, event_transfers_cost, overall_rank
            FROM fpl_analytics.03_gold.fact_manager_gameweek
            ORDER BY gameweek_id ASC
        """)
        if not gw_hist_df.empty:
            gw_hist_df = to_numeric_cols(
                gw_hist_df,
                ["gameweek_id", "gw_points", "net_gw_points", "average_entry_score", "points_vs_average"],
            )
            st.subheader("Gameweek Net Points vs. Global Average")
            st.bar_chart(gw_hist_df.set_index("gameweek_id")[["net_gw_points", "average_entry_score"]])

# =========================================================
# TAB 2: TRANSFER PLANNER (gold_transfer_recommendations)
# =========================================================
with tab_transfers:
    recs_df = run_sql("""
        SELECT
          out_name, out_team, position, out_selling_price_m, out_status,
          out_suspension_risk, out_horizon_score, out_next_3,
          in_name, in_team, in_price_m, in_form, in_next_3, in_next_3_fdr,
          in_horizon_score, horizon_score_gain, remaining_bank_m
        FROM fpl_analytics.03_gold.gold_transfer_recommendations
        ORDER BY horizon_score_gain DESC
    """)

    if recs_df.empty:
        st.info("No legal 1-for-1 upgrades with > 0.50 Horizon Score gain found for your current squad and budget.")
    else:
        recs_df = to_numeric_cols(
            recs_df,
            [
                "out_selling_price_m", "out_horizon_score", "in_price_m", "in_form",
                "in_next_3_fdr", "in_horizon_score", "horizon_score_gain", "remaining_bank_m",
            ],
        )
        f1, f2 = st.columns(2)
        rec_pos = f1.multiselect(
            "Filter Position",
            options=["GKP", "DEF", "MID", "FWD"],
            default=["GKP", "DEF", "MID", "FWD"],
            key="transfer_pos_filter",
        )
        rec_out = f2.selectbox(
            "Outgoing Squad Player",
            options=["All"] + sorted(recs_df["out_name"].unique().tolist()),
        )

        filtered_recs = recs_df[recs_df["position"].isin(rec_pos)].copy()
        if rec_out != "All":
            filtered_recs = filtered_recs[filtered_recs["out_name"] == rec_out]

        if not filtered_recs.empty:
            st.subheader("Top Legal 1-for-1 Upgrades by 3-GW Horizon Gain")
            chart_recs = filtered_recs.head(12).copy()
            chart_recs["move"] = chart_recs["out_name"] + " → " + chart_recs["in_name"]
            st.bar_chart(chart_recs.set_index("move")["horizon_score_gain"])

            st.dataframe(filtered_recs, width="stretch", hide_index=True)

# =========================================================
# TAB 3: GLOBAL PLAYER SCOUTING (fpl_metrics)
# =========================================================
with tab_scout:
    df = query_fpl_metrics(gw_range[0], gw_range[1], max_price, tuple(selected_positions))

    if df.empty:
        st.warning("No data returned for the selected filters.")
    else:
        numeric_cols = [
            "price_m", "p_play", "form", "horizon_score", "horizon_value_score",
            "next_3_avg_fdr", "r4_xgi_per_90", "def_contrib_per_90", "goals_prevented",
            "total_points", "appearances", "total_minutes", "goals",
            "total_xg", "total_xa", "total_xgi", "xg_overperf",
            "pts_per_match", "pts_per_90", "pts_per_million",
        ]
        df = to_numeric_cols(df, numeric_cols)
        df_filtered = df[(df["total_minutes"] >= min_minutes) & (df["p_play"] >= min_p_play)].copy()

        if df_filtered.empty:
            st.warning("No players match the minimum minutes / selection probability thresholds. Lower the sliders in the sidebar.")
        else:
            top_horizon = df_filtered.sort_values("horizon_score", ascending=False).iloc[0]
            best_horizon_val = df_filtered.sort_values("horizon_value_score", ascending=False).iloc[0]
            top_scorer = df_filtered.sort_values("total_points", ascending=False).iloc[0]
            top_r4_xgi = df_filtered.sort_values("r4_xgi_per_90", ascending=False).iloc[0]

            c1, c2, c3, c4 = st.columns(4)
            c1.metric(
                "Top 3-GW Horizon",
                f"{top_horizon['player_name']} ({top_horizon['team']})",
                f"{top_horizon['horizon_score']:.2f} ({top_horizon['next_3_opponents']})",
            )
            c2.metric(
                "Best Horizon Value",
                f"{best_horizon_val['player_name']} (£{best_horizon_val['price_m']:.1f}m)",
                f"{best_horizon_val['horizon_value_score']:.3f} / £m",
            )
            c3.metric(
                "Season Top Scorer",
                f"{top_scorer['player_name']} ({top_scorer['team']})",
                f"{int(top_scorer['total_points'])} pts",
            )
            c4.metric(
                "Highest 4-GW xGI/90",
                f"{top_r4_xgi['player_name']} ({top_r4_xgi['position']})",
                f"{top_r4_xgi['r4_xgi_per_90']:.2f} xGI/90",
            )

            st.divider()

            col_left, col_right = st.columns(2)
            with col_left:
                st.subheader("Top 15 Players by 3-GW Horizon Score")
                top15_h = df_filtered.sort_values("horizon_score", ascending=False).head(15).set_index("player_name")
                st.bar_chart(top15_h["horizon_score"])

            with col_right:
                st.subheader("Top 15 Budget Value Picks (Horizon Score / £m)")
                top15_hv = df_filtered.sort_values("horizon_value_score", ascending=False).head(15).set_index("player_name")
                st.bar_chart(top15_hv["horizon_value_score"])

            st.subheader("Player Scouting Table")
            st.dataframe(
                df_filtered[
                    [
                        "player_name", "position", "team", "price_m", "status", "suspension_risk",
                        "p_play", "form", "next_3_opponents", "next_3_avg_fdr",
                        "horizon_score", "horizon_value_score", "r4_xgi_per_90",
                        "def_contrib_per_90", "goals_prevented", "total_points",
                        "total_minutes", "pts_per_90", "total_xgi",
                    ]
                ],
                width="stretch",
                hide_index=True,
            )

# =========================================================
# TAB 4: AI BRIEFING AGENT (Databricks Genie + Gemini)
# =========================================================

from briefing_agent import ListLogHandler, generate_briefing_with_logs, logger

@st.cache_data(ttl=300, show_spinner=False)
def cached_briefing(prompt_text: str) -> tuple[str, list[str]]:
    return generate_briefing_with_logs(prompt_text)


with tab_ai:
    st.subheader("🤖 Genie + Gemini FPL Briefing Agent")
    st.caption("Queries your Unity Catalog Metric Views via Databricks Genie and synthesizes an actionable report.")

    preset = st.selectbox(
        "Quick Presets",
        options=[
            "What should be my starting lineup, captaincy, and bench order for the next gameweek, and are any transfers recommended?",
            "Audit my current squad for injuries, suspension risks, and weak fixtures, and recommend my best legal transfer(s).",
            "Who are the best budget midfielders and defenders under £6.5m for the next 3 gameweeks?",
        ],
    )
    custom_prompt = st.text_area("Prompt", value=preset, height=90)

    if st.button("Generate Grounded Briefing", type="primary"):
        ui_capture = ListLogHandler()
        logger.addHandler(ui_capture)
        try:
            with st.spinner("Querying Databricks Genie & synthesizing with Gemini..."):
                report, logs = cached_briefing(custom_prompt.strip())
            st.session_state["last_briefing"] = report
            st.session_state["last_briefing_logs"] = logs
            st.session_state.pop("last_briefing_error", None)
        except Exception as exc:
            st.session_state.pop("last_briefing", None)
            st.session_state["last_briefing_logs"] = list(ui_capture.records)
            st.session_state["last_briefing_error"] = str(exc)
        finally:
            logger.removeHandler(ui_capture)

    if "last_briefing_error" in st.session_state:
        st.error(f"Briefing Agent failed: {st.session_state['last_briefing_error']}")

    if "last_briefing" in st.session_state:
        st.markdown(st.session_state["last_briefing"])

    if st.session_state.get("last_briefing_logs"):
        with st.expander("📋 Execution Logs", expanded="last_briefing_error" in st.session_state):
            st.code("\n".join(st.session_state["last_briefing_logs"]), language="text")
