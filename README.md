# fpl-datapipeline

Using the official fantasy premier league api to gather information:
https://fantasy.premierleague.com/api/bootstrap-static/

In the Gold Layer, you reshape the cleaned Silver tables into a Star Schema tailored for BI queries, Unity Catalog Metric Views, and Databricks Genie.
Key Points:
- **Denormalize Dimensions:** Instead of snowflaking players $\rightarrow$ positions and players $\rightarrow$ teams, flatten position_short, position_name, and current team_name directly into dim_player. This keeps downstream SQL and Metric Views fast and simple.
- **Define the Fact Grain:** fact_player_performance has the exact grain one player per fixture (player_id, fixture_id), preserving double gameweeks accurately.
- **Enrich Fact Context:** Join fixture difficulty (fdr) from fixtures based on whether the player played at home (was_home) or away.
Target Tables in fpl_analytics.03_gold
- **Dimensions** dim_player, dim_team, dim_gameweek, dim_fixture
- **Fact Table:** fact_player_performance
