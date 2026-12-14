import os
from databricks import sql
from dotenv import load_dotenv
import pandas as pd
import streamlit as st

load_dotenv()

st.set_page_config(page_title="FPL Analytics Dashboard", page_icon="⚽", layout="wide")


@st.cache_data(ttl=600)
def query_fpl_metrics(gw_min: int, gw_max: int, max_price: float, positions: tuple[str, ...]) -> pd.DataFrame:
    host = os.environ["DATABRICKS_HOST"].replace("https://", "").replace("http://", "").rstrip("/")
    http_path = f"/sql/1.0/warehouses/{os.environ['DATABRICKS_WAREHOUSE_ID']}"
    token = os.environ["DATABRICKS_TOKEN"]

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
    ORDER BY total_points DESC
    """

    with sql.connect(server_hostname=host, http_path=http_path, access_token=token) as conn:
        with conn.cursor() as cursor:
            cursor.execute(query)
            return cursor.fetchall_arrow().to_pandas()


# --- Sidebar Filters ---
st.sidebar.header("Filters")
selected_positions = st.sidebar.multiselect(
    "Positions",
    options=["GKP", "DEF", "MID", "FWD"],
    default=["GKP", "DEF", "MID", "FWD"],
)
max_price = st.sidebar.slider("Max Price (£m)", min_value=4.0, max_value=15.5, value=15.5, step=0.5)
gw_range = st.sidebar.slider("Gameweek Range", min_value=1, max_value=38, value=(1, 38))
min_minutes = st.sidebar.slider("Min. Minutes Played", min_value=0, max_value=1500, value=180, step=90)

# --- Main Content ---
st.title("⚽ Fantasy Premier League — Performance & Value Analytics")
st.caption("Powered by Unity Catalog Metric View (`fpl_analytics.03_gold.fpl_metrics`)")

df = query_fpl_metrics(gw_range[0], gw_range[1], max_price, tuple(selected_positions))

if df.empty:
    st.warning("No data returned for the selected filters.")
    st.stop()

df_filtered = df[df["total_minutes"] >= min_minutes].copy()

if df_filtered.empty:
    st.warning("No players match the minimum minutes threshold. Lower the slider in the sidebar.")
    st.stop()

# Convert Decimal columns from Arrow to float for clean plotting
numeric_cols = [
    "price_m", "total_points", "appearances", "total_minutes", "goals",
    "total_xg", "total_xa", "total_xgi", "xg_overperf",
    "pts_per_match", "pts_per_90", "pts_per_million",
]
for col in numeric_cols:
    df_filtered[col] = pd.to_numeric(df_filtered[col], errors="coerce")

# --- KPI Cards ---
top_scorer = df_filtered.sort_values("total_points", ascending=False).iloc[0]
best_value = df_filtered.sort_values("pts_per_million", ascending=False).iloc[0]
top_xgi = df_filtered.sort_values("total_xgi", ascending=False).iloc[0]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Top Scorer", f"{top_scorer['player_name']} ({top_scorer['team']})", f"{int(top_scorer['total_points'])} pts")
c2.metric("Best Value (Pts/£m)", f"{best_value['player_name']} (£{best_value['price_m']:.1f}m)", f"{best_value['pts_per_million']:.2f}")
c3.metric("Highest xGI", f"{top_xgi['player_name']} ({top_xgi['position']})", f"{top_xgi['total_xgi']:.2f} xGI")
c4.metric("Avg Points / 90", f"{df_filtered['pts_per_90'].mean():.2f}", f"{len(df_filtered)} players")

st.divider()

# --- Charts ---
col_left, col_right = st.columns(2)

with col_left:
    st.subheader("Top 15 Players by Total Points")
    top15 = df_filtered.head(15).set_index("player_name")
    st.bar_chart(top15["total_points"])

with col_right:
    st.subheader("Top 15 Value Picks (Points per £m)")
    top_val = df_filtered.sort_values("pts_per_million", ascending=False).head(15).set_index("player_name")
    st.bar_chart(top_val["pts_per_million"])

# --- Detailed Data Table ---
st.subheader("Player Scouting Table")
st.dataframe(
    df_filtered[
        [
            "player_name", "position", "team", "price_m", "total_points",
            "appearances", "total_minutes", "pts_per_match", "pts_per_90",
            "pts_per_million", "goals", "total_xg", "total_xgi", "xg_overperf",
        ]
    ],
    use_container_width=True,
    hide_index=True,
)
