import os
from pathlib import Path
from databricks import sql
from dotenv import load_dotenv
import pandas as pd
import streamlit as st
from briefing_agent import BriefingResult, run_briefing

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
      ROUND(MEASURE(`Horizon Index 3GW`), 2) AS horizon_index_3gw,
      ROUND(MEASURE(`Horizon Value Index`), 3) AS horizon_value_index,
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
    ORDER BY horizon_index_3gw DESC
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
          `Next 1 Opponent` AS next_1_opponent,
          `Next 3 Opponents` AS next_3_opponents,
          ROUND(MEASURE(`xPts Next Match`), 2) AS xpts_next_match,
          ROUND(MEASURE(`xPts Next 3GW`), 2) AS xpts_next_3gw,
          ROUND(MEASURE(`Purchase Price`), 1) AS purchase_price_m,
          ROUND(MEASURE(`Selling Price`), 1) AS selling_price_m,
          ROUND(MEASURE(`Current Price`), 1) AS current_price_m,
          ROUND(MEASURE(`Selection Probability`), 2) AS p_play,
          ROUND(MEASURE(`Current Form`), 2) AS form,
          ROUND(MEASURE(`Next 3 Avg FDR`), 2) AS next_3_avg_fdr,
          ROUND(MEASURE(`Horizon Index 3GW`), 1) AS horizon_index_3gw,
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
                "p_play", "form", "next_3_avg_fdr", "horizon_index_3gw",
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
                | (squad_df["horizon_index_3gw"] < 3.0)
            )
        ]
        if not risky_starters.empty:
            alerts = [
                f"**{r['player_name']}** ({r['team']} — status: `{r['status']}`, "
                f"p_play: `{r['p_play']:.2f}`, card_risk: `{r['suspension_risk']}`, "
                f"horizon: `{r['horizon_index_3gw']:.1f}`)"
                for _, r in risky_starters.iterrows()
            ]
            st.warning("⚠️ **Starter Audit Flags:**\n- " + "\n- ".join(alerts))
        else:
            st.success("✅ All 11 starters are fit (`status = 'a'`), nailed (`p_play >= 0.75`), and clear of card suspension risk.")

        col_xi, col_bench = st.columns([2, 1])
        with col_xi:
            st.subheader("Starting XI (Ordered by Horizon Index 3GW)")
            xi_chart = (
                squad_df[squad_df["is_starter"] == True]
                .sort_values("horizon_index_3gw", ascending=False)
                .set_index("player_name")
            )
            st.bar_chart(xi_chart["horizon_index_3gw"])

        with col_bench:
            st.subheader("Optimal Bench Order")
            bench_df = (
                squad_df[squad_df["is_starter"] == False]
                .sort_values("horizon_index_3gw", ascending=False)[
                    ["slot", "player_name", "position", "team", "horizon_index_3gw", "next_3_opponents"]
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
                    "next_3_avg_fdr", "horizon_index_3gw",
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
          out_suspension_risk, out_horizon_index_3gw,
          out_xpts_next_match, out_xpts_next_3gw, out_next_3,
          in_name, in_team, in_price_m, in_form,
          in_suspension_risk, in_yellow_cards, in_next_1, in_next_3, in_next_3_fdr,
          in_horizon_index_3gw, in_transfer_index, horizon_index_gain,
          in_xpts_next_match, in_xpts_next_3gw, in_xpts_next_3gw_adj,
          xpts_gain_3gw, remaining_bank_m
        FROM fpl_analytics.03_gold.gold_transfer_recommendations
        ORDER BY horizon_index_gain DESC, xpts_gain_3gw DESC
    """)

    if recs_df.empty:
        st.info("No legal 1-for-1 upgrades with > 0.50 Horizon Index 3GW gain found for your current squad and budget.")
    else:
        recs_df = to_numeric_cols(
            recs_df,
            [
                "out_selling_price_m", "out_horizon_index_3gw", "in_price_m", "in_form",
                "in_next_3_fdr", "in_horizon_index_3gw", "horizon_index_gain", "remaining_bank_m",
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
            st.bar_chart(chart_recs.set_index("move")["horizon_index_gain"])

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
            "price_m", "p_play", "form", "horizon_index_3gw", "horizon_value_index",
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
            top_horizon = df_filtered.sort_values("horizon_index_3gw", ascending=False).iloc[0]
            best_horizon_val = df_filtered.sort_values("horizon_value_index", ascending=False).iloc[0]
            top_scorer = df_filtered.sort_values("total_points", ascending=False).iloc[0]
            top_r4_xgi = df_filtered.sort_values("r4_xgi_per_90", ascending=False).iloc[0]

            c1, c2, c3, c4 = st.columns(4)
            c1.metric(
                "Top 3-GW Horizon",
                f"{top_horizon['player_name']} ({top_horizon['team']})",
                f"{top_horizon['horizon_index_3gw']:.1f} ({top_horizon['next_3_opponents']})",
            )
            c2.metric(
                "Best Horizon Value",
                f"{best_horizon_val['player_name']} (£{best_horizon_val['price_m']:.1f}m)",
                f"{best_horizon_val['horizon_value_index']:.3f} / £m",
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
                st.subheader("Top 15 Players by 3-GW Horizon Index 3GW")
                top15_h = df_filtered.sort_values("horizon_index_3gw", ascending=False).head(15).set_index("player_name")
                st.bar_chart(top15_h["horizon_index_3gw"])

            with col_right:
                st.subheader("Top 15 Budget Value Picks (Horizon Index 3GW / £m)")
                top15_hv = df_filtered.sort_values("horizon_value_index", ascending=False).head(15).set_index("player_name")
                st.bar_chart(top15_hv["horizon_value_index"])

            st.subheader("Player Scouting Table")
            st.dataframe(
                df_filtered[
                    [
                        "player_name", "position", "team", "price_m", "status", "suspension_risk",
                        "p_play", "form", "next_3_opponents", "next_3_avg_fdr",
                        "horizon_index_3gw", "horizon_value_index", "r4_xgi_per_90",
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

with tab_ai:
    col_title, col_reset = st.columns([5, 1])
    with col_title:
        st.subheader("🤖 FPL Briefing Agent v2")
        st.caption("Databricks Serving Endpoint + Genie v2 + deterministische Regel- & Grounding-Checks.")
    with col_reset:
        if st.button("Neuer Chat", width="stretch"):
            for key in (
                "ai_history",
                "ai_user_requests",
                "ai_conversation_id",
                "ai_pending_prompt",
                "ai_error",
            ):
                st.session_state.pop(key, None)
            st.rerun()

    st.session_state.setdefault("ai_history", [])
    st.session_state.setdefault("ai_user_requests", [])
    st.session_state.setdefault("ai_conversation_id", None)

    if not st.session_state["ai_history"] and not st.session_state.get("ai_pending_prompt"):
        presets = [
            "What should be my starting lineup, captaincy, bench order, and best legal transfer?",
            "Are any players in my current squad injured, doubtful, or facing a suspension?",
            "Best nailed midfielders under £8.0m for the next 3 gameweeks?",
        ]
        st.caption("Schnellstart:")
        pcols = st.columns(len(presets))
        for idx, (col, text) in enumerate(zip(pcols, presets)):
            if col.button(text, key=f"ai_preset_{idx}", width="stretch"):
                st.session_state["ai_pending_prompt"] = text
                st.rerun()

    for t_idx, turn in enumerate(st.session_state["ai_history"]):
        res: BriefingResult = turn["result"]
        with st.chat_message("user"):
            st.markdown(turn["user"])

        with st.chat_message("assistant"):
            badges = res.checks.get("badges") or []
            st.caption(" · ".join([f"Intent: `{res.intent}`", *badges]))

            for warn in res.grounding_warnings:
                st.warning(f"Grounding-Hinweis: {warn}")

            data_warnings = res.checks.get("data_warnings") or []
            if data_warnings:
                st.info("Datenhinweis: " + " | ".join(data_warnings))

            st.markdown(res.report)

            with st.expander("Sources, SQL & Checks", expanded=False):
                if res.analytical_checks:
                    st.markdown("**Geplante Analyse-Checks:**")
                    for chk in res.analytical_checks:
                        st.markdown(f"- {chk}")

                if not res.evidence:
                    st.caption("Keine Genie-Abfrage ausgeführt (z. B. Out-of-Scope-Anfrage).")

                for q_idx, item in enumerate(res.evidence, start=1):
                    st.markdown(f"**[G{q_idx}]** {item['question']}")
                    if item.get("conversation_url"):
                        st.markdown(f"[Genie-Conversation öffnen]({item['conversation_url']})")
                    if item.get("error"):
                        st.error(item["error"])
                    if item.get("truncated"):
                        st.warning(
                            f"Abgeschnitten: {item.get('total_rows', len(item.get('rows') or []))} Zeilen gefunden, "
                            f"{len(item.get('rows') or [])} verwendet."
                        )
                    if item.get("sql"):
                        st.code(item["sql"], language="sql")
                    rows = item.get("rows") or []
                    if rows:
                        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
                    else:
                        st.caption("0 Zeilen zurückgegeben.")
                    if q_idx < len(res.evidence):
                        st.divider()

                st.caption(res.notes)

            if res.logs:
                with st.expander("Execution Logs", expanded=False):
                    st.code("\n".join(res.logs), language="text")

            if t_idx == len(st.session_state["ai_history"]) - 1 and res.follow_ups:
                st.caption("Follow-up direkt stellen:")
                fcols = st.columns(len(res.follow_ups))
                for f_idx, (col, fq) in enumerate(zip(fcols, res.follow_ups)):
                    if col.button(fq, key=f"ai_fu_{t_idx}_{f_idx}", width="stretch"):
                        st.session_state["ai_pending_prompt"] = fq
                        st.rerun()

    if st.session_state.get("ai_error"):
        st.error(f"Briefing Agent fehlgeschlagen: {st.session_state['ai_error']}")

    with st.form("ai_briefing_form", clear_on_submit=True):
        placeholder = (
            "Follow-up stellen (z. B. 'Und wer wäre eine Alternative unter £6.5m?')"
            if st.session_state["ai_history"]
            else "Frage zu Kader, Aufstellung, Transfers oder Scouting stellen..."
        )
        prompt_input = st.text_area(
            "Frage",
            placeholder=placeholder,
            height=80,
            label_visibility="collapsed",
        )
        if st.form_submit_button("Frage senden", type="primary") and prompt_input.strip():
            st.session_state["ai_pending_prompt"] = prompt_input.strip()
            st.session_state.pop("ai_error", None)
            st.rerun()

    pending = st.session_state.pop("ai_pending_prompt", None)
    if pending:
        st.session_state.pop("ai_error", None)
        with st.status("Starte Briefing-Pipeline...", expanded=True) as status:
            def _on_progress(msg: str) -> None:
                status.update(label=msg)
                st.write(msg)

            try:
                result = run_briefing(
                    pending,
                    previous_user_requests=st.session_state["ai_user_requests"],
                    conversation_id=st.session_state["ai_conversation_id"],
                    on_progress=_on_progress,
                )
                status.update(label="Briefing fertig", state="complete", expanded=False)
                st.session_state["ai_history"].append({"user": pending, "result": result})
                st.session_state["ai_user_requests"].append(pending)
                st.session_state["ai_conversation_id"] = result.conversation_id
                st.rerun()
            except Exception as exc:
                status.update(label="Fehler in der Pipeline", state="error", expanded=True)
                st.session_state["ai_error"] = str(exc)
                st.error(f"Briefing Agent fehlgeschlagen: {exc}")
